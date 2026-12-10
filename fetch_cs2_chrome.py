import subprocess, json, pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
s = chr(47)
leagues_url = "https:" + s + s + ".".join(["api", "prizepicks", "com"]) + s + "leagues"

def chrome_get_json(url):
    script = f'''
    tell application "Google Chrome"
        if not (exists window 1) then make new window
        set newTab to make new tab at end of tabs of window 1 with properties {{URL:"{url}"}}
        delay 3
        set rawText to execute newTab javascript "document.body.innerText"
        close newTab
        return rawText
    end tell
    '''
    res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=20)
    raw = res.stdout.strip()
    return json.loads(raw) if raw.startswith("{") else {}

l_data = chrome_get_json(leagues_url)
cs2_ids = [
    (item["id"], str(item.get("attributes", {}).get("name", "")).upper())
    for item in l_data.get("data", [])
    if any(k in str(item.get("attributes", {}).get("name", "")).upper() for k in ["CS2", "CSGO", "CS:GO", "COUNTER"])
]

rows = []
for lid, _ in cs2_ids:
    p_url = "https:" + s + s + ".".join(["api", "prizepicks", "com"]) + s + f"projections?league_id={lid}&per_page=500&single_stat=true"
    payload = chrome_get_json(p_url)
    included = {item["id"]: item for item in payload.get("included", [])}
    for proj in payload.get("data", []):
        attrs = proj.get("attributes", {})
        if attrs.get("odds_type", "standard") != "standard":
            continue
        st_low = str(attrs.get("stat_type", "")).lower().strip()
        if "maps 1-2" not in st_low:
            continue
        if "headshot" in st_low:
            sc = "MAPS_1_2_HS"
        elif "kill" in st_low:
            sc = "MAPS_1_2_KILLS"
        else:
            continue

        start_raw = str(attrs.get("start_time", "")).strip()
        start_cst = ""
        if start_raw:
            try:
                start_cst = datetime.fromisoformat(start_raw.replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d %H:%M")
            except Exception:
                start_cst = ""

        p_id = proj.get("relationships", {}).get("new_player", {}).get("data", {}).get("id")
        p_info = included.get(p_id, {}).get("attributes", {})
        p_name = str(p_info.get("display_name") or p_info.get("name") or "").strip()
        ln_val = float(attrs["line_score"])
        valid_range = (21.0 <= ln_val <= 42.0) if sc == "MAPS_1_2_KILLS" else (8.5 <= ln_val <= 24.0)
        if p_name and "+" not in p_name and valid_range:
            rows.append({
                "PLAYER_NAME": p_name,
                "TEAM": str(p_info.get("team", "")).strip(),
                "STAT": sc,
                "LINE": ln_val,
                "MATCHUP": str(attrs.get("description", "")).strip(),
                "START_TIME": start_cst
            })

df = pd.DataFrame(rows, columns=["PLAYER_NAME", "TEAM", "STAT", "LINE", "MATCHUP", "START_TIME"]).drop_duplicates(subset=["PLAYER_NAME", "STAT"])
df.to_csv("/Users/rasheedwhiters/nba_project/cs2_odds.csv", index=False)
print(f"✅ Saved {len(df)} verified Maps 1-2 CS2 lines with CST start times!")
