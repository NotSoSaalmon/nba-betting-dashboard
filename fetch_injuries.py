import requests
import pandas as pd

url = "https://espn.com"
headers = {"User-Agent": "Mozilla/5.0"}

out_players = []
gtd_players = []

try:
    resp = requests.get(url, headers=headers, timeout=15)
    if resp.status_code == 200:
        data = resp.json()
        for team_entry in data.get("injuries", []):
            for inj in team_entry.get("injuries", []):
                status = str(inj.get("status", "")).strip()
                p_name = inj.get("athlete", {}).get("displayName", "").strip()
                if not p_name:
                    continue
                if status.lower() in ["out", "suspension"]:
                    out_players.append({"PLAYER_NAME": p_name, "STATUS": status})
                elif status.lower() in ["questionable", "doubtful", "day-to-day"]:
                    gtd_players.append({"PLAYER_NAME": p_name, "STATUS": status})
except Exception as e:
    print("Injury fetch warning:", e)

pd.DataFrame(out_players, columns=["PLAYER_NAME", "STATUS"]).drop_duplicates(subset=["PLAYER_NAME"]).to_csv("/Users/rasheedwhiters/nba_project/injuries_out.csv", index=False)
pd.DataFrame(gtd_players, columns=["PLAYER_NAME", "STATUS"]).drop_duplicates(subset=["PLAYER_NAME"]).to_csv("/Users/rasheedwhiters/nba_project/injuries_gtd.csv", index=False)
print(f"Saved {len(out_players)} OUT players and {len(gtd_players)} GTD/Questionable players!")
