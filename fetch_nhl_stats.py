import os, requests, pandas as pd

s = chr(47)
NHL_API = "https:" + s + s + ".".join(["api-web", "nhle", "com"]) + s + "v1"
NHL_STATS_REST = "https:" + s + s + ".".join(["api", "nhle", "com"]) + s + "stats" + s + "rest" + s + "en"
NHL_SEARCH = "https:" + s + s + ".".join(["search", "d3", "nhle", "com"]) + s + "api" + s + "v1" + s + "search" + s + "player"

def fetch_nhl_team_pace():
    try:
        r = requests.get(f"{NHL_STATS_REST}/team/summary", params={"cayenneExp": "seasonId=20262027 and gameTypeId=2"}, timeout=15)
        data = r.json().get("data", []) if r.status_code == 200 else []
        if not data:
            r = requests.get(f"{NHL_STATS_REST}/team/summary", params={"cayenneExp": "seasonId=20252026 and gameTypeId=2"}, timeout=15)
            data = r.json().get("data", []) if r.status_code == 200 else []
        rows = []
        for t in data:
            rows.append({
                "TEAM_NAME": str(t.get("teamFullName", "")).strip(),
                "SF_GP": round(float(t.get("shotsForPerGame", 30.0) or 30.0), 2),
                "SA_GP": round(float(t.get("shotsAgainstPerGame", 30.0) or 30.0), 2),
                "GF_GP": round(float(t.get("goalsForPerGame", 3.0) or 3.0), 2),
                "GA_GP": round(float(t.get("goalsAgainstPerGame", 3.0) or 3.0), 2),
            })
        tdf = pd.DataFrame(rows)
        if not tdf.empty:
            tdf.to_csv("nhl_team_stats.csv", index=False)
            print(f"✅ Synced {len(tdf)} NHL teams -> nhl_team_stats.csv")
    except Exception as e:
        print("⚠️ NHL team pace sync warning:", e)

def fetch_nhl_player_logs_for_slate():
    if not os.path.exists("nhl_live_odds.csv") or os.path.getsize("nhl_live_odds.csv") <= 5:
        print("⚠️ nhl_live_odds.csv empty")
        return
    odds = pd.read_csv("nhl_live_odds.csv")
    players = sorted(odds["PLAYER_NAME"].dropna().unique())
    print(f"Pulling official NHL game logs for {len(players)} slate players...")

    def parse_toi(t_str):
        parts = str(t_str or "0:00").split(":")
        return float(parts[0]) + (float(parts[1]) / 60.0) if len(parts) == 2 else 0.0

    p_rows = []
    for pname in players:
        try:
            sr = requests.get(NHL_SEARCH, params={"culture": "en-us", "limit": 3, "q": pname}, timeout=8)
            hits = sr.json() if sr.status_code == 200 else []
            if not hits:
                continue
            pid = hits[0].get("playerId")
            pos = str(hits[0].get("positionCode", "F"))
            if not pid:
                continue

            gl = requests.get(f"{NHL_API}/player/{pid}/game-log/now", timeout=8)
            glist = gl.json().get("gameLog", []) if gl.status_code == 200 else []
            if not glist:
                continue

            l10 = glist[:10]
            sea = glist[:30]
            if pos == "G":
                s10 = [float(g.get("shotsAgainst", 0) or 0) - float(g.get("goalsAgainst", 0) or 0) for g in l10 if parse_toi(g.get("toi")) >= 30.0]
                s_sea = [float(g.get("shotsAgainst", 0) or 0) - float(g.get("goalsAgainst", 0) or 0) for g in sea if parse_toi(g.get("toi")) >= 30.0]
                if s10:
                    p_rows.append({
                        "PLAYER_NAME": pname, "POS": "G", "L10_TOI": 60.0,
                        "L10_SOG": 0.0, "SEA_SOG": 0.0, "L10_PTS": 0.0, "L10_GOALS": 0.0, "L10_AST": 0.0, "L10_PPP": 0.0,
                        "L10_SAVES": round(sum(s10) / len(s10), 2),
                        "SEA_SAVES": round(sum(s_sea) / max(1, len(s_sea)), 2),
                        "L10_SOG_LIST": "", "L10_PTS_LIST": "", "L10_AST_LIST": ""
                    })
            else:
                toi10 = [parse_toi(g.get("toi")) for g in l10]
                sog10 = [float(g.get("shots", 0) or 0) for g in l10]
                sog_sea = [float(g.get("shots", 0) or 0) for g in sea]
                pts10 = [float(g.get("points", 0) or 0) for g in l10]
                gls10 = [float(g.get("goals", 0) or 0) for g in l10]
                ast10 = [float(g.get("assists", 0) or 0) for g in l10]
                ppp10 = [float(g.get("powerPlayPoints", 0) or 0) for g in l10]
                p_rows.append({
                    "PLAYER_NAME": pname, "POS": pos,
                    "L10_TOI": round(sum(toi10) / max(1, len(toi10)), 1),
                    "L10_SOG": round(sum(sog10) / max(1, len(sog10)), 2),
                    "SEA_SOG": round(sum(sog_sea) / max(1, len(sog_sea)), 2),
                    "L10_PTS": round(sum(pts10) / max(1, len(pts10)), 2),
                    "L10_GOALS": round(sum(gls10) / max(1, len(gls10)), 2),
                    "L10_AST": round(sum(ast10) / max(1, len(ast10)), 2),
                    "L10_PPP": round(sum(ppp10) / max(1, len(ppp10)), 2),
                    "L10_SAVES": 0.0, "SEA_SAVES": 0.0,
                    "L10_SOG_LIST": ",".join(str(int(x)) for x in sog10),
                    "L10_PTS_LIST": ",".join(str(int(x)) for x in pts10),
                    "L10_AST_LIST": ",".join(str(int(x)) for x in ast10)
                })
        except Exception:
            continue

    if p_rows:
        pdf = pd.DataFrame(p_rows)
        pdf.to_csv("nhl_player_logs.csv", index=False)
        print(f"✅ Saved official NHL L10/Season TOI & stat logs for {len(pdf)} players -> nhl_player_logs.csv")

if __name__ == "__main__":
    fetch_nhl_team_pace()
    fetch_nhl_player_logs_for_slate()
