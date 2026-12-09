import os
import sys
import requests
import cloudscraper
import pandas as pd
import tomllib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

local_tz = ZoneInfo("America/Chicago")
use_books = "--books" in sys.argv
args = [a for a in sys.argv[1:] if a != "--books"]
offset_days = int(args[0]) if args else 0
target_date = (datetime.now(local_tz) + timedelta(days=offset_days)).strftime("%Y-%m-%d")

def american_to_implied(odds):
    return (abs(odds) / (abs(odds) + 100.0)) if odds < 0 else (100.0 / (odds + 100.0))

# Load any existing morning sportsbook baseline for today so afternoon 0-credit refreshes keep MARKET_LINE & SHARP_OVER_PROB
existing_sb = {}
if os.path.exists("/Users/rasheedwhiters/nba_project/live_odds.csv"):
    old_df = pd.read_csv("/Users/rasheedwhiters/nba_project/live_odds.csv")
    if not old_df.empty and "FETCH_DATE" in old_df.columns and next(iter(old_df["FETCH_DATE"])) == target_date:
        for _, r in old_df.iterrows():
            existing_sb[(r["PLAYER_NAME"], r["STAT"])] = (
                r.get("MARKET_LINE", r["LINE"]),
                r.get("SHARP_OVER_PROB", 50.0),
                r.get("GAME_TOTAL", 226.0),
                r.get("SPREAD", 0.0)
            )

# MODE A: 5:00 AM Morning Cross-Book Scan (PrizePicks + DraftKings/FanDuel via The Odds API)
if use_books:
    with open("/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml", "rb") as f:
        API_KEY = tomllib.load(f)["ODDS_API_KEY"].strip()

    s = chr(47)
    host = "https:" + s + s + ".".join(["api", "the-odds-api", "com"])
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

    resp = requests.get(s.join([host, "v4", "sports", "basketball_nba", "events"]), params={"apiKey": API_KEY}, timeout=15)
    todays_events = [
        ev for ev in (resp.json() if resp.status_code == 200 else [])
        if datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")).astimezone(local_tz).strftime("%Y-%m-%d") == target_date
    ]

    rows = []
    market_map = {
        "player_points": "PTS", "player_rebounds": "REB", "player_assists": "AST",
        "player_points_rebounds_assists": "PRA", "player_rebounds_assists": "RA"
    }
    rem_credits = "?"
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
        odds_df = odds_df[(odds_df["LINE"] - odds_df["MARKET_LINE"]).abs() <= 1.5]
        odds_df.to_csv("/Users/rasheedwhiters/nba_project/live_odds.csv", index=False)
        print(f"Morning Cross-Book Scan Complete (Credits Remaining: {rem_credits}) — Saved {len(odds_df)} standard lines for {target_date}!")
        sys.exit(0)

# MODE B: 0-Credit Direct PrizePicks Standard Feed (Preserves morning sportsbook baseline)
stat_map = {"Points": "PTS", "Rebounds": "REB", "Assists": "AST", "Pts+Rebs+Asts": "PRA", "Rebs+Asts": "RA"}
nba_teams = {
    "ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BKN": "Brooklyn Nets", "CHA": "Charlotte Hornets",
    "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers", "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets",
    "DET": "Detroit Pistons", "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
    "LAC": "Los Angeles Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies", "MIA": "Miami Heat",
    "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves", "NOP": "New Orleans Pelicans", "NYK": "New York Knicks",
    "OKC": "Oklahoma City Thunder", "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers", "PHX": "Phoenix Suns",
    "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs", "TOR": "Toronto Raptors",
    "UTA": "Utah Jazz", "WAS": "Washington Wizards"
}

rows = []
try:
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", "Accept": "application/json"}
    scraper = cloudscraper.create_scraper(browser={"browser": "chrome", "platform": "darwin", "mobile": False})
    resp = scraper.get("https://prizepicks.com", params={"league_id": 7, "per_page": 500, "single_stat": "true"}, timeout=15)
    if resp.status_code == 200:
        payload = resp.json()
        included = {item["id"]: item for item in payload.get("included", [])}
        for proj in payload.get("data", []):
            attrs = proj.get("attributes", {})
            if attrs.get("odds_type", "standard") != "standard":
                continue
            sc = stat_map.get(attrs.get("stat_type", ""))
            if not sc:
                continue
            start_str = attrs.get("start_time", "")
            if start_str and datetime.fromisoformat(start_str).astimezone(local_tz).strftime("%Y-%m-%d") != target_date:
                continue
            p_id = proj.get("relationships", {}).get("new_player", {}).get("data", {}).get("id")
            p_info = included.get(p_id, {}).get("attributes", {})
            p_name = p_info.get("display_name") or p_info.get("name")
            t_abbr = p_info.get("team", "")
            desc = attrs.get("description", "")
            opp_abbr = desc.replace("@ ", "").replace("vs ", "").strip()
            h_team, a_team = nba_teams.get(t_abbr, t_abbr), nba_teams.get(opp_abbr, opp_abbr)
            if "@" in desc:
                h_team, a_team = a_team, h_team
            if p_name:
                pt = float(attrs["line_score"])
                m_line, s_prob, g_tot, spr = existing_sb.get((p_name, sc), (pt, 50.0, 226.0, 0.0))
                rows.append({
                    "FETCH_DATE": target_date, "PLAYER_NAME": p_name, "STAT": sc, "LINE": pt,
                    "BOOK": "PrizePicks", "MARKET_LINE": m_line, "SHARP_OVER_PROB": s_prob,
                    "HOME_TEAM": h_team, "AWAY_TEAM": a_team, "GAME_TOTAL": g_tot, "SPREAD": spr
                })
except Exception as e:
    print("Direct PrizePicks feed note:", e)

odds_df = pd.DataFrame(rows)
if not odds_df.empty:
    odds_df = odds_df.drop_duplicates(subset=["PLAYER_NAME", "STAT"])
    odds_df.to_csv("/Users/rasheedwhiters/nba_project/live_odds.csv", index=False)
    print(f"✅ 0-Credit Refresh Complete! Saved {len(odds_df)} standard PrizePicks lines (preserving morning book baseline) for {target_date}!")
