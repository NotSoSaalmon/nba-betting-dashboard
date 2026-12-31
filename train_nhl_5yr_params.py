import json
import math
import time
import numpy as np
import pandas as pd
import requests

s = chr(47)
API = "https:" + s + s + ".".join(["api-web", "nhle", "com"]) + s + "v1"
SRCH = "https:" + s + s + ".".join(["search", "d3", "nhle", "com"]) + s + "api" + s + "v1" + s + "search" + s + "player"

SEASONS = ["20212022", "20222023", "20232024", "20242025", "20252026"]
TRAIN_SEASONS = {"20212022", "20222023", "20232024"}
TEST_SEASONS = {"20242025", "20252026"}

SKATERS = [
    "Connor McDavid", "Nathan MacKinnon", "Auston Matthews", "Leon Draisaitl",
    "David Pastrnak", "Kirill Kaprizov", "Mikko Rantanen", "Nikita Kucherov",
    "Cale Makar", "Jack Hughes", "Artemi Panarin", "Brady Tkachuk",
    "William Nylander", "Quinn Hughes", "Sam Reinhart", "Jack Eichel",
    "Kyle Connor", "Filip Forsberg", "Jason Robertson", "Sebastian Aho",
    "Sidney Crosby", "Alex Ovechkin", "Brayden Point", "Matthew Tkachuk",
    "Mitch Marner", "Roman Josi", "Victor Hedman", "Adam Fox",
]
GOALIES = [
    "Connor Hellebuyck", "Igor Shesterkin", "Jake Oettinger", "Ilya Sorokin",
    "Sergei Bobrovsky", "Andrei Vasilevskiy", "Jeremy Swayman", "Juuse Saros",
    "Thatcher Demko", "Filip Gustavsson", "Jacob Markstrom", "Linus Ullmark",
]

SKATER_STATS = ["SOG", "PTS", "AST", "GOALS", "PPP"]
GOALIE_STATS = ["SAVES", "GA"]
FEATURES = ["l5_pm", "l10_pm", "l20_pm", "sea_pm", "l10_toi", "is_home", "is_b2b"]

def parse_toi(t_str):
    parts = str(t_str or "0:00").split(":")
    return float(parts[0]) + (float(parts[1]) / 60.0) if len(parts) == 2 else 0.0

def lookup_player(name):
    r = requests.get(SRCH, params={"culture": "en-us", "limit": 1, "q": name}, timeout=10)
    hits = r.json() if r.status_code == 200 else []
    if not hits:
        return None, None
    return hits[0]["playerId"], str(hits[0].get("positionCode", "F"))

def fetch_5yr_logs():
    skater_rows, goalie_rows = [], []
    for label, names, is_goalie in [("skaters", SKATERS, False), ("goalies", GOALIES, True)]:
        print(f"Fetching 5 seasons for {len(names)} NHL {label}...")
        for nm in names:
            pid, _ = lookup_player(nm)
            if not pid:
                continue
            for sea in SEASONS:
                try:
                    r = requests.get(f"{API}/player/{pid}/game-log/{sea}/2", timeout=10)
                    logs = r.json().get("gameLog", []) if r.status_code == 200 else []
                except Exception:
                    logs = []
                for g in logs:
                    toi = parse_toi(g.get("toi"))
                    gdate = g.get("gameDate", "")
                    is_home = 1.0 if str(g.get("homeRoadFlag", "")).upper() == "H" else 0.0
                    if is_goalie:
                        if toi < 45.0:
                            continue
                        sa = float(g.get("shotsAgainst", 0) or 0)
                        ga = float(g.get("goalsAgainst", 0) or 0)
                        goalie_rows.append({
                            "PLAYER": nm, "SEASON": sea, "GAME_DATE": gdate,
                            "TOI": toi, "is_home": is_home,
                            "SAVES": max(0.0, sa - ga), "GA": ga,
                        })
                    else:
                        if toi < 8.0:
                            continue
                        skater_rows.append({
                            "PLAYER": nm, "SEASON": sea, "GAME_DATE": gdate,
                            "TOI": toi, "is_home": is_home,
                            "SOG": float(g.get("shots", 0) or 0),
                            "PTS": float(g.get("points", 0) or 0),
                            "AST": float(g.get("assists", 0) or 0),
                            "GOALS": float(g.get("goals", 0) or 0),
                            "PPP": float(g.get("powerPlayPoints", 0) or 0),
                        })
                time.sleep(0.05)
    sdf = pd.DataFrame(skater_rows)
    gdf = pd.DataFrame(goalie_rows)
    for df in (sdf, gdf):
        if not df.empty:
            df["GAME_DATE"] = pd.to_datetime(df["GAME_DATE"])
            df.sort_values(["PLAYER", "GAME_DATE"], inplace=True)
            df.reset_index(drop=True, inplace=True)
    return sdf, gdf

def build_features(df, stat):
    grp = df.groupby(["PLAYER", "SEASON"], sort=False)
    pm = df[stat] / df["TOI"]
    out = pd.DataFrame({
        "SEASON": df["SEASON"],
        "y": df[stat].values,
        "l5_pm": pm.groupby([df["PLAYER"], df["SEASON"]]).transform(lambda s: s.shift(1).rolling(5, min_periods=3).mean()),
        "l10_pm": pm.groupby([df["PLAYER"], df["SEASON"]]).transform(lambda s: s.shift(1).rolling(10, min_periods=5).mean()),
        "l20_pm": pm.groupby([df["PLAYER"], df["SEASON"]]).transform(lambda s: s.shift(1).rolling(20, min_periods=8).mean()),
        "sea_pm": pm.groupby([df["PLAYER"], df["SEASON"]]).transform(lambda s: s.shift(1).expanding(min_periods=8).mean()),
        "l10_toi": grp["TOI"].transform(lambda s: s.shift(1).rolling(10, min_periods=5).mean()),
        "med_line": grp[stat].transform(lambda s: (s.shift(1).expanding(min_periods=8).median() * 2.0).round() / 2.0),
        "is_home": df["is_home"].values,
        "is_b2b": (grp["GAME_DATE"].diff().dt.days == 1).astype(float),
    })
    return out.dropna().reset_index(drop=True)

def fit_ridge(X, y, alpha=25.0):
    Xb = np.column_stack([np.ones(len(X)), X])
    reg = np.eye(Xb.shape[1]) * alpha
    reg[0, 0] = 0.0
    return np.linalg.solve(Xb.T @ Xb + reg, Xb.T @ y)

def norm_cdf_pct(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0))) * 100.0

def run():
    sdf, gdf = fetch_5yr_logs()
    params = {}
    print("\n=== NHL 5-Year Fit & Out-of-Sample Walk-Forward (2024-25 -> 2025-26, 60.0%+) ===")
    for df, stat_list in [(sdf, SKATER_STATS), (gdf, GOALIE_STATS)]:
        if df.empty:
            continue
        for st in stat_list:
            d = build_features(df, st)
            tr = d[d["SEASON"].isin(TRAIN_SEASONS)]
            te = d[d["SEASON"].isin(TEST_SEASONS)]
            if tr.empty or te.empty:
                continue
            w = fit_ridge(tr[FEATURES].values, tr["y"].values / tr["l10_toi"].values)
            raw_w = {f: float(v) for f, v in zip(FEATURES, w[1:])}
            pos_sum = max(0.01, sum(max(0.0, raw_w[k]) for k in ("l5_pm", "l10_pm", "l20_pm", "sea_pm")))
            norm_h = {k: round(max(0.0, raw_w[k]) / pos_sum, 5) for k in ("l5_pm", "l10_pm", "l20_pm", "sea_pm")}
            rate_te = (
                norm_h["l5_pm"] * te["l5_pm"].values
                + norm_h["l10_pm"] * te["l10_pm"].values
                + norm_h["l20_pm"] * te["l20_pm"].values
                + norm_h["sea_pm"] * te["sea_pm"].values
                + raw_w["is_home"] * te["is_home"].values
            )
            pred_te = np.maximum(0.05, rate_te * te["l10_toi"].values)
            err = te["y"].values - pred_te
            mae = float(np.mean(np.abs(err)))
            std = float(np.std(err))
            params[st] = {
                "weights": {**norm_h, "is_home": round(raw_w["is_home"], 5), "is_b2b": round(raw_w["is_b2b"], 5)},
                "oos_mae": round(mae, 3),
                "oos_resid_std": round(std, 3),
                "test_rows": int(len(te)),
            }
            ov_w = ov_l = un_w = un_l = 0
            for pr, ln, ac in zip(pred_te, te["med_line"].values, te["y"].values):
                if ac == ln:
                    continue
                p_ov = norm_cdf_pct((pr - ln) / max(0.25, std))
                lean = "OVER" if pr >= ln else "UNDER"
                wp = p_ov if lean == "OVER" else (100.0 - p_ov)
                if wp < 60.0:
                    continue
                won = (ac > ln) if lean == "OVER" else (ac < ln)
                if lean == "OVER":
                    ov_w += int(won)
                    ov_l += int(not won)
                else:
                    un_w += int(won)
                    un_l += int(not won)
            ov_pct = (ov_w / max(1, ov_w + ov_l)) * 100.0
            un_pct = (un_w / max(1, un_w + un_l)) * 100.0
            print(f"{st:5s} | MAE: {mae:.3f} | STD: {std:.3f} | w={norm_h} | OVER: {ov_w}W-{ov_l}L ({ov_pct:.1f}%) | UNDER: {un_w}W-{un_l}L ({un_pct:.1f}%)")
    with open("nhl_5yr_params.json", "w") as f:
        json.dump(params, f, indent=2)
    print("Saved fitted NHL 5-season parameters -> nhl_5yr_params.json")

if __name__ == "__main__":
    run()
