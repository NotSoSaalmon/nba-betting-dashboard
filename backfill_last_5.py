import os
import pandas as pd
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from model_engine import load_all_data, calculate_projection, team_abbr_map

BASE = "/Users/rasheedwhiters/nba_project/"
HISTORY_FILE = f"{BASE}pick_history.csv"

all_players_df, teams_df, shot_df, track_df, dvp_table, inj_df = load_all_data(BASE)
local_tz = ZoneInfo("America/Chicago")
today_dt = datetime.now(local_tz).date()
today_str = today_dt.strftime("%Y-%m-%d")

# Target the last 5 days before today
target_dates = [(today_dt - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5, 0, -1)]
print("Backfilling all 5 categories for dates:", target_dates)

if os.path.exists(HISTORY_FILE):
    hist_df = pd.read_csv(HISTORY_FILE)
    # Remove any existing rows from those 5 dates or PENDING rows so we replace cleanly
    hist_df = hist_df[(~hist_df["Date"].isin(target_dates)) & (hist_df["Result"] != "PENDING")].copy()
else:
    hist_df = pd.DataFrame(columns=[
        "Date", "Player", "Opponent", "Stat", "Pick", "Book Line",
        "Model Proj", "Win Prob %", "Actual", "Result"
    ])

all_players_df["DATE_STR"] = all_players_df["GAME_DATE"].dt.strftime("%Y-%m-%d")
new_rows = []

for g_date in target_dates:
    prior_logs = all_players_df[all_players_df["DATE_STR"] < g_date].copy()
    tonight_games = all_players_df[all_players_df["DATE_STR"] == g_date].copy()
    if prior_logs.empty or tonight_games.empty:
        continue

    day_candidates = []
    active_tonight = tonight_games[tonight_games["MIN"] >= 20]

    for _, game_row in active_tonight.iterrows():
        p_name = game_row["PLAYER_NAME"]
        p_df = prior_logs[prior_logs["PLAYER_NAME"] == p_name]
        if len(p_df) < 8:
            continue

        matchup = str(game_row["MATCHUP"])
        is_home = "vs." in matchup
        opp_abbr = matchup.split(" ")[-1]
        opponent = team_abbr_map.get(opp_abbr, opp_abbr)

        for stat in ["PTS", "REB", "AST", "PRA", "RA"]:
            valid_prior = p_df[p_df["MIN"] >= 15].head(10)
            if len(valid_prior) < 5:
                continue
            proxy_line = round(valid_prior[stat].mean() * 2) / 2
            if proxy_line < 3.5:
                continue

            proj, lean, win_prob, pct_edge, is_b2b, proj_min, p_pos, dvp_label, *_ = calculate_projection(
                p_df, prior_logs, p_name, stat, opponent, proxy_line,
                teams_df, shot_df, track_df, dvp_table,
                out_players_set=set(), is_home=is_home
            )

            # Enforce strict DvP alignment (OVER = Soft, UNDER = Tough)
            if (lean == "OVER" and "Soft" not in dvp_label) or (lean == "UNDER" and "Tough" not in dvp_label):
                continue

            actual_val = float(game_row[stat])
            if actual_val == proxy_line:
                res = "PUSH"
            elif (lean == "OVER" and actual_val > proxy_line) or (lean == "UNDER" and actual_val < proxy_line):
                res = "WIN"
            else:
                res = "LOSS"

            day_candidates.append({
                "Date": g_date,
                "Player": p_name,
                "Opponent": opponent,
                "Stat": stat,
                "Pick": lean,
                "Book Line": proxy_line,
                "Model Proj": round(proj, 1),
                "Win Prob %": round(win_prob, 1),
                "Actual": actual_val,
                "Result": res
            })

    if day_candidates:
        day_df = pd.DataFrame(day_candidates).sort_values(by="Win Prob %", ascending=False)
        all_tabs_15 = pd.concat([
            day_df[day_df["Stat"] == s].head(15)
            for s in ["PTS", "REB", "AST", "PRA", "RA"]
        ]).sort_values(by="Win Prob %", ascending=False)
        new_rows.append(all_tabs_15)

if new_rows:
    backfilled = pd.concat(new_rows, ignore_index=True)
    combined = pd.concat([backfilled, hist_df], ignore_index=True).sort_values(by=["Date", "Win Prob %"], ascending=[False, False])
    combined.to_csv(HISTORY_FILE, index=False)
    print(f"Successfully backfilled {len(backfilled)} graded picks across all 5 categories for the last 5 days!")
else:
    print("No new games found to backfill for the last 5 days.")
