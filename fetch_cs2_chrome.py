import subprocess, json, pandas as pd

s = chr(47)
target_url = "https:" + s + s + ".".join(["api", "prizepicks", "com"]) + s + "projections?per_page=1000&single_stat=true"

applescript = f'''
tell application "Google Chrome"
    if not (exists window 1) then make new window
    set newTab to make new tab at end of tabs of window 1 with properties {{URL:"{target_url}"}}
    delay 4
    set rawText to execute newTab javascript "document.body.innerText"
    close newTab
    return rawText
end tell
'''

res = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, timeout=25)
raw = res.stdout.strip()

rows = []
if raw.startswith("{"):
    payload = json.loads(raw)
    included = {item["id"]: item for item in payload.get("included", [])}
    leagues_seen = set()
    for proj in payload.get("data", []):
        attrs = proj.get("attributes", {})
        if attrs.get("odds_type", "standard") != "standard":
            continue
        l_id = proj.get("relationships", {}).get("league", {}).get("data", {}).get("id")
        l_name = str(included.get(l_id, {}).get("attributes", {}).get("name", "")).strip()
        leagues_seen.add(l_name)
        if not any(tag in l_name.upper() for tag in ["CS2", "CSGO", "CS:GO", "COUNTER"]):
            continue
        st_raw = str(attrs.get("stat_type", ""))
        sc = "MAPS_1_2_HS" if "headshot" in st_raw.lower() else ("MAPS_1_3_KILLS" if "1-3" in st_raw else ("MAPS_1_2_KILLS" if "kill" in st_raw.lower() else ""))
        if not sc:
            continue
        p_id = proj.get("relationships", {}).get("new_player", {}).get("data", {}).get("id")
        p_info = included.get(p_id, {}).get("attributes", {})
        p_name = p_info.get("display_name") or p_info.get("name")
        if p_name:
            rows.append({
                "PLAYER_NAME": p_name,
                "TEAM": p_info.get("team", ""),
                "STAT": sc,
                "LINE": float(attrs["line_score"]),
                "MATCHUP": attrs.get("description", "")
            })
    print("Leagues live on PrizePicks:", sorted(leagues_seen))

df = pd.DataFrame(rows, columns=["PLAYER_NAME", "TEAM", "STAT", "LINE", "MATCHUP"]).drop_duplicates(subset=["PLAYER_NAME", "STAT"])
df.to_csv("/Users/rasheedwhiters/nba_project/cs2_odds.csv", index=False)
print(f"✅ Saved {len(df)} live CS2 lines to cs2_odds.csv!")
if not df.empty:
    print(df.head(15).to_string(index=False))
