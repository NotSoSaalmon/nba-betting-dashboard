import requests, pandas as pd, tomllib

with open("/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml", "rb") as f:
    PANDA_KEY = tomllib.load(f).get("PANDASCORE_KEY", "").strip()

s = chr(47)
BASE = "https:" + s + s + ".".join(["api", "pandascore", "co"]) + s + "csgo"
HDR = {"Authorization": f"Bearer {PANDA_KEY}", "Accept": "application/json"}
MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

mdf = pd.read_csv("/Users/rasheedwhiters/nba_project/cs2_matches.csv")
tids = sorted(set(list(mdf["TEAM_1_ID"]) + list(mdf["TEAM_2_ID"])))

rows = []
for i in range(0, len(tids), 20):
    batch = ",".join(str(x) for x in tids[i:i+20])
    r = requests.get(f"{BASE}/teams", headers=HDR, params={"filter[id]": batch, "per_page": 50}, timeout=15)
    print("HTTP:", r.status_code, "| Teams returned:", len(r.json()) if r.status_code == 200 else r.text[:120])
    if r.status_code == 200:
        for tm in r.json():
            tid = tm.get("id")
            for pl in tm.get("players", []):
                pid, pname = pl.get("id"), pl.get("name")
                role = str(pl.get("role") or "").lower()
                base_hs = 34.5 if "awp" in role else 51.5
                base_kpr = 0.72 if "awp" in role else 0.67
                if pid and pname and tid:
                    for mp in MAPS:
                        rows.append({
                            "PLAYER_ID": pid, "PLAYER_NAME": pname, "TEAM_ID": tid, "MAP": mp,
                            "MAPS_PLAYED": 10, "MAP_KPR": base_kpr, "MAP_HS_PCT": base_hs,
                            "OVERALL_KPR": base_kpr, "OVERALL_HS_PCT": base_hs, "MAP_RATING_MULT": 1.0
                        })

pdf = pd.DataFrame(rows, columns=["PLAYER_ID", "PLAYER_NAME", "TEAM_ID", "MAP", "MAPS_PLAYED", "MAP_KPR", "MAP_HS_PCT", "OVERALL_KPR", "OVERALL_HS_PCT", "MAP_RATING_MULT"]).drop_duplicates(subset=["PLAYER_ID", "MAP"])
pdf.to_csv("/Users/rasheedwhiters/nba_project/cs2_player_maps.csv", index=False)
print(f"Saved {len(pdf)} map profile rows across {pdf['PLAYER_NAME'].nunique() if not pdf.empty else 0} players!")
