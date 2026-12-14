import os, requests, pandas as pd, tomllib

secrets_path = ".streamlit/secrets.toml" if os.path.exists(".streamlit/secrets.toml") else "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
PS_KEY = ""
if os.path.exists(secrets_path):
    sec = tomllib.load(open(secrets_path, "rb"))
    for k, v in sec.items():
        if "ODDS" not in k.upper() and str(v).strip():
            PS_KEY = str(v).strip()
            break

if not PS_KEY:
    print("⚠️ PandaScore API key not found in .streamlit/secrets.toml")
    exit()

s = chr(47)
BASE = "https:" + s + s + ".".join(["api", "pandascore", "co"]) + s + "csgo"
HEADERS = {"Authorization": f"Bearer {PS_KEY}", "Accept": "application/json"}

print("Pulling recent completed CS2 matches & map picks/bans from PandaScore...")
r = requests.get(f"{BASE}/matches/past", headers=HEADERS, params={"per_page": 100, "sort": "-end_at"}, timeout=20)
if r.status_code != 200:
    print("PandaScore API status:", r.status_code, r.text[:160])
    exit()

matches = r.json()
team_map_records = []
player_map_records = []

for m in matches:
    mid = m.get("id")
    opps = [o.get("opponent", {}).get("name", "") for o in m.get("opponents", []) if o.get("opponent")]
    if len(opps) < 2:
        continue
    t1, t2 = opps[0], opps[1]

    # Record maps played & won in this BO3/BO1 series
    for g in m.get("games", []):
        if g.get("status") != "finished":
            continue
        mname = (g.get("map") or {}).get("name", "")
        if not mname:
            continue
        win_id = (g.get("winner") or {}).get("id")
        for o in m.get("opponents", []):
            opp_obj = o.get("opponent") or {}
            tm_nm = opp_obj.get("name", "")
            if tm_nm:
                won = 100.0 if opp_obj.get("id") == win_id else 0.0
                team_map_records.append({"TEAM_NAME": tm_nm, "MAP_NAME": mname, "PLAY_RATE_PCT": 100.0, "MAP_WIN_PCT": won})

    # Pull detailed game stats for player per-map KPR & headshots on recent matches
    if len(player_map_records) < 1200:
        mr = requests.get(f"{BASE}/matches/{mid}", headers=HEADERS, timeout=12)
        if mr.status_code == 200:
            mdata = mr.json()
            for g in mdata.get("games", []):
                mname = (g.get("map") or {}).get("name", "")
                if not mname:
                    continue
                for pl in g.get("players", []):
                    p_obj = pl.get("player") or {}
                    pname = p_obj.get("name", "")
                    kills = float(pl.get("kills", 0) or 0)
                    hs = float(pl.get("headshots", 0) or 0)
                    rds = max(1.0, float(pl.get("rounds_played", 21) or 21))
                    if pname and kills > 0:
                        player_map_records.append({
                            "PLAYER_NAME": pname,
                            "MAP_NAME": mname,
                            "KPR": round(kills / rds, 3),
                            "HS_PCT": round((hs / kills) * 100.0, 1)
                        })

if team_map_records:
    tdf = pd.DataFrame(team_map_records)
    agg_t = tdf.groupby(["TEAM_NAME", "MAP_NAME"], as_index=False).agg(
        GAMES_PLAYED=("MAP_WIN_PCT", "count"),
        MAP_WIN_PCT=("MAP_WIN_PCT", "mean")
    )
    tot_t = agg_t.groupby("TEAM_NAME")["GAMES_PLAYED"].transform("sum")
    agg_t["PLAY_RATE_PCT"] = ((agg_t["GAMES_PLAYED"] / tot_t) * 100.0).round(1)
    agg_t["MAP_WIN_PCT"] = agg_t["MAP_WIN_PCT"].round(1)
    agg_t.to_csv("/Users/rasheedwhiters/nba_project/cs2_team_maps.csv", index=False)
    print(f"✅ Updated cs2_team_maps.csv with {len(agg_t)} real team-map pick/win rows across {agg_t['TEAM_NAME'].nunique()} teams!")

if player_map_records:
    pdf = pd.DataFrame(player_map_records)
    agg_p = pdf.groupby(["PLAYER_NAME", "MAP_NAME"], as_index=False).agg(
        KPR=("KPR", "mean"),
        HS_PCT=("HS_PCT", "mean"),
        MAPS=("KPR", "count")
    )
    agg_p["KPR"] = agg_p["KPR"].round(3)
    agg_p["HS_PCT"] = agg_p["HS_PCT"].round(1)
    agg_p.to_csv("/Users/rasheedwhiters/nba_project/cs2_player_maps.csv", index=False)
    print(f"✅ Updated cs2_player_maps.csv with {len(agg_p)} real player-map KPR/HS rows across {agg_p['PLAYER_NAME'].nunique()} players!")
