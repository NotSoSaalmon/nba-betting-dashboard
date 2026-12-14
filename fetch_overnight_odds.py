import os, requests, pandas as pd, tomllib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
now_utc = datetime.now(timezone.utc)
today_cst = now_utc.astimezone(tz).strftime("%Y-%m-%d")

secrets_path = "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
ODDS_KEY = ""
if os.path.exists(secrets_path):
    with open(secrets_path, "rb") as f:
        ODDS_KEY = tomllib.load(f).get("ODDS_API_KEY", "").strip()

s = chr(47)
ROOT = "https:" + s + s + ".".join(["api", "the-odds-api", "com"]) + s + "v4" + s + "sports"

def american_to_prob(odds):
    o = float(odds)
    return (100.0 / (o + 100.0)) if o > 0 else (abs(o) / (abs(o) + 100.0))

if __name__ == "__main__":
    if not ODDS_KEY:
        print("⚠️ ODDS_API_KEY missing")
        exit()

    sp_resp = requests.get(ROOT, params={"apiKey": ODDS_KEY}, timeout=15)
    all_sports = sp_resp.json() if sp_resp.status_code == 200 else []
    target_keys = [
        sp["key"] for sp in all_sports
        if sp.get("active") and (
            sp["key"].startswith("tennis_atp_")
            or sp["key"].startswith("tennis_wta_")
            or sp["key"] in ["basketball_nbl", "basketball_euroleague"]
        )
    ]
    print("Active Overnight Tennis/NBL/Euro leagues:", target_keys)

    rows = []
    for skey in target_keys:
        sport_label = "🎾 Tennis" if "tennis" in skey else ("🏀 NBL" if "nbl" in skey else "🏀 EuroLeague")
        ev_r = requests.get(f"{ROOT}/{skey}/events", params={"apiKey": ODDS_KEY}, timeout=12)
        if ev_r.status_code != 200:
            continue
        for ev in ev_r.json()[:15]:
            ct_raw = str(ev.get("commence_time", "")).strip()
            if not ct_raw:
                continue
            ct_dt = datetime.fromisoformat(ct_raw.replace("Z", "+00:00"))
            if ct_dt <= now_utc:
                continue
            ct_cst = ct_dt.astimezone(tz).strftime("%Y-%m-%d %H:%M")
            home, away = ev.get("home_team", ""), ev.get("away_team", "")
            match_str = f"{away} vs {home}"

            mkts = "totals,spreads" if "tennis" in skey else "totals,player_points,player_rebounds,player_assists"
            r = requests.get(
                f"{ROOT}/{skey}/events/{ev['id']}/odds",
                params={"apiKey": ODDS_KEY, "regions": "us,us_dfs", "markets": mkts, "oddsFormat": "american"},
                timeout=10
            )
            if r.status_code != 200:
                continue
            pp_lines, sharp_probs = {}, {}
            for bm in r.json().get("bookmakers", []):
                bkey = bm["key"]
                for mkt in bm.get("markets", []):
                    mk = mkt["key"]
                    by_ent = {}
                    for out in mkt.get("outcomes", []):
                        ent = str(out.get("description") or match_str).strip()
                        side = str(out.get("name", "")).lower()
                        pt = out.get("point")
                        pr = out.get("price")
                        if pt is not None and pr is not None:
                            by_ent.setdefault(ent, {})[side] = (float(pt), float(pr))
                    for ent, sides in by_ent.items():
                        if bkey == "prizepicks" and "over" in sides:
                            pp_lines[(ent, mk)] = sides["over"][0]
                        elif bkey in ["draftkings", "fanduel"] and "over" in sides and "under" in sides:
                            pt_s, pr_o = sides["over"]
                            _, pr_u = sides["under"]
                            po, pu = american_to_prob(pr_o), american_to_prob(pr_u)
                            novig = round((po / max(0.01, po + pu)) * 100.0, 2)
                            sharp_probs.setdefault((ent, mk), []).append((pt_s, novig))

            for (ent, mk), line_val in pp_lines.items():
                s_list = sharp_probs.get((ent, mk), [])
                if not s_list:
                    continue
                mkt_line = round(sum(x[0] for x in s_list) / len(s_list), 2)
                over_prob = round(sum(x[1] for x in s_list) / len(s_list), 2)
                lean = "OVER" if over_prob >= 50.0 else "UNDER"
                win_prob = over_prob if lean == "OVER" else round(100.0 - over_prob, 1)
                if win_prob < 55.0:
                    continue
                rows.append({
                    "FETCH_DATE": today_cst,
                    "COMMENCE_TIME": ct_cst,
                    "Sport": sport_label,
                    "Match": match_str,
                    "Player / Match": ent,
                    "Stat": mk.replace("player_", "").upper(),
                    "Pick": lean,
                    "PrizePicks Line": line_val,
                    "Market Line": mkt_line,
                    "Win Prob": f"{win_prob:.1f}%",
                    "_prob": win_prob
                })

    out_df = pd.DataFrame(rows).sort_values(by="_prob", ascending=False) if rows else pd.DataFrame(columns=["FETCH_DATE", "COMMENCE_TIME", "Sport", "Match", "Player / Match", "Stat", "Pick", "PrizePicks Line", "Market Line", "Win Prob", "_prob"])
    out_df.to_csv("/Users/rasheedwhiters/nba_project/overnight_odds.csv", index=False)
    print(f"✅ Saved {len(out_df)} cross-book Overnight Tennis/NBL/Euro edges for {today_cst}!")
