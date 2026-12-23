import pandas as pd
from backtest_nhl_games import fetch_completed_games

def run():
    games = fetch_completed_games("2025-10-01")
    pair_stats = {}
    for _, home, away, hs, aws in games:
        a, b = sorted([home, away])
        st = pair_stats.setdefault((a, b), {"a_w": 0, "b_w": 0, "a_gd": 0.0, "gp": 0})
        st["gp"] += 1
        if home == a:
            st["a_gd"] += (hs - aws)
            st["a_w" if hs > aws else "b_w"] += 1
        else:
            st["a_gd"] += (aws - hs)
            st["a_w" if aws > hs else "b_w"] += 1

    rows = [
        {
            "TEAM_A": a,
            "TEAM_B": b,
            "A_WINS": st["a_w"],
            "B_WINS": st["b_w"],
            "A_GOAL_DIFF": round(st["a_gd"], 1),
            "GP": st["gp"],
        }
        for (a, b), st in sorted(pair_stats.items())
    ]
    df = pd.DataFrame(rows)
    if not df.empty:
        df.to_csv("nhl_h2h_records.csv", index=False)
    print(f"Saved {len(df)} NHL H2H matchup pairs (2025-10-01 -> today) -> nhl_h2h_records.csv")

if __name__ == "__main__":
    run()
