import os
import pandas as pd
import requests

s = chr(47)
ESPN_INJ_URL = (
    "https:" + s + s + ".".join(["site", "api", "espn", "com"])
    + s + "apis" + s + "site" + s + "v2" + s + "sports" + s
    + "basketball" + s + "nba" + s + "injuries"
)

def run():
    out_rows, gtd_rows = [], []
    try:
        r = requests.get(ESPN_INJ_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        if r.status_code != 200:
            print(f"ESPN injuries status {r.status_code}")
            return
        data = r.json()
        for team_blk in data.get("injuries", []):
            team_name = str(team_blk.get("displayName", "")).strip()
            for item in team_blk.get("injuries", []):
                athlete = item.get("athlete") or {}
                pname = str(athlete.get("displayName", "")).strip()
                st_raw = str(item.get("status", "")).strip()
                st_up = st_raw.upper()
                if not pname:
                    continue
                if "OUT" in st_up or "SUSP" in st_up:
                    out_rows.append({"PLAYER_NAME": pname, "TEAM": team_name, "STATUS": "OUT"})
                elif any(k in st_up for k in ("QUESTIONABLE", "DOUBTFUL", "DAY-TO-DAY", "GTD")):
                    gtd_rows.append({"PLAYER_NAME": pname, "TEAM": team_name, "STATUS": "GTD"})
    except Exception as exc:
        print(f"Injury auto-sync warning: {exc}")
        return

    cols = ["PLAYER_NAME", "TEAM", "STATUS"]
    pd.DataFrame(out_rows, columns=cols).drop_duplicates(subset=["PLAYER_NAME"]).to_csv("injuries_out.csv", index=False)
    pd.DataFrame(gtd_rows, columns=cols).drop_duplicates(subset=["PLAYER_NAME"]).to_csv("injuries_gtd.csv", index=False)
    print(f"Auto-synced {len(out_rows)} OUT and {len(gtd_rows)} GTD/Questionable NBA players")

if __name__ == "__main__":
    run()
