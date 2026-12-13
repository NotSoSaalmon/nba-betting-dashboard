import os, math, pandas as pd

logs_path = "/Users/rasheedwhiters/nba_project/nfl_player_logs.csv"
ph_path = "/Users/rasheedwhiters/nba_project/pick_history.csv"

if not os.path.exists(logs_path) or os.path.getsize(logs_path) <= 5:
    print("⚠️ nfl_player_logs.csv not found — run fetch_nfl_data.py first.")
    exit()

df = pd.read_csv(logs_path)
print("NFL logs columns:", list(df.columns), "| Rows:", len(df))

# Normalize column names flexibly
col_map = {}
for c in df.columns:
    cu = c.upper()
    if "PLAYER" in cu and "NAME" in cu: col_map["player"] = c
    elif cu in ["PLAYER", "NAME"]: col_map["player"] = c
    elif "WEEK" in cu: col_map["week"] = c
    elif "OPP" in cu: col_map["opp"] = c
    elif "DATE" in cu: col_map["date"] = c
    elif cu in ["PASS_YDS", "PASSING_YARDS"]: col_map["PASS_YDS"] = c
    elif cu in ["RUSH_YDS", "RUSHING_YARDS"]: col_map["RUSH_YDS"] = c
    elif cu in ["REC_YDS", "RECEIVING_YARDS"]: col_map["REC_YDS"] = c
    elif cu in ["RECEPTIONS", "REC"]: col_map["RECEPTIONS"] = c
    elif cu in ["PASS_TDS", "PASSING_TDS"]: col_map["PASS_TDS"] = c

p_col = col_map.get("player")
w_col = col_map.get("week")
if not p_col or not w_col:
    print("Could not detect player/week columns in nfl_player_logs.csv.")
    exit()

df[w_col] = pd.to_numeric(df[w_col], errors="coerce")
df = df.dropna(subset=[p_col, w_col]).sort_values(by=[p_col, w_col])

STAT_CONFIG = {
    "PASS_YDS":   {"min_avg": 175.0, "std": 48.0, "step": 1.0},
    "RUSH_YDS":   {"min_avg": 38.0,  "std": 24.0, "step": 1.0},
    "REC_YDS":    {"min_avg": 35.0,  "std": 23.0, "step": 1.0},
    "RECEPTIONS": {"min_avg": 3.0,   "std": 1.8,  "step": 0.5},
    "PASS_TDS":   {"min_avg": 1.0,   "std": 0.85, "step": 0.5},
}

new_rows = []
for pname, pgrp in df.groupby(p_col):
    pgrp = pgrp.sort_values(by=w_col).reset_index(drop=True)
    if len(pgrp) < 4:
        continue
    for idx in range(3, len(pgrp)):
        prior = pgrp.iloc[:idx]
        curr = pgrp.iloc[idx]
        wk = int(curr[w_col])
        opp = str(curr[col_map["opp"]]) if "opp" in col_map else "OPP"
        g_date = str(curr[col_map["date"]])[:10] if "date" in col_map else f"2026-W{wk:02d}"

        for st_code, cfg in STAT_CONFIG.items():
            scol = col_map.get(st_code)
            if not scol or pd.isna(curr[scol]):
                continue
            vals = pd.to_numeric(prior[scol], errors="coerce").dropna()
            if len(vals) < 3:
                continue
            season_avg = float(vals.mean())
            if season_avg < cfg["min_avg"]:
                continue

            l3_avg = float(vals.tail(3).mean())
            # Simulated standard sportsbook line anchored to season average rounded to .5
            book_line = round(season_avg * 2.0) / 2.0
            if book_line == season_avg:
                book_line += 0.5

            # Weighted projection (55% recent 3-game form + 45% season baseline)
            proj = round((l3_avg * 0.55) + (season_avg * 0.45), 1)
            diff = proj - book_line
            z = abs(diff) / cfg["std"]
            win_prob = min(70.0, max(50.5, round(50.0 + (math.erf(z / math.sqrt(2.0)) * 50.0), 1)))

            if win_prob < 60.0:
                continue

            pick = "OVER" if diff > 0 else "UNDER"
            actual = float(curr[scol])
            if actual == book_line:
                continue
            result = "WIN" if ((pick == "OVER" and actual > book_line) or (pick == "UNDER" and actual < book_line)) else "LOSS"

            new_rows.append({
                "Date": g_date,
                "Player": pname,
                "Opponent": opp,
                "Stat": st_code,
                "Pick": pick,
                "Book Line": book_line,
                "Model Proj": proj,
                "Win Prob %": win_prob,
                "Actual": actual,
                "Result": result,
                "SPORT": "NFL"
            })

if new_rows:
    nfl_hist_df = pd.DataFrame(new_rows)
    if os.path.exists(ph_path) and os.path.getsize(ph_path) > 5:
        existing_ph = pd.read_csv(ph_path)
        if "SPORT" not in existing_ph.columns:
            existing_ph["SPORT"] = "NBA"
        # Replace any old backfilled NFL rows cleanly while preserving all NBA/CS2 rows
        existing_ph = existing_ph[existing_ph["SPORT"] != "NFL"]
        combined = pd.concat([existing_ph, nfl_hist_df], ignore_index=True)
    else:
        combined = nfl_hist_df

    combined.to_csv(ph_path, index=False)
    w = int((nfl_hist_df["Result"] == "WIN").sum())
    l = int((nfl_hist_df["Result"] == "LOSS").sum())
    print(f"✅ Backfilled {len(nfl_hist_df)} graded 2026 NFL plays: {w}W - {l}L ({w/max(1,w+l)*100:.1f}%)!")
    for st, sgrp in nfl_hist_df.groupby("Stat"):
        sw = int((sgrp["Result"] == "WIN").sum())
        sl = int((sgrp["Result"] == "LOSS").sum())
        print(f"   {st}: {sw}W - {sl}L ({sw/max(1,sw+sl)*100:.1f}%)")
else:
    print("⚠️ No qualifying NFL backfill plays generated — check nfl_player_logs.csv.")
