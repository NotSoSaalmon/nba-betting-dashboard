import os
import pandas as pd
from model_engine import calculate_projection

STATS = ["PTS", "REB", "AST", "FG3M", "PRA", "PA", "PR", "RA"]

def round_half(val):
    x = round(float(val) * 2.0) / 2.0
    return x + 0.5 if x.is_integer() else x

def run():
    if not os.path.exists("nba_5yr_logs.parquet"):
        print("nba_5yr_logs.parquet not found — run train_nba_5yr_params.py first.")
        return

    df = pd.read_parquet("nba_5yr_logs.parquet")
    df["GAME_DATE"] = pd.to_datetime(df["GAME_DATE"])
    test = df[(df["SEASON"] == "2025-26") & (df["MIN"] >= 15.0)].copy()

    # Sample the 45 highest-minute players so the full-season walk-forward finishes in ~20 seconds
    top_players = (
        test.groupby("PLAYER_NAME")["MIN"]
        .count()
        .sort_values(ascending=False)
        .head(45)
        .index.tolist()
    )
    test = test[test["PLAYER_NAME"].isin(top_players)].sort_values(["PLAYER_NAME", "GAME_DATE"])

    rows = []
    print(f"Backtesting live model_engine.calculate_projection across {len(top_players)} players (2025-26)...")
    for pname, grp in test.groupby("PLAYER_NAME", sort=False):
        grp = grp.sort_values("GAME_DATE").reset_index(drop=True)
        for idx in range(15, len(grp)):
            cur = grp.iloc[idx]
            # calculate_projection expects most-recent game first
            prior = grp.iloc[:idx].iloc[::-1].reset_index(drop=True)
            matchup = str(cur.get("MATCHUP", ""))
            opp = matchup.split("vs.")[-1].strip() if "vs." in matchup else matchup.split("@")[-1].strip()

            for st in STATS:
                line = round_half(prior[st].median())
                if line <= 0.5:
                    continue
                actual = float(cur[st])
                if actual == line:
                    continue
                res = calculate_projection(
                    prior,
                    None,
                    pname,
                    st,
                    opp,
                    line,
                    sharp_over_prob=50.0,
                )
                lean, win_prob = res[1], float(res[2])
                if win_prob >= 60.0:
                    won = (actual > line) if lean == "OVER" else (actual < line)
                    rows.append({"Stat": st, "Pick": lean, "Prob": win_prob, "Won": int(won)})

    out = pd.DataFrame(rows)
    if out.empty:
        print("No 60.0%+ plays triggered.")
        return

    w, tot = int(out["Won"].sum()), len(out)
    print(f"\n=== Current NBA Model Walk-Forward Backtest (60.0%+): {w}W - {tot - w}L ({w / tot * 100:.1f}%) ===")
    for (st, pk), g in out.groupby(["Stat", "Pick"]):
        gw, gt = int(g["Won"].sum()), len(g)
        print(f"  {st:4s} {pk:5s}: {gw:4d}W - {gt - gw:4d}L ({gw / gt * 100:5.1f}%)")

if __name__ == "__main__":
    run()
