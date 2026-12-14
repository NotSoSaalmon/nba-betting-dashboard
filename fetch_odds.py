import sys
import requests
import pandas as pd
import tomllib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

with open("/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml", "rb") as f:
    API_KEY = tomllib.load(f)["ODDS_API_KEY"].strip()

s = chr(47)
host = "https:" + s + s + ".".join(["api", "the-odds-api", "com"])

def american_to_implied(odds):
    return (abs(odds) / (abs(odds) + 100.0)) if odds < 0 else (100.0 / (odds + 100.0))

local_tz = ZoneInfo("America/Chicago")
offset_days = int(sys.argv[1]) if len(sys.argv) > 1 else 0
target_date = (datetime.now(local_tz) + timedelta(days=offset_days)).strftime("%Y-%m-%d")

# 1. Fetch Game Lines (Spreads & Totals)
g_resp = requests.get(s.join([host, "v4", "sports", "basketball_nba", "odds"]), params={
    "apiKey": API_KEY, "regions": "us", "markets": "spreads,totals", "bookmakers": "draftkings,fanduel"
}, timeout=15)

game_env = {}
if g_resp.status_code == 200:
    for game in g_resp.json():
        eid = game["id"]
        spread_val, total_val = 0.0, 226.0
        for book in game.get("bookmakers", []):
            for m in book.get("markets", []):
                if m["key"] == "totals" and m["outcomes"]:
                    total_val = next(iter(m["outcomes"]))["point"]
                elif m["key"] == "spreads" and m["outcomes"]:
                    for o in m["outcomes"]:
                        if o["name"] == game["home_team"]:
                            spread_val = abs(o["point"])
            break
        game_env[eid] = {"GAME_TOTAL": total_val, "SPREAD": spread_val}

# 2. Fetch NBA Events for Target Date
resp = requests.get(s.join([host, "v4", "sports", "basketball_nba", "events"]), params={"apiKey": API_KEY}, timeout=15)
if resp.status_code != 200:
    print(f"API Error {resp.status_code}: {resp.text}")
    sys.exit(1)

todays_events = [
    ev for ev in resp.json()
    if datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")).astimezone(local_tz).strftime("%Y-%m-%d") == target_date
]
print(f"Found {len(todays_events)} NBA games scheduled for {target_date}.")

rows = []
market_map = {
    "player_points": "PTS", "player_rebounds": "REB", "player_assists": "AST",
    "player_points_rebounds_assists,player_points_assists,player_points_rebounds": "PRA",
    "player_points_assists": "PA",
    "player_points_rebounds": "PR", "player_rebounds_assists": "RA"
}
rem_credits = resp.headers.get("x-requests-remaining", "?")

for event in todays_events:
    eid, h_team, a_team = event["id"], event["home_team"], event["away_team"]
    env = game_env.get(eid, {"GAME_TOTAL": 226.0, "SPREAD": 0.0})

    p_resp = requests.get(s.join([host, "v4", "sports", "basketball_nba", "events", eid, "odds"]), params={
        "apiKey": API_KEY, "regions": "us_dfs,us",
        "markets": "player_points,player_rebounds,player_assists,player_points_rebounds_assists,player_rebounds_assists",
        "bookmakers": "prizepicks,draftkings,fanduel", "oddsFormat": "american"
    }, timeout=15)

    if p_resp.status_code != 200:
        continue
    rem_credits = p_resp.headers.get("x-requests-remaining", rem_credits)

    for book in p_resp.json().get("bookmakers", []):
        prio = 0 if book["key"] == "prizepicks" else 1
        for m in book.get("markets", []):
            sc = market_map.get(m["key"])
            if not sc:
                continue
            pairs = {}
            for o in m.get("outcomes", []):
                pairs.setdefault((o["description"], o["point"]), {})[o["name"]] = o.get("price", -110)
            for (pn, pt), sides in pairs.items():
                if "Over" in sides and "Under" in sides:
                    io, iu = american_to_implied(sides["Over"]), american_to_implied(sides["Under"])
                    rows.append({
                        "FETCH_DATE": target_date, "PLAYER_NAME": pn, "STAT": sc, "LINE": pt,
                        "BOOK": book["title"], "_priority": prio,
                        "NO_VIG_OVER": round((io / (io + iu)) * 100.0, 2),
                        "HOME_TEAM": h_team, "AWAY_TEAM": a_team,
                        "GAME_TOTAL": env["GAME_TOTAL"], "SPREAD": env["SPREAD"]
                    })

odds_df = pd.DataFrame(rows)
if not odds_df.empty:
    sb = odds_df[odds_df["_priority"] == 1].groupby(["PLAYER_NAME", "STAT"]).agg(
        MARKET_LINE=("LINE", "median"), SHARP_OVER_PROB=("NO_VIG_OVER", "mean")
    ).reset_index()
    odds_df = odds_df.sort_values(by="_priority").drop_duplicates(subset=["PLAYER_NAME", "STAT"]).drop(columns=["_priority"])
    odds_df = pd.merge(odds_df, sb, on=["PLAYER_NAME", "STAT"], how="left")
    odds_df["MARKET_LINE"] = odds_df["MARKET_LINE"].fillna(odds_df["LINE"])
    odds_df["SHARP_OVER_PROB"] = odds_df["SHARP_OVER_PROB"].fillna(50.0)
    # Exclude Goblins/Demons (>1.5 away from sharp book consensus)
    odds_df = odds_df[(odds_df["LINE"] - odds_df["MARKET_LINE"]).abs() <= 1.5]
    odds_df.to_csv("/Users/rasheedwhiters/nba_project/live_odds.csv", index=False)
    pp_cnt = (odds_df["BOOK"] == "PrizePicks").sum()
    print(f"✅ Credits Remaining: {rem_credits} | Saved {len(odds_df)} standard lines ({pp_cnt} PrizePicks) with No-Vig +EV for {target_date}!")
else:
    print(f"0 props returned for {target_date} (Credits Remaining: {rem_credits}).")
