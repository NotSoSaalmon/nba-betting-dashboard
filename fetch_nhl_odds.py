import os, requests, pandas as pd, tomllib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
now_utc = datetime.now(timezone.utc)
today_cst = now_utc.astimezone(tz).strftime("%Y-%m-%d")

secrets_path = ".streamlit/secrets.toml" if os.path.exists(".streamlit/secrets.toml") else "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
ODDS_KEY = ""
if os.path.exists(secrets_path):
    ODDS_KEY = tomllib.load(open(secrets_path, "rb")).get("ODDS_API_KEY", "").strip()

s = chr(47)
BASE = "https:" + s + s + ".".join(["api", "the-odds-api", "com"]) + s + "v4" + s + "sports" + s + "icehockey_nhl"

MARKET_MAP = {
    "player_shots_on_goal": "SOG",
    "player_points": "PTS",
    "player_goals": "GOALS",
    "player_assists": "AST",
    "player_power_play_points": "PPP",
    "player_total_saves": "SAVES",
    "player_hits": "HITS",
    "player_faceoffs_won": "FOW",
}

def american_to_prob(odds):
    o = float(odds)
    return (100.0 / (o + 100.0)) if o > 0 else (abs(o) / (abs(o) + 100.0))

if __name__ == "__main__":
    if not ODDS_KEY:
        print("⚠️ ODDS_API_KEY missing")
        exit()

    ev_r = requests.get(f"{BASE}/events", params={"apiKey": ODDS_KEY}, timeout=15)
    events = ev_r.json() if ev_r.status_code == 200 else []
    upcoming = [e for e in events if str(e.get("commence_time", "")) > now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")]
    print(f"Found {len(upcoming)} upcoming NHL games. Pulling cross-book player props...")

    rows = []
    for ev in upcoming[:14]:
        eid = ev["id"]
        home, away = ev.get("home_team", ""), ev.get("away_team", "")
        ct_raw = str(ev.get("commence_time", ""))
        ct_cst = datetime.fromisoformat(ct_raw.replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d %H:%M") if ct_raw else ""
        game_total = 6.0
        pp_lines, sharp_probs = {}, {}

        # Query totals + each player prop market safely
        for mkey in ["totals"] + list(MARKET_MAP.keys()):
            r = requests.get(
                f"{BASE}/events/{eid}/odds",
                params={"apiKey": ODDS_KEY, "regions": "us,us_dfs", "markets": mkey, "oddsFormat": "american"},
                timeout=10
            )
            if r.status_code != 200:
                continue
            for bm in r.json().get("bookmakers", []):
                bkey = bm["key"]
                for mkt in bm.get("markets", []):
                    if mkey == "totals" and bkey in ["draftkings", "fanduel"]:
                        for out in mkt.get("outcomes", []):
                            if out.get("point"):
                                game_total = float(out["point"])
                    elif mkey in MARKET_MAP:
                        st_code = MARKET_MAP[mkey]
                        by_p = {}
                        for out in mkt.get("outcomes", []):
                            pname = str(out.get("description") or out.get("name") or "").strip()
                            side = str(out.get("name", "")).lower()
                            pt = out.get("point")
                            pr = out.get("price")
                            if pname and pt is not None and pr is not None:
                                by_p.setdefault(pname, {})[side] = (float(pt), float(pr))
                        for pname, sides in by_p.items():
                            if bkey == "prizepicks" and ("over" in sides or "more" in sides):
                                pp_lines[(pname, st_code)] = (sides.get("over") or sides.get("more"))[0]
                            elif bkey in ["draftkings", "fanduel"] and "over" in sides and "under" in sides:
                                pt_s, pr_o = sides["over"]
                                _, pr_u = sides["under"]
                                po, pu = american_to_prob(pr_o), american_to_prob(pr_u)
                                novig = round((po / max(0.01, po + pu)) * 100.0, 2)
                                sharp_probs.setdefault((pname, st_code), []).append((pt_s, novig))

        for (pname, st_code), line_val in pp_lines.items():
            s_list = sharp_probs.get((pname, st_code), [])
            mkt_line = round(sum(x[0] for x in s_list) / len(s_list), 2) if s_list else line_val
            sh_over = round(sum(x[1] for x in s_list) / len(s_list), 2) if s_list else 50.0
            rows.append({
                "FETCH_DATE": today_cst,
                "COMMENCE_TIME": ct_cst,
                "GAME": f"{away} @ {home}",
                "PLAYER_NAME": pname,
                "STAT": st_code,
                "LINE": line_val,
                "MARKET_LINE": mkt_line,
                "SHARP_OVER_PROB": sh_over,
                "GAME_TOTAL": game_total
            })

    out_df = pd.DataFrame(rows).drop_duplicates(subset=["PLAYER_NAME", "STAT"]) if rows else pd.DataFrame(columns=["FETCH_DATE", "COMMENCE_TIME", "GAME", "PLAYER_NAME", "STAT", "LINE", "MARKET_LINE", "SHARP_OVER_PROB", "GAME_TOTAL"])
    if not out_df.empty:
        out_df.to_csv("nhl_live_odds.csv", index=False)
    print(f"✅ Saved {len(out_df)} cross-book NHL PrizePicks lines across {out_df['STAT'].nunique() if not out_df.empty else 0} categories!")
    if not out_df.empty:
        print(out_df["STAT"].value_counts().to_string())
