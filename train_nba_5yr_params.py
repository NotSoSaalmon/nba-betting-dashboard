import json, time
import numpy as np
import pandas as pd
from nba_api.stats.endpoints import leaguegamelog

SEASONS = ["2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
STATS = ["PTS", "REB", "AST", "FG3M", "PRA", "PA", "PR", "RA"]
FEATURES = ["l5_pm", "l10_pm", "l20_pm", "sea_pm", "l10_min", "is_home", "is_b2b"]

def fetch_5_seasons():
    frames = []
    for s in SEASONS:
        print(f"Fetching {s} player game logs...")
        gl = leaguegamelog.LeagueGameLog(season=s, player_or_team_abbreviation="P", season_type_all_star="Regular Season")
        df = gl.get_data_frames()[0]
        df["SEASON"] = s
        frames.append(df)
        time.sleep(0.8)
    full = pd.concat(frames, ignore_index=True)
    full["GAME_DATE"] = pd.to_datetime(full["GAME_DATE"])
    full["MIN"] = pd.to_numeric(full["MIN"], errors="coerce").fillna(0.0)
    for c in ["PTS", "REB", "AST", "FG3M"]:
        full[c] = pd.to_numeric(full[c], errors="coerce").fillna(0.0)
    full["PRA"] = full["PTS"] + full["REB"] + full["AST"]
    full["PA"] = full["PTS"] + full["AST"]
    full["PR"] = full["PTS"] + full["REB"]
    full["RA"] = full["REB"] + full["AST"]
    full = full[full["MIN"] >= 10.0].sort_values(["PLAYER_ID", "GAME_DATE"]).reset_index(drop=True)
    full.to_parquet("nba_5yr_logs.parquet", index=False)
    return full

def build_features(df, stat):
    g = df.groupby(["PLAYER_ID", "SEASON"], sort=False)
    pm = df[stat] / df["MIN"]
    tmp = pd.DataFrame({
        "SEASON": df["SEASON"],
        "y": df[stat].values,
        "min_actual": df["MIN"].values,
        "l5_pm": pm.groupby([df["PLAYER_ID"], df["SEASON"]]).transform(lambda s: s.shift(1).rolling(5, min_periods=3).mean()),
        "l10_pm": pm.groupby([df["PLAYER_ID"], df["SEASON"]]).transform(lambda s: s.shift(1).rolling(10, min_periods=5).mean()),
        "l20_pm": pm.groupby([df["PLAYER_ID"], df["SEASON"]]).transform(lambda s: s.shift(1).rolling(20, min_periods=8).mean()),
        "sea_pm": pm.groupby([df["PLAYER_ID"], df["SEASON"]]).transform(lambda s: s.shift(1).expanding(min_periods=8).mean()),
        "l10_min": g["MIN"].transform(lambda s: s.shift(1).rolling(10, min_periods=5).mean()),
        "is_home": df["MATCHUP"].astype(str).str.contains(r"vs\.").astype(float),
        "is_b2b": (g["GAME_DATE"].diff().dt.days == 1).astype(float),
    })
    return tmp.dropna().reset_index(drop=True)

def fit_ridge(X, y, alpha=25.0):
    Xb = np.column_stack([np.ones(len(X)), X])
    reg = np.eye(Xb.shape[1]) * alpha
    reg[0, 0] = 0.0
    return np.linalg.solve(Xb.T @ Xb + reg, Xb.T @ y)

def run():
    df = fetch_5_seasons()
    params = {}
    for st in STATS:
        d = build_features(df, st)
        # Predict per-minute rate using rolling rates + context, then multiply by l10_min
        train = d[d["SEASON"].isin(["2021-22", "2022-23", "2023-24"])]
        test = d[d["SEASON"].isin(["2024-25", "2025-26"])]
        y_tr = train["y"].values / train["l10_min"].values
        w = fit_ridge(train[FEATURES].values, y_tr)
        pred_te = (np.column_stack([np.ones(len(test)), test[FEATURES].values]) @ w) * test["l10_min"].values
        err = test["y"].values - pred_te
        mae = float(np.mean(np.abs(err)))
        std = float(np.std(err))
        params[st] = {
            "intercept": round(float(w[0]), 5),
            "weights": {f: round(float(v), 5) for f, v in zip(FEATURES, w[1:])},
            "oos_mae": round(mae, 3),
            "oos_resid_std": round(std, 3),
            "test_rows": int(len(test)),
        }
        print(f"{st:4s} | OOS MAE: {mae:.3f} | Resid STD: {std:.3f} | weights={params[st]['weights']}")
    with open("nba_5yr_params.json", "w") as f:
        json.dump(params, f, indent=2)
    print("Saved fitted 5-season parameters -> nba_5yr_params.json")

if __name__ == "__main__":
    run()
