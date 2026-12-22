import os, requests, pandas as pd, tomllib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
now_utc = datetime.now(timezone.utc)

secrets_path = ".streamlit/secrets.toml" if os.path.exists(".streamlit/secrets.toml") else "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
ODDS_KEY = ""
if os.path.exists(secrets_path):
    ODDS_KEY = tomllib.load(open(secrets_path, "rb")).get("ODDS_API_KEY", "").strip()

def american_to_prob(odds):
    o = float(odds)
    return (100.0 / (o + 100.0)) if o > 0 else (abs(o) / (abs(o) + 100.0))

def run():
    if not ODDS_KEY:
        print("ODDS_API_KEY missing in secrets.toml")
        return

    url = "https://api.the-odds-api.com/v4/sports/basketball_nba/odds"
    params = {
        "apiKey": ODDS_KEY,
        "regions": "us",
        "markets": "h2h,spreads,totals",
        "bookmakers": "draftkings,fanduel,betmgm,caesars,espnbet",
        "oddsFormat": "american",
    }
    r = requests.get(url, params=params, timeout=15)
    if r.status_code != 200:
        print(f"Odds API status {r.status_code}: {r.text[:160]}")
        return

    rows = []
    for g in r.json():
        ct_raw = str(g.get("commence_time", ""))
        if not ct_raw or ct_raw <= now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"):
            continue
        ct_cst = datetime.fromisoformat(ct_raw.replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d %H:%M")
        home, away = g.get("home_team", ""), g.get("away_team", "")
        matchup = f"{away} @ {home}"

        ml_home_probs, ml_away_probs = [], []
        best_home_ml, best_away_ml = None, None
        spread_pts, spread_home_probs = [], []
        best_home_spread = None
        total_pts = []

        for bm in g.get("bookmakers", []):
            bname = bm.get("title", bm.get("key", ""))
            for mkt in bm.get("markets", []):
                mk = mkt.get("key")
                outs = {o.get("name"): o for o in mkt.get("outcomes", [])}
                if mk == "h2h" and home in outs and away in outs:
                    hp = float(outs[home]["price"])
                    ap = float(outs[away]["price"])
                    ph, pa = american_to_prob(hp), american_to_prob(ap)
                    tot = max(0.01, ph + pa)
                    ml_home_probs.append((ph / tot) * 100.0)
                    ml_away_probs.append((pa / tot) * 100.0)
                    if best_home_ml is None or hp > best_home_ml[0]:
                        best_home_ml = (hp, bname)
                    if best_away_ml is None or ap > best_away_ml[0]:
                        best_away_ml = (ap, bname)
                elif mk == "spreads" and home in outs and away in outs:
                    pt = float(outs[home].get("point", 0.0))
                    hp = float(outs[home]["price"])
                    ap = float(outs[away]["price"])
                    ph, pa = american_to_prob(hp), american_to_prob(ap)
                    spread_pts.append(pt)
                    spread_home_probs.append((ph / max(0.01, ph + pa)) * 100.0)
                    if best_home_spread is None or pt > best_home_spread[0] or (pt == best_home_spread[0] and hp > best_home_spread[1]):
                        best_home_spread = (pt, hp, bname)
                elif mk == "totals" and "Over" in outs:
                    total_pts.append(float(outs["Over"].get("point", 0.0)))

        if not ml_home_probs:
            continue

        fair_h = round(sum(ml_home_probs) / len(ml_home_probs), 1)
        fair_a = round(sum(ml_away_probs) / len(ml_away_probs), 1)
        cons_spread = round(sum(spread_pts) / len(spread_pts) * 2.0) / 2.0 if spread_pts else 0.0
        cons_total = round(sum(total_pts) / len(total_pts) * 2.0) / 2.0 if total_pts else 0.0

        # Flag best Moneyline value where offered implied prob beats consensus fair prob
        h_imp = american_to_prob(best_home_ml[0]) * 100.0
        a_imp = american_to_prob(best_away_ml[0]) * 100.0
        h_edge = round(fair_h - h_imp, 1)
        a_edge = round(fair_a - a_imp, 1)

        if h_edge >= a_edge:
            ml_lean = f"{home} ({int(best_home_ml[0]):+d} @ {best_home_ml[1]})"
            ml_edge_str = f"{h_edge:+.1f}% EV"
            sort_ev = h_edge
        else:
            ml_lean = f"{away} ({int(best_away_ml[0]):+d} @ {best_away_ml[1]})"
            ml_edge_str = f"{a_edge:+.1f}% EV"
            sort_ev = a_edge

        sp_home_str = f"{home} {cons_spread:+g}"
        sp_away_str = f"{away} {-cons_spread:+g}"
        best_sp_str = f"{home} {best_home_spread[0]:+g} ({int(best_home_spread[1]):+d} @ {best_home_spread[2]})" if best_home_spread else sp_home_str

        rows.append({
            "Start (CST)": ct_cst,
            "Matchup": matchup,
            "Fair ML (Away / Home)": f"{fair_a:.1f}% / {fair_h:.1f}%",
            "Best ML Edge": ml_lean,
            "ML EV": ml_edge_str,
            "Consensus Spread": f"{sp_away_str} | {sp_home_str}",
            "Best Home Spread": best_sp_str,
            "O/U Total": cons_total,
            "_ev": sort_ev,
        })

    out = pd.DataFrame(rows).sort_values(by="_ev", ascending=False) if rows else pd.DataFrame()
    if not out.empty:
        out.to_csv("nba_game_lines.csv", index=False)
    print(f"Saved {len(out)} upcoming NBA Moneyline & Spread games -> nba_game_lines.csv | Credits Remaining: {r.headers.get('x-requests-remaining')}")

if __name__ == "__main__":
    run()
