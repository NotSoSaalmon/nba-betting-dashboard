import os, pandas as pd
from nfl_engine import NFL_13_STATS, build_active_nfl_depth_chart, project_nfl_player_stat, compute_prizepicks_nfl_fantasy

logs_path = "/Users/rasheedwhiters/nba_project/nfl_player_logs.csv"
ph_path = "/Users/rasheedwhiters/nba_project/pick_history.csv"

if not os.path.exists(logs_path) or os.path.getsize(logs_path) <= 5:
    print("⚠️ nfl_player_logs.csv not found.")
    exit()

df = pd.read_csv(logs_path)
cols = {c.upper(): c for c in df.columns}
p_col = cols.get("PLAYER_NAME") or cols.get("PLAYER")
w_col = cols.get("WEEK")
opp_col = cols.get("OPPONENT") or cols.get("OPP")
date_col = cols.get("GAME_DATE") or cols.get("DATE")

if not p_col or not w_col:
    print("Missing player/week columns in nfl_player_logs.csv")
    exit()

# Precompute Fantasy PP and Anytime TD actuals on logs
if "FANTASY_PP" not in cols:
    df["FANTASY_PP"] = df.apply(compute_prizepicks_nfl_fantasy, axis=1)
if "ANYTIME_TD" not in cols:
    r_td = pd.to_numeric(df.get(cols.get("RUSH_TDS", ""), 0), errors="coerce").fillna(0)
    c_td = pd.to_numeric(df.get(cols.get("REC_TDS", ""), 0), errors="coerce").fillna(0)
    df["ANYTIME_TD"] = ((r_td + c_td) >= 1).astype(float)

roles_map = build_active_nfl_depth_chart(df)
df[w_col] = pd.to_numeric(df[w_col], errors="coerce")
df = df.dropna(subset=[p_col, w_col]).sort_values(by=[p_col, w_col])

ROLE_ALLOWED_STATS = {
    "QB": ["PASS_ATT", "PASS_COMP", "PASS_TDS", "LONGEST_COMP", "RUSH_YDS", "RUSH_ATT", "ANYTIME_TD", "FANTASY_PP"],
    "RB": ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH", "REC_YDS", "RECEPTIONS", "ANYTIME_TD", "FANTASY_PP"],
    "WR": ["REC_YDS", "RECEPTIONS", "REC_TARGETS", "ANYTIME_TD", "FANTASY_PP"],
    "TE": ["REC_YDS", "RECEPTIONS", "REC_TARGETS", "ANYTIME_TD", "FANTASY_PP"],
    "K":  ["FG_MADE"],
}

new_rows = []
for pname, pgrp in df.groupby(p_col):
    r_info = roles_map.get(str(pname).strip().lower())
    if not r_info:
        continue
    r_prefix = next((k for k in ROLE_ALLOWED_STATS if r_info["role"].startswith(k)), None)
    if not r_prefix:
        continue

    pgrp = pgrp.sort_values(by=w_col).reset_index(drop=True)
    if len(pgrp) < 4:
        continue

    for idx in range(3, len(pgrp)):
        prior = pgrp.iloc[:idx]
        curr = pgrp.iloc[idx]
        wk = int(curr[w_col])
        opp = str(curr[opp_col]) if opp_col else "OPP"
        g_date = str(curr[date_col])[:10] if date_col else f"2026-W{wk:02d}"

        for st_code in ROLE_ALLOWED_STATS[r_prefix]:
            scol = st_code if st_code in df.columns else cols.get(st_code)
            if not scol or pd.isna(curr[scol]):
                continue
            vals = pd.to_numeric(prior[scol], errors="coerce").dropna()
            if len(vals) < 3:
                continue
            avg_v = float(vals.mean())
            if st_code == "ANYTIME_TD":
                book_line = 0.5
            else:
                if avg_v <= 0.5:
                    continue
                book_line = round(avg_v * 2.0) / 2.0
                if book_line == avg_v:
                    book_line += 0.5

            res = project_nfl_player_stat(prior, st_code, book_line, r_info)
            if not res or res["WinProb"] < 60.0:
                continue

            actual = float(curr[scol])
            if actual == book_line:
                continue
            outcome = "WIN" if ((res["Lean"] == "OVER" and actual > book_line) or (res["Lean"] == "UNDER" and actual < book_line)) else "LOSS"

            new_rows.append({
                "Date": g_date, "Player": pname, "Opponent": opp, "Stat": st_code,
                "Pick": res["Lean"], "Book Line": book_line, "Model Proj": res["Proj"],
                "Win Prob %": res["WinProb"], "Actual": actual, "Result": outcome, "SPORT": "NFL"
            })

if new_rows:
    ndf = pd.DataFrame(new_rows)
    if os.path.exists(ph_path) and os.path.getsize(ph_path) > 5:
        ex = pd.read_csv(ph_path)
        if "SPORT" not in ex.columns:
            ex["SPORT"] = "NBA"
        ex = ex[ex["SPORT"] != "NFL"]
        comb = pd.concat([ex, ndf], ignore_index=True)
    else:
        comb = ndf
    comb.to_csv(ph_path, index=False)
    w, l = int((ndf["Result"] == "WIN").sum()), int((ndf["Result"] == "LOSS").sum())
    print(f"✅ Backfilled {len(ndf)} 2026 NFL plays across all 13 categories: {w}W - {l}L ({w/max(1,w+l)*100:.1f}%)!")
    for st, sgrp in ndf.groupby("Stat"):
        sw, sl = int((sgrp["Result"] == "WIN").sum()), int((sgrp["Result"] == "LOSS").sum())
        print(f"   {st}: {sw}W - {sl}L ({sw/max(1,sw+sl)*100:.1f}%)")
