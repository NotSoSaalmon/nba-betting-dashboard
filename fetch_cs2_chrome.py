import subprocess, json, pandas as pd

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
cs2_ids = []
for item in l_data.get("data", []):
    name = str(item.get("attributes", {}).get("name", "")).upper()
    if any(k in name for k in ["CS2", "CSGO", "CS:GO", "COUNTER"]):
        cs2_ids.append((item["id"], name))

print("Found CS2 League IDs on PrizePicks:", cs2_ids)

rows = []
for lid, lname in cs2_ids:
    p_url = "https:" + s + s + ".".join(["api", "prizepicks", "com"]) + s + f"projections?league_id={lid}&per_page=500&single_stat=true"
    payload = chrome_get_json(p_url)
    included = {item["id"]: item for item in payload.get("included", [])}
    for proj in payload.get("data", []):
        attrs = proj.get("attributes", {})
        if attrs.get("odds_type", "standard") != "standard":
            continue
        st_raw = str(attrs.get("stat_type", ""))
        sc = "MAPS_1_2_HS" if "headshot" in st_raw.lower() else ("MAPS_1_3_KILLS" if "1-3" in st_raw else ("MAPS_1_2_KILLS" if "kill" in st_raw.lower() else ""))
        if not sc:
            continue
        p_id = proj.get("relationships", {}).get("new_player", {}).get("data", {}).get("id")
        p_info = included.get(p_id, {}).get("attributes", {})
        p_name = p_info.get("display_name") or p_info.get("name")
        desc_str = str(attrs.get("description", ""))
        if p_name and "+" not in p_name and "MAPS 1-2" in desc_str.upper():
            rows.append({
                "PLAYER_NAME": p_name,
                "TEAM": p_info.get("team", ""),
                "STAT": sc,
                "LINE": float(attrs["line_score"]),
                "MATCHUP": attrs.get("description", "")
            })

df = pd.DataFrame(rows, columns=["PLAYER_NAME", "TEAM", "STAT", "LINE", "MATCHUP"]).drop_duplicates(subset=["PLAYER_NAME", "STAT"])
df.to_csv("/Users/rasheedwhiters/nba_project/cs2_odds.csv", index=False)
print(f"✅ Saved {len(df)} live CS2 lines to cs2_odds.csv!")
if not df.empty:
    print(df.head(15).to_string(index=False))
