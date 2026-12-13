import os, requests, pandas as pd, tomllib
from datetime import datetime
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
today_cst = datetime.now(tz).strftime("%Y-%m-%d")

secrets_path = "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
ODDS_KEY = ""
if os.path.exists(secrets_path):
    with open(secrets_path, "rb") as f:
        ODDS_KEY = tomllib.load(f).get("ODDS_API_KEY", "").strip()

s = chr(47)
BASE = "https:" + s + s + ".".join(["api", "the-odds-api", "com"]) + s + "v4" + s + "sports" + s + "americanfootball_nfl"

MARKET_MAP = {
    "player_anytime_td": "ANYTIME_TD",
    "player_reception_yds": "REC_YDS",
    "player_rush_yds": "RUSH_YDS",
    "player_rush_attempts": "RUSH_ATT",
    "player_pass_attempts": "PASS_ATT",
    "player_pass_tds": "PASS_TDS",
    "player_receptions": "RECEPTIONS",
    "player_fantasy_points": "FANTASY_PP",
    "player_field_goals": "FG_MADE",
    "player_reception_targets": "REC_TARGETS",
    "player_pass_completions": "PASS_COMP",
    "player_pass_longest_completion": "LONGEST_COMP",
    "player_rush_longest": "LONGEST_RUSH",
}

def american_to_prob(odds):
    o = float(odds)
    return (100.0 / (o + 100.0)) if o > 0 else (abs(o) / (abs(o) + 100.0))

if __name__ == "__main__":
    if not ODDS_KEY:
        print("⚠️ ODDS_API_KEY missing in secrets.toml")
        exit()

    ev_resp = requests.get(f"{BASE}/events", params={"apiKey": ODDS_KEY}, timeout=15)
    if ev_resp.status_code != 200:
        print("NFL events error:", ev_resp.status_code)
        exit()

    events = ev_resp.json()
    print(f"Found {len(events)} NFL events. Pulling all 13 cross-book prop categories...")
    markets_str = ",".join(MARKET_MAP.keys())

    rows = []
    for ev in events[:16]:
        eid = ev["id"]
        home, away = ev.get("home_team", ""), ev.get("away_team", "")
        r = requests.get(
            f"{BASE}/events/{eid}/odds",
            params={"apiKey": ODDS_KEY, "regions": "us,us_dfs", "markets": f"spreads,totals,{markets_str}", "oddsFormat": "american"},
            timeout=15
        )
        if r.status_code != 200:
            continue
        data = r.json()

        game_total, home_spread = 45.5, 0.0
        pp_lines = {}
        sharp_probs = {}

        for bm in data.get("bookmakers", []):
            bkey = bm["key"]
            for mkt in bm.get("markets", []):
                mkey = mkt["key"]
                if mkey == "totals" and bkey in ["draftkings", "fanduel"]:
                    for out in mkt.get("outcomes", []):
                        if out.get("point"):
                            game_total = float(out["point"])
                elif mkey == "spreads" and bkey in ["draftkings", "fanduel"]:
                    for out in mkt.get("outcomes", []):
                        if out.get("name") == home and out.get("point") is not None:
                            home_spread = float(out["point"])
                elif mkey in MARKET_MAP:
                    st_code = MARKET_MAP[mkey]
                    by_player = {}
                    for out in mkt.get("outcomes", []):
                        pname = str(out.get("description") or out.get("name") or "").strip()
                        side = str(out.get("name", "")).lower()
                        pt = float(out.get("point") if out.get("point") is not None else 0.5)
                        pr = out.get("price")
                        if pname and pr is not None:
                            by_player.setdefault(pname, {})[side] = (pt, pr)

                    for pname, sides in by_player.items():
                        if bkey == "prizepicks" and ("over" in sides or "yes" in sides):
                            pt_val = sides.get("over", sides.get("yes"))[0]
                            pp_lines[(pname, st_code)] = pt_val
                        elif bkey in ["draftkings", "fanduel"]:
                            if "over" in sides and "under" in sides:
                                pt_s, pr_o = sides["over"]
                                _, pr_u = sides["under"]
                                po, pu = american_to_prob(pr_o), american_to_prob(pr_u)
                                novig_over = round((po / max(0.01, po + pu)) * 100.0, 2)
                                sharp_probs.setdefault((pname, st_code), []).append((pt_s, novig_over))
                            elif "yes" in sides and "no" in sides:
                                pt_s, pr_y = sides["yes"]
                                _, pr_n = sides["no"]
                                py, pn = american_to_prob(pr_y), american_to_prob(pr_n)
                                novig_yes = round((py / max(0.01, py + pn)) * 100.0, 2)
                                sharp_probs.setdefault((pname, st_code), []).append((pt_s, novig_yes))

        for (pname, st_code), line_val in pp_lines.items():
            s_list = sharp_probs.get((pname, st_code), [])
            mkt_line = round(sum(x[0] for x in s_list) / len(s_list), 2) if s_list else line_val
            sh_over = round(sum(x[1] for x in s_list) / len(s_list), 2) if s_list else 50.0
            rows.append({
                "FETCH_DATE": today_cst,
                "GAME": f"{away} @ {home}",
                "PLAYER_NAME": pname,
                "STAT": st_code,
                "LINE": line_val,
                "MARKET_LINE": mkt_line,
                "SHARP_OVER_PROB": sh_over,
                "GAME_TOTAL": game_total,
                "SPREAD": home_spread
            })

    out_df = pd.DataFrame(rows, columns=["FETCH_DATE", "GAME", "PLAYER_NAME", "STAT", "LINE", "MARKET_LINE", "SHARP_OVER_PROB", "GAME_TOTAL", "SPREAD"]).drop_duplicates(subset=["PLAYER_NAME", "STAT"])
    out_df.to_csv("/Users/rasheedwhiters/nba_project/nfl_live_odds.csv", index=False)
    print(f"✅ Saved {len(out_df)} cross-book NFL lines across {out_df['STAT'].nunique() if not out_df.empty else 0} categories for {today_cst}!")
