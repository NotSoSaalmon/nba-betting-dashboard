from datetime import timezone
import os, requests, pandas as pd, tomllib
from datetime import datetime
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
today_cst = datetime.now(tz).strftime("%Y-%m-%d")

secrets_path = ".streamlit/secrets.toml" if os.path.exists(".streamlit/secrets.toml") else "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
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
    print(f"Found {len(events)} NFL events. Pulling all open prop categories...")

    rows = []
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # STRICT_UNSTARTED_FILTER
    upcoming_evs = [e for e in events if str(e.get("commence_time", "")) > now_iso]
    for ev in upcoming_evs[:16]:
        eid = ev["id"]
        home, away = ev.get("home_team", ""), ev.get("away_team", "")
        game_total, home_spread = 45.5, 0.0
        pp_lines, sharp_probs = {}, {}

        # Fetch spreads, totals, and each market individually so a 422 on one market never blocks the others
        all_mkts = ["spreads", "totals"] + list(MARKET_MAP.keys())
        for mkey in all_mkts:
            r = requests.get(
                f"{BASE}/events/{eid}/odds",
                params={"apiKey": ODDS_KEY, "regions": "us,us_dfs", "markets": mkey, "oddsFormat": "american"},
                timeout=10
            )
            if r.status_code != 200:
                continue
            data = r.json()
            for bm in data.get("bookmakers", []):
                bkey = bm["key"]
                for mkt in bm.get("markets", []):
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
                            desc = str(out.get("description") or "").strip()
                            nm = str(out.get("name") or "").strip()
                            # Handle Anytime TD where description is empty and name is the player's name
                            if desc:
                                pname, side = desc, nm.lower()
                            else:
                                pname, side = nm, "yes"
                            pt = float(out.get("point") if out.get("point") is not None else 0.5)
                            pr = out.get("price")
                            if pname and pr is not None:
                                by_player.setdefault(pname, {})[side] = (pt, pr)

                        for pname, sides in by_player.items():
                            if bkey == "prizepicks":
                                first_side = next(iter(sides.values()))
                                pp_lines[(pname, st_code)] = first_side[0]
                            elif bkey in ["draftkings", "fanduel"]:
                                if "over" in sides and "under" in sides:
                                    pt_s, pr_o = sides["over"]
                                    _, pr_u = sides["under"]
                                    po, pu = american_to_prob(pr_o), american_to_prob(pr_u)
                                    novig = round((po / max(0.01, po + pu)) * 100.0, 2)
                                    sharp_probs.setdefault((pname, st_code), []).append((pt_s, novig))
                                elif "yes" in sides:
                                    pt_s, pr_y = sides["yes"]
                                    # Account for ~14% typical sportsbook TD vig when No isn't listed
                                    py = american_to_prob(pr_y)
                                    novig = round(max(15.0, min(78.0, py * 86.0)), 2)
                                    sharp_probs.setdefault((pname, st_code), []).append((pt_s, novig))

        for (pname, st_code), line_val in pp_lines.items():
            s_list = sharp_probs.get((pname, st_code), [])
            mkt_line = round(sum(x[0] for x in s_list) / len(s_list), 2) if s_list else line_val
            sh_over = round(sum(x[1] for x in s_list) / len(s_list), 2) if s_list else 50.0
            rows.append({
                "FETCH_DATE": today_cst, "COMMENCE_TIME": datetime.fromisoformat(str(ev.get("commence_time", "")).replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d %H:%M") if ev.get("commence_time") else "", "GAME": f"{away} @ {home}", "PLAYER_NAME": pname,
                "STAT": st_code, "LINE": line_val, "MARKET_LINE": mkt_line,
                "SHARP_OVER_PROB": sh_over, "GAME_TOTAL": game_total, "SPREAD": home_spread
            })

    out_df = pd.DataFrame(rows, columns=["FETCH_DATE", "COMMENCE_TIME", "GAME", "PLAYER_NAME", "STAT", "LINE", "MARKET_LINE", "SHARP_OVER_PROB", "GAME_TOTAL", "SPREAD"]).drop_duplicates(subset=["PLAYER_NAME", "STAT"])
    if not out_df.empty: out_df.to_csv("nfl_live_odds.csv", index=False)
    print(f"✅ Saved {len(out_df)} cross-book NFL lines across {out_df['STAT'].nunique() if not out_df.empty else 0} categories!")
    if not out_df.empty:
        print(out_df["STAT"].value_counts().to_string())
