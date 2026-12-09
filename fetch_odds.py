import sys
import requests
import pandas as pd
import tomllib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

local_tz = ZoneInfo("America/Chicago")
offset_days = int(sys.argv.pop()) if len(sys.argv) > 1 else 0
target_date = (datetime.now(local_tz) + timedelta(days=offset_days)).strftime("%Y-%m-%d")

stat_map = {
    "Points": "PTS",
    "Rebounds": "REB",
    "Assists": "AST",
    "Pts+Rebs+Asts": "PRA",
    "Rebs+Asts": "RA"
}

nba_teams = {
    "ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BKN": "Brooklyn Nets",
    "CHA": "Charlotte Hornets", "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers",
    "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets", "DET": "Detroit Pistons",
    "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
    "LAC": "Los Angeles Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies",
    "MIA": "Miami Heat", "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves",
    "NOP": "New Orleans Pelicans", "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder",
    "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers", "PHX": "Phoenix Suns",
    "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs",
    "TOR": "Toronto Raptors", "UTA": "Utah Jazz", "WAS": "Washington Wizards"
}

rows = []
try:
    pp_url = "https://prizepicks.com"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/json"
    }
    resp = requests.get(pp_url, params={"league_id": 7, "per_page": 500, "single_stat": "true"}, headers=headers, timeout=15)
    if resp.status_code == 200:
        payload = resp.json()
        included = {item["id"]: item for item in payload.get("included", [])}

        for proj in payload.get("data", []):
            attrs = proj.get("attributes", {})
            # Strictly keep standard lines (excludes Goblins and Demons!)
            if attrs.get("odds_type", "standard") != "standard":
                continue
            stat_code = stat_map.get(attrs.get("stat_type", ""))
            if not stat_code:
                continue

            start_str = attrs.get("start_time", "")
            if start_str:
                game_dt = datetime.fromisoformat(start_str).astimezone(local_tz).strftime("%Y-%m-%d")
                if game_dt != target_date:
                    continue

            p_id = proj.get("relationships", {}).get("new_player", {}).get("data", {}).get("id")
            p_info = included.get(p_id, {}).get("attributes", {})
            p_name = p_info.get("display_name") or p_info.get("name")
            team_abbr = p_info.get("team", "")
            opp_abbr = attrs.get("description", "").replace("@ ", "").replace("vs ", "").strip()

            home_team = nba_teams.get(team_abbr, team_abbr)
            away_team = nba_teams.get(opp_abbr, opp_abbr)
            if "@" in attrs.get("description", ""):
                home_team, away_team = away_team, home_team

            if p_name:
                rows.append({
                    "FETCH_DATE": target_date,
                    "PLAYER_NAME": p_name,
                    "STAT": stat_code,
                    "LINE": float(attrs["line_score"]),
                    "BOOK": "PrizePicks",
                    "MARKET_LINE": float(attrs["line_score"]),
                    "SHARP_OVER_PROB": 50.0,
                    "HOME_TEAM": home_team,
                    "AWAY_TEAM": away_team,
                    "GAME_TOTAL": 226.0,
                    "SPREAD": 0.0
                })
except Exception as e:
    print("Direct PrizePicks feed note:", e)

odds_df = pd.DataFrame(rows)
if not odds_df.empty:
    odds_df = odds_df.drop_duplicates(subset=["PLAYER_NAME", "STAT"])
    odds_df.to_csv("/Users/rasheedwhiters/nba_project/live_odds.csv", index=False)
    print(f"✅ 0 API Credits Used! Saved {len(odds_df)} standard PrizePicks lines (Goblins/Demons excluded) for {target_date}!")
else:
    print(f"No standard PrizePicks lines posted yet for {target_date} (0 API credits used).")
