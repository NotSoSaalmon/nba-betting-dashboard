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
        print("⚠️ ODDS_API_KEY missing")
        exit()

    ev_resp = requests.get(f"{BASE}/events", params={"apiKey": ODDS_KEY}, timeout=15)
    events = ev_resp.json() if ev_resp.status_code == 200 else []
    print(f"Found {len(events)} NFL events. Pulling Sunday Week 14 cross-book props...")

    rows = []
    # Query events happening in the next 48 hours (today's Sunday slate + Monday night)
    for ev in events[:16]:
        eid = ev["id"]
        home, away = ev.get("home_team", ""), ev.get("away_team", "")

        game_total, home_spread = 45.5, 0.0
        pp_lines, sharp_probs = {}, {}

        # 1. Core high-liquidity markets guaranteed on Odds API
        core_mkts = "spreads,totals,player_anytime_td,player_pass_yds,player_rush_yds,player_reception_yds,player_receptions,player_pass_tds"
        # 2. Secondary markets (fetched separately so an unsupported market never breaks core props)
        ext_mkts = "player_rush_attempts,player_pass_attempts,player_pass_completions,player_field_goals,player_reception_targets,player_rush_longest,player_pass_longest_completion"

        for mkt_batch in [core_mkts, ext_mkts]:
            r = requests.get(
                f"{BASE}/events/{eid}/odds",
                params={"apiKey": ODDS_KEY, "regions": "us,us_dfs", "markets": mkt_batch, "oddsFormat": "american"},
                timeout=15
            )
            if r.status_code != 200:
                continue
            data = r.json()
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
                                    novig = round((po / max(0.01, po + pu)) * 100.0, 2)
                                    sharp_probs.setdefault((pname, st_code), []).append((pt_s, novig))
                                elif "yes" in sides and "no" in sides:
                                    pt_s, pr_y = sides["yes"]
                                    _, pr_n = sides["no"]
                                    py, pn = american_to_prob(pr_y), american_to_prob(pr_n)
                                    novig = round((py / max(0.01, py + pn)) * 100.0, 2)
                                    sharp_probs.setdefault((pname, st_code), []).append((pt_s, novig))

        for (pname, st_code), line_val in pp_lines.items():
            s_list = sharp_probs.get((pname, st_code), [])
            mkt_line = round(sum(x[0] for x in s_list) / len(s_list), 2) if s_list else line_val
            sh_over = round(sum(x[1] for x in s_list) / len(s_list), 2) if s_list else 50.0
            rows.append({
                "FETCH_DATE": today_cst, "GAME": f"{away} @ {home}", "PLAYER_NAME": pname,
                "STAT": st_code, "LINE": line_val, "MARKET_LINE": mkt_line,
                "SHARP_OVER_PROB": sh_over, "GAME_TOTAL": game_total, "SPREAD": home_spread
            })

    out_df = pd.DataFrame(rows, columns=["FETCH_DATE", "GAME", "PLAYER_NAME", "STAT", "LINE", "MARKET_LINE", "SHARP_OVER_PROB", "GAME_TOTAL", "SPREAD"]).drop_duplicates(subset=["PLAYER_NAME", "STAT"])
    out_df.to_csv("/Users/rasheedwhiters/nba_project/nfl_live_odds.csv", index=False)
    print(f"✅ Saved {len(out_df)} cross-book NFL lines across {out_df['STAT'].nunique() if not out_df.empty else 0} categories for {today_cst}!")
    if not out_df.empty:
        print(out_df.head(10).to_string(index=False))
