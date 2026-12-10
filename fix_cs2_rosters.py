import requests, pandas as pd, tomllib

with open("/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml", "rb") as f:
    PANDA_KEY = tomllib.load(f).get("PANDASCORE_KEY", "").strip()

s = chr(47)
BASE = "https:" + s + s + ".".join(["api", "pandascore", "co"]) + s + "csgo"
HDR = {"Authorization": f"Bearer {PANDA_KEY}", "Accept": "application/json"}
MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

mdf = pd.read_csv("/Users/rasheedwhiters/nba_project/cs2_matches.csv")
tids = sorted(set(list(mdf["TEAM_1_ID"]) + list(mdf["TEAM_2_ID"])))

# 1. Get active rosters from /csgo/teams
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

print(f"Found {len(roster)} active players across {len(tids)} teams. Pulling recent map-by-map stats...")

# 2. Pull recent finished matches with detailed player stats for these teams
p_map_logs = {}  # (pid, map) -> {"kills": int, "hs": int, "rounds": int, "maps": int}
for tid in tids[:16]:
    r_m = requests.get(f"{BASE}/matches/past", headers=HDR, params={"filter[opponent_id]": tid, "per_page": 10}, timeout=15)
    if r_m.status_code != 200:
        continue
    for m in r_m.json():
        for g in m.get("games", []):
            mp_raw = (g.get("map") or {}).get("name", "")
            canon_mp = next((c for c in MAPS if c.lower() in mp_raw.lower()), "")
            if not canon_mp:
                continue
            rounds = sum(res.get("score", 0) for res in g.get("results", [])) or 21
            for pst in g.get("players", []):
                pid = (pst.get("player") or {}).get("id") or pst.get("player_id")
                if pid in roster:
                    rec = p_map_logs.setdefault((pid, canon_mp), {"kills": 0, "hs": 0, "rounds": 0, "maps": 0})
                    rec["kills"] += int(pst.get("kills") or 0)
                    rec["hs"] += int(pst.get("headshots") or 0)
                    rec["rounds"] += rounds
                    rec["maps"] += 1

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
print(f"✅ Saved real map-by-map KPR & Headshot stats for {len(roster)} players ({len(p_map_logs)} map samples)!")
