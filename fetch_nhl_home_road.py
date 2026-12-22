import requests, pandas as pd

def run():
    s = chr(47)
    url = "https:" + s + s + ".".join(["api-web", "nhle", "com"]) + s + "v1" + s + "standings" + s + "now"
    r = requests.get(url, timeout=15)
    if r.status_code != 200:
        print(f"NHL standings status {r.status_code}")
        return
    rows = []
    for t in r.json().get("standings", []):
        name = str((t.get("teamName") or {}).get("default", "")).strip()
        if not name:
            continue
        h_gp = max(1, int(t.get("homeGamesPlayed", 1) or 1))
        r_gp = max(1, int(t.get("roadGamesPlayed", 1) or 1))
        h_w, h_l, h_ot = int(t.get("homeWins", 0) or 0), int(t.get("homeLosses", 0) or 0), int(t.get("homeOtLosses", 0) or 0)
        r_w, r_l, r_ot = int(t.get("roadWins", 0) or 0), int(t.get("roadLosses", 0) or 0), int(t.get("roadOtLosses", 0) or 0)
        rows.append({
            "TEAM_NAME": name,
            "HOME_REC": f"{h_w}-{h_l}-{h_ot}",
            "ROAD_REC": f"{r_w}-{r_l}-{r_ot}",
            "HOME_PTS_PCT": round(((h_w * 2) + h_ot) / (h_gp * 2), 3),
            "ROAD_PTS_PCT": round(((r_w * 2) + r_ot) / (r_gp * 2), 3),
            "HOME_GF_GP": round(float(t.get("homeGoalsFor", 0) or 0) / h_gp, 2),
            "HOME_GA_GP": round(float(t.get("homeGoalsAgainst", 0) or 0) / h_gp, 2),
            "ROAD_GF_GP": round(float(t.get("roadGoalsFor", 0) or 0) / r_gp, 2),
            "ROAD_GA_GP": round(float(t.get("roadGoalsAgainst", 0) or 0) / r_gp, 2),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df.to_csv("nhl_home_road_splits.csv", index=False)
    print(f"Saved Home/Road records & scoring splits for {len(df)} NHL teams -> nhl_home_road_splits.csv")

if __name__ == "__main__":
    run()
