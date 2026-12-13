import os, pandas as pd
from nfl_engine import (
    normalize_nfl_logs_columns, build_active_nfl_depth_chart,
    build_nfl_dvp_multipliers, project_nfl_player_stat, compute_prizepicks_nfl_fantasy
)

logs_path = "/Users/rasheedwhiters/nba_project/nfl_player_logs.csv"
ph_path = "/Users/rasheedwhiters/nba_project/pick_history.csv"

if not os.path.exists(logs_path) or os.path.getsize(logs_path) <= 5:
    print("⚠️ nfl_player_logs.csv not found.")
    exit()

df = normalize_nfl_logs_columns(pd.read_csv(logs_path))
if "season" in df.columns:
    df = df[df["season"] == df["season"].max()]

# Precompute Fantasy PP and Anytime TD actuals
if "FANTASY_PP" not in df.columns:
    df["FANTASY_PP"] = df.apply(compute_prizepicks_nfl_fantasy, axis=1)
if "ANYTIME_TD" not in df.columns:
    r_td = pd.to_numeric(df.get("RUSH_TDS", pd.Series(0, index=df.index)), errors="coerce").fillna(0)
    c_td = pd.to_numeric(df.get("REC_TDS", pd.Series(0, index=df.index)), errors="coerce").fillna(0)
    df["ANYTIME_TD"] = ((r_td + c_td) >= 1).astype(float)

df["week"] = pd.to_numeric(df["week"], errors="coerce")
df = df.dropna(subset=["PLAYER_NAME", "week"]).sort_values(by=["week", "PLAYER_NAME"])

ROLE_STATS = {
    "QB": ["PASS_ATT", "PASS_COMP", "PASS_TDS", "LONGEST_COMP", "RUSH_YDS", "RUSH_ATT", "ANYTIME_TD", "FANTASY_PP"],
    "RB": ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH", "REC_YDS", "RECEPTIONS", "ANYTIME_TD", "FANTASY_PP"],
    "WR": ["REC_YDS", "RECEPTIONS", "REC_TARGETS", "ANYTIME_TD", "FANTASY_PP"],
    "TE": ["REC_YDS", "RECEPTIONS", "REC_TARGETS", "ANYTIME_TD", "FANTASY_PP"],
    "K":  ["FG_MADE"],
}

weeks = sorted(df["week"].unique())
backtest_rows = []

for wk in weeks:
    if wk < 4:
        continue  # Need at least 3 prior weeks for out-of-sample walk-forward baseline
    prior_all = df[df["week"] < wk].copy()
    curr_wk = df[df["week"] == wk].copy()

    # Build DvP and Depth Chart strictly from prior weeks (zero lookahead)
    dvp_map = build_nfl_dvp_multipliers(prior_all)
    roles_map = build_active_nfl_depth_chart(prior_all)

    for _, crow in curr_wk.iterrows():
        pname = str(crow["PLAYER_NAME"]).strip()
        r_info = roles_map.get(pname.lower())
        if not r_info:
            continue
        r_prefix = next((k for k in ROLE_STATS if r_info["role"].startswith(k)), None)
        if not r_prefix:
            continue

        p_prior = prior_all[prior_all["PLAYER_NAME"].astype(str).str.lower() == pname.lower()]
        if len(p_prior) < 3:
            continue

        opp_tm = str(crow.get("OPPONENT", "")).strip()
        for st_code in ROLE_STATS[r_prefix]:
            if st_code not in curr_wk.columns or pd.isna(crow[st_code]):
                continue
            vals = pd.to_numeric(p_prior[st_code], errors="coerce").dropna().tail(6)
            if len(vals) < 3:
                continue

            avg_v = float(vals.mean())
            if st_code == "ANYTIME_TD" and ("RUSH_TDS" in df.columns or "REC_TDS" in df.columns):
                sim_line = 0.5
            else:
                if avg_v <= 0.5:
                    continue
                sim_line = round(avg_v * 2.0) / 2.0
                if sim_line == avg_v:
                    sim_line += 0.5

            res = project_nfl_player_stat(
                p_prior, st_code, sim_line, r_info,
                opp_team=opp_tm, home_team=r_info.get("team", ""), dvp_map=dvp_map
            )
            if not res or res["WinProb"] < 61.5:
                continue

            actual = float(crow[st_code])
            if actual == sim_line:
                continue
            outcome = "WIN" if ((res["Lean"] == "OVER" and actual > sim_line) or (res["Lean"] == "UNDER" and actual < sim_line)) else "LOSS"

            backtest_rows.append({
                "Date": f"2026-W{int(wk):02d}",
                "Player": pname,
                "Opponent": opp_tm,
                "Stat": st_code,
                "Pick": res["Lean"],
                "Book Line": sim_line,
                "Model Proj": res["Proj"],
                "Win Prob %": res["WinProb"],
                "Actual": actual,
                "Result": outcome,
                "SPORT": "NFL"
            })

if backtest_rows:
    bt_df = pd.DataFrame(backtest_rows)
    if os.path.exists(ph_path) and os.path.getsize(ph_path) > 5:
        ex = pd.read_csv(ph_path)
        if "SPORT" not in ex.columns:
            ex["SPORT"] = "NBA"
        ex = ex[ex["SPORT"] != "NFL"]
        comb = pd.concat([ex, bt_df], ignore_index=True)
    else:
        comb = bt_df
    comb.to_csv(ph_path, index=False)

    w, l = int((bt_df["Result"] == "WIN").sum()), int((bt_df["Result"] == "LOSS").sum())
    print(f"✅ Out-of-Sample Walk-Forward NFL Backtest (Weeks 4-13): {w}W - {l}L ({w/max(1,w+l)*100:.1f}%) across {len(bt_df)} plays!")
    for st, grp in bt_df.groupby("Stat"):
        sw, sl = int((grp["Result"] == "WIN").sum()), int((grp["Result"] == "LOSS").sum())
        print(f"   {st:14s}: {sw:3d}W - {sl:3d}L ({sw/max(1,sw+sl)*100:.1f}%)")
else:
    print("⚠️ No qualifying walk-forward backtest rows generated.")
