import requests, pandas as pd, tomllib

with open("/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml", "rb") as f:
    PANDA_KEY = tomllib.load(f).get("PANDASCORE_KEY", "").strip()

s = chr(47)
BASE = "https:" + s + s + ".".join(["api", "pandascore", "co"]) + s + "csgo"
HDR = {"Authorization": f"Bearer {PANDA_KEY}", "Accept": "application/json"}
MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

mdf = pd.read_csv("/Users/rasheedwhiters/nba_project/cs2_matches.csv")
tids = sorted(set(list(mdf["TEAM_1_ID"]) + list(mdf["TEAM_2_ID"])))

# 1. Get active rosters for all teams
roster = {}
for i in range(0, len(tids), 20):
    batch = ",".join(str(x) for x in tids[i:i+20])
    r = requests.get(f"{BASE}/teams", headers=HDR, params={"filter[id]": batch, "per_page": 50}, timeout=15)
    if r.status_code == 200:
        for tm in r.json():
            tid = tm.get("id")
            for pl in tm.get("players", []):
                if pl.get("id") and pl.get("name"):
                    roster[pl["id"]] = {"name": pl["name"], "tid": tid, "role": str(pl.get("role") or "").lower()}

# 2. Pull recent finished matches across all teams for map veto & player map stats
p_map_logs = {}
veto_rows = []
for tid in tids:
    r_m = requests.get(f"{BASE}/matches/past", headers=HDR, params={"filter[opponent_id]": tid, "per_page": 15}, timeout=15)
    if r_m.status_code != 200:
        continue
    m_list = r_m.json()
    map_counts = {mp: {"played": 0, "wins": 0} for mp in MAPS}
    s_cnt = len(m_list)
    for m in m_list:
        for g in m.get("games", []):
            mp_raw = (g.get("map") or {}).get("name", "")
            canon_mp = next((c for c in MAPS if c.lower() in mp_raw.lower()), "")
            if not canon_mp:
                continue
            map_counts[canon_mp]["played"] += 1
            if (g.get("winner") or {}).get("id") == tid:
                map_counts[canon_mp]["wins"] += 1
            rounds = sum(res.get("score", 0) for res in g.get("results", [])) or 21
            for pst in g.get("players", []):
                pid = (pst.get("player") or {}).get("id") or pst.get("player_id")
                if pid in roster:
                    rec = p_map_logs.setdefault((pid, canon_mp), {"kills": 0, "hs": 0, "rounds": 0, "maps": 0})
                    rec["kills"] += int(pst.get("kills") or 0)
                    rec["hs"] += int(pst.get("headshots") or 0)
                    rec["rounds"] += rounds
                    rec["maps"] += 1
    for mp, st in map_counts.items():
        veto_rows.append({
            "TEAM_ID": tid, "MAP": mp, "SERIES_SAMPLE": s_cnt,
            "MAPS_PLAYED": st["played"],
            "PLAY_RATE_PCT": round((st["played"] / max(1, s_cnt)) * 100.0, 1),
            "MAP_WIN_PCT": round((st["wins"] / max(1, st["played"])) * 100.0, 1) if st["played"] > 0 else 50.0
        })

pd.DataFrame(veto_rows).to_csv("/Users/rasheedwhiters/nba_project/cs2_team_maps.csv", index=False)

rows = []
for pid, info in roster.items():
    role = info["role"]
    def_hs = 34.5 if "awp" in role else 51.5
    def_kpr = 0.72 if "awp" in role else 0.67

    tot_k = sum(v["kills"] for (p, _), v in p_map_logs.items() if p == pid)
    tot_hs = sum(v["hs"] for (p, _), v in p_map_logs.items() if p == pid)
    tot_r = sum(v["rounds"] for (p, _), v in p_map_logs.items() if p == pid)

    ov_kpr = round(tot_k / tot_r, 3) if tot_r >= 20 else def_kpr
    ov_hs = round((tot_hs / max(1, tot_k)) * 100.0, 1) if tot_k >= 10 else def_hs

    for mp in MAPS:
        rec = p_map_logs.get((pid, mp))
        if rec and rec["rounds"] >= 15:
            m_kpr = round(rec["kills"] / rec["rounds"], 3)
            m_hs = round((rec["hs"] / max(1, rec["kills"])) * 100.0, 1)
            m_cnt = rec["maps"]
        else:
            m_kpr, m_hs, m_cnt = ov_kpr, ov_hs, 0
        rows.append({
            "PLAYER_ID": pid, "PLAYER_NAME": info["name"], "TEAM_ID": info["tid"], "MAP": mp,
            "MAPS_PLAYED": m_cnt, "MAP_KPR": m_kpr, "MAP_HS_PCT": m_hs,
            "OVERALL_KPR": ov_kpr, "OVERALL_HS_PCT": ov_hs,
            "MAP_RATING_MULT": round(m_kpr / max(0.35, ov_kpr), 3)
        })

pdf = pd.DataFrame(rows)
pdf.to_csv("/Users/rasheedwhiters/nba_project/cs2_player_maps.csv", index=False)
print(f"✅ Updated {len(tids)} teams & {len(roster)} players with automated map veto & map-specific stats!")
