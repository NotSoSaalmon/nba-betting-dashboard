import subprocess, time, json, pandas as pd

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

print("Opening background Chrome tab to read live PrizePicks CS2 board ($0/month)...")
res = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, timeout=25)
raw = res.stdout.strip()

stat_map = {
    "MAPS 1-2 Kills": "MAPS_1_2_KILLS",
    "Maps 1-2 Kills": "MAPS_1_2_KILLS",
    "MAPS 1-2 Headshots": "MAPS_1_2_HS",
    "Maps 1-2 Headshots": "MAPS_1_2_HS",
    "MAPS 1-3 Kills": "MAPS_1_3_KILLS",
    "Maps 1-3 Kills": "MAPS_1_3_KILLS"
}

rows = []
if raw.startswith("{"):
    payload = json.loads(raw)
    included = {item["id"]: item for item in payload.get("included", [])}
    for proj in payload.get("data", []):
        attrs = proj.get("attributes", {})
        if attrs.get("odds_type", "standard") != "standard":
            continue
        l_id = proj.get("relationships", {}).get("league", {}).get("data", {}).get("id")
        l_name = str(included.get(l_id, {}).get("attributes", {}).get("name", "")).upper()
        if l_name not in ["CS2", "CSGO", "CS:GO"]:
            continue
        sc = stat_map.get(attrs.get("stat_type", ""))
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

df = pd.DataFrame(rows, columns=["PLAYER_NAME", "TEAM", "STAT", "LINE", "MATCHUP"]).drop_duplicates(subset=["PLAYER_NAME", "STAT"])
df.to_csv("/Users/rasheedwhiters/nba_project/cs2_odds.csv", index=False)
print(f"✅ Pulled {len(df)} live standard PrizePicks CS2 lines automatically via Chrome!")
if not df.empty:
    print(df.head(15).to_string(index=False))
