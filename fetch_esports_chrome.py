import json, time, subprocess, pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
LEAGUES = {"LOL": 121, "VALORANT": 159}

def fetch_league_via_chrome(league_id):
    url = f"https://prizepicks.com{league_id}&per_page=250&single_stat=true&game_mode=pickem"
    js_code = f"fetch('{url}', {{credentials:'include'}}).then(r=>r.text()).then(t=>document.title='PP_DONE:'+t.length)"
    apple = f'''
    tell application "Google Chrome"
        activate
        set newTab to make new tab at end of windows with properties {{URL:"{url}"}}
        delay 4
        set pageTxt to execute newTab javascript "document.body.innerText"
        close newTab
        return pageTxt
    end tell
    '''
    try:
        res = subprocess.run(["osascript", "-e", apple], capture_output=True, text=True, timeout=25)
        raw = res.stdout.strip()
        if not raw or not raw.startswith("{"):
            return []
        payload = json.loads(raw)
    except Exception:
        return []

    players_map, games_map = {}, {}
    for inc in payload.get("included", []):
        itype, iid, attr = inc.get("type"), inc.get("id"), inc.get("attributes", {})
        if itype == "new_player":
            players_map[iid] = {"name": attr.get("display_name") or attr.get("name", ""), "team": attr.get("team", "")}
        elif itype == "game":
            games_map[iid] = attr.get("start_time", "")

    rows = []
    for item in payload.get("data", []):
        attr = item.get("attributes", {})
        if str(attr.get("odds_type", "standard")).lower() != "standard":
            continue
        stat_raw = str(attr.get("stat_type", "")).strip()
        if "+" in stat_raw or "map 1" in stat_raw.lower() and "maps 1-2" not in stat_raw.lower():
            continue
        if "maps 1-2" not in stat_raw.lower():
            continue

        line_val = float(attr.get("line_score", 0) or 0)
        rel = item.get("relationships", {})
        pid = rel.get("new_player", {}).get("data", {}).get("id")
        gid = rel.get("game", {}).get("data", {}).get("id")
        pinfo = players_map.get(pid, {})
        pname, tm = pinfo.get("name", ""), pinfo.get("team", "")
        desc = str(attr.get("description", ""))
        st_raw = games_map.get(gid) or attr.get("start_time", "")
        st_cst = ""
        if st_raw:
            try:
                st_cst = datetime.fromisoformat(str(st_raw).replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d %H:%M")
            except Exception:
                st_cst = str(st_raw)[:16]

        rows.append({
            "Player": pname, "Team": tm, "Opponent": desc, "StatRaw": stat_raw,
            "Line": line_val, "Start Time": st_cst
        })
    return rows

if __name__ == "__main__":
    for code, lid in LEAGUES.items():
        data = fetch_league_via_chrome(lid)
        df = pd.DataFrame(data, columns=["Player", "Team", "Opponent", "StatRaw", "Line", "Start Time"])
        out_fn = f"/Users/rasheedwhiters/nba_project/{code.lower()}_odds.csv"
        df.to_csv(out_fn, index=False)
        print(f"✅ Synced {len(df)} standard Maps 1-2 {code} props -> {code.lower()}_odds.csv")
