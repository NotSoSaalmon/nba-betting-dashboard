import os, requests, pandas as pd
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

s = chr(47)
NHL_API = "https:" + s + s + ".".join(["api-web", "nhle", "com"]) + s + "v1"
NHL_STATS_REST = "https:" + s + s + ".".join(["api", "nhle", "com"]) + s + "stats" + s + "rest" + s + "en"
NHL_SEARCH = "https:" + s + s + ".".join(["search", "d3", "nhle", "com"]) + s + "api" + s + "v1" + s + "search" + s + "player"

def get_yesterday_b2b_teams():
    """Finds all NHL teams that played yesterday (B2B fatigue + likely backup goalie tonight)."""
    tz = ZoneInfo("America/Chicago")
    yest_str = (datetime.now(tz) - timedelta(days=1)).strftime("%Y-%m-%d")
    b2b = set()
    try:
        r = requests.get(f"{NHL_API}/schedule/{yest_str}", timeout=12)
        if r.status_code == 200:
            for day in r.json().get("gameWeek", []):
                if day.get("date") == yest_str:
                    for g in day.get("games", []):
                        for side in ["homeTeam", "awayTeam"]:
                            tm = g.get(side, {})
                            full = f"{tm.get('placeName', {}).get('default', '')} {tm.get('commonName', {}).get('default', '')}".strip().lower()
                            abbr = str(tm.get("abbrev", "")).strip().lower()
                            if full: b2b.add(full)
                            if abbr: b2b.add(abbr)
    except Exception:
        pass
    return b2b

def fetch_nhl_team_pace():
    """Pulls live NHL team Shots For/Against, Penalty Kill %, and B2B fatigue status ($0)."""
    b2b_teams = get_yesterday_b2b_teams()
    try:
        r = requests.get(f"{NHL_STATS_REST}/team/summary", params={"cayenneExp": "seasonId=20262027 and gameTypeId=2"}, timeout=15)
        data = r.json().get("data", []) if r.status_code == 200 else []
        if not data:
            r = requests.get(f"{NHL_STATS_REST}/team/summary", params={"cayenneExp": "seasonId=20252026 and gameTypeId=2"}, timeout=15)
            data = r.json().get("data", []) if r.status_code == 200 else []
        rows = []
        for t in data:
            tname = str(t.get("teamFullName", "")).strip()
            pk_pct = round(float(t.get("penaltyKillPct", 0.80) or 0.80) * 100.0, 1)
            is_b2b = 1 if tname.lower() in b2b_teams else 0
            rows.append({
                "TEAM_NAME": tname,
                "SF_GP": round(float(t.get("shotsForPerGame", 30.0) or 30.0), 2),
                "SA_GP": round(float(t.get("shotsAgainstPerGame", 30.0) or 30.0), 2),
                "GF_GP": round(float(t.get("goalsForPerGame", 3.0) or 3.0), 2),
                "GA_GP": round(float(t.get("goalsAgainstPerGame", 3.0) or 3.0), 2),
                "PK_PCT": pk_pct,
                "IS_B2B": is_b2b
            })
        tdf = pd.DataFrame(rows)
        if not tdf.empty:
            tdf.to_csv("nhl_team_stats.csv", index=False)
            print(f"✅ Synced {len(tdf)} NHL teams (Shots Pace, PK%, B2B Fatigue) -> nhl_team_stats.csv")
    except Exception as e:
        print("⚠️ NHL team pace sync warning:", e)


_BOX_CACHE = {}

def fetch_hits_fow_l10(pid, l10_games):
    hits_vals, fow_vals = [], []
    for g in l10_games:
        if g.get("hits") is not None:
            hits_vals.append(float(g.get("hits") or 0))
        if g.get("faceoffsWon") is not None:
            fow_vals.append(float(g.get("faceoffsWon") or 0))
        if len(hits_vals) == len(l10_games) and len(fow_vals) == len(l10_games):
            continue
        gid = g.get("gameId")
        if not gid:
            continue
        if gid not in _BOX_CACHE:
            try:
                br = requests.get(f"{NHL_API}/gamecenter/{gid}/boxscore", timeout=8)
                _BOX_CACHE[gid] = br.json().get("playerByGameStats", {}) if br.status_code == 200 else {}
            except Exception:
                _BOX_CACHE[gid] = {}
        pbgs = _BOX_CACHE[gid]
        found = None
        for side in ("homeTeam", "awayTeam"):
            for grp in ("forwards", "defense"):
                for pl in (pbgs.get(side) or {}).get(grp, []):
                    if int(pl.get("playerId", -1)) == int(pid):
                        found = pl
                        break
                if found:
                    break
            if found:
                break
        if found:
            if g.get("hits") is None:
                hits_vals.append(float(found.get("hits", 0) or 0))
            if g.get("faceoffsWon") is None:
                fo_w = found.get("faceoffsWon")
                if fo_w is None and "/" in str(found.get("faceoffs", "")):
                    fo_w = str(found.get("faceoffs")).split("/")[0]
                fow_vals.append(float(fo_w or 0))
    return hits_vals, fow_vals

def fetch_nhl_player_logs_for_slate():
    """Pulls L10/Season TOI, SOG, PTS, GOALS, AST, PP1 PPP, Home/Road splits, and Goalie SV% ($0)."""
    if not os.path.exists("nhl_live_odds.csv") or os.path.getsize("nhl_live_odds.csv") <= 5:
        print("⚠️ nhl_live_odds.csv empty")
        return
    odds = pd.read_csv("nhl_live_odds.csv")
    players = sorted(odds["PLAYER_NAME"].dropna().unique())
    print(f"Pulling official NHL game logs (TOI, PP1, Home/Road, Goalie SV%) for {len(players)} players...")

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
            tm_full = str(hits[0].get("lastTeamAbbrev") or hits[0].get("teamAbbrev") or "").strip()
            if not pid:
                continue

            gl = requests.get(f"{NHL_API}/player/{pid}/game-log/now", timeout=8)
            glist = gl.json().get("gameLog", []) if gl.status_code == 200 else []
            if not glist:
                continue

            l10 = glist[:10]
            sea = glist[:30]
            if pos == "G":
                starts = [g for g in l10 if parse_toi(g.get("toi")) >= 30.0]
                s10 = [float(g.get("shotsAgainst", 0) or 0) - float(g.get("goalsAgainst", 0) or 0) for g in starts]
                sa10 = sum(float(g.get("shotsAgainst", 0) or 0) for g in starts)
                sv_pct = round((sum(s10) / max(1.0, sa10)), 3) if sa10 > 0 else 0.905
                if s10:
                    p_rows.append({
                        "PLAYER_NAME": pname, "TEAM": tm_full, "POS": "G", "L10_TOI": 60.0,
                        "L10_SOG": 0.0, "SEA_SOG": 0.0, "L10_PTS": 0.0, "L10_GOALS": 0.0, "L10_AST": 0.0, "L10_PPP": 0.0,
                        "L10_SAVES": round(sum(s10) / len(s10), 2), "SV_PCT": sv_pct,
                        "HOME_SOG": 0.0, "ROAD_SOG": 0.0,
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
                hits10, fow10 = fetch_hits_fow_l10(pid, l10)
                h_sog = [float(g.get("shots", 0) or 0) for g in sea if str(g.get("homeRoadFlag", "")).upper() == "H"]
                r_sog = [float(g.get("shots", 0) or 0) for g in sea if str(g.get("homeRoadFlag", "")).upper() == "R"]
                p_rows.append({
                    "PLAYER_NAME": pname, "TEAM": tm_full, "POS": pos,
                    "L10_TOI": round(sum(toi10) / max(1, len(toi10)), 1),
                    "L10_SOG": round(sum(sog10) / max(1, len(sog10)), 2),
                    "SEA_SOG": round(sum(sog_sea) / max(1, len(sog_sea)), 2),
                    "L10_PTS": round(sum(pts10) / max(1, len(pts10)), 2),
                    "L10_GOALS": round(sum(gls10) / max(1, len(gls10)), 2),
                    "L10_AST": round(sum(ast10) / max(1, len(ast10)), 2),
                    "L10_PPP": round(sum(ppp10) / max(1, len(ppp10)), 2),
                    "L10_HITS": round(sum(hits10) / max(1, len(hits10)), 2),
                    "L10_FOW": round(sum(fow10) / max(1, len(fow10)), 2),
                    "L10_SAVES": 0.0, "SV_PCT": 0.0,
                    "HOME_SOG": round(sum(h_sog) / max(1, len(h_sog)), 2) if h_sog else round(sum(sog_sea) / max(1, len(sog_sea)), 2),
                    "ROAD_SOG": round(sum(r_sog) / max(1, len(r_sog)), 2) if r_sog else round(sum(sog_sea) / max(1, len(sog_sea)), 2),
                    "L10_SOG_LIST": ",".join(str(int(x)) for x in sog10),
                    "L10_PTS_LIST": ",".join(str(int(x)) for x in pts10),
                    "L10_AST_LIST": ",".join(str(int(x)) for x in ast10)
                })
        except Exception:
            continue

    if p_rows:
        pdf = pd.DataFrame(p_rows)
        pdf.to_csv("nhl_player_logs.csv", index=False)
        print(f"✅ Saved official NHL TOI, PP1, Home/Road & Goalie SV% logs for {len(pdf)} players -> nhl_player_logs.csv")


def build_nhl_positional_dvp():
    """Builds opponent positional DvP multipliers for Forwards (F) vs Defensemen (D) from nhl_team_stats.csv ($0)."""
    if not os.path.exists("nhl_team_stats.csv") or os.path.getsize("nhl_team_stats.csv") <= 5:
        return
    tdf = pd.read_csv("nhl_team_stats.csv")
    lg_sa = max(25.0, float(tdf["SA_GP"].mean()))
    lg_ga = max(2.2, float(tdf["GA_GP"].mean()))
    rows = []
    for _, r in tdf.iterrows():
        sa_ratio = float(r["SA_GP"]) / lg_sa
        ga_ratio = float(r["GA_GP"]) / lg_ga
        pk_factor = 80.0 / max(68.0, float(r.get("PK_PCT", 80.0)))
        # High-GA / weak-PK teams leak disproportionately to top-6 Forwards; high-SA teams leak volume to point Defensemen
        f_mult = round(max(0.92, min(1.10, (ga_ratio * 0.50) + (sa_ratio * 0.30) + (pk_factor * 0.20))), 3)
        d_mult = round(max(0.92, min(1.10, (sa_ratio * 0.65) + (pk_factor * 0.35))), 3)
        rows.append({
            "TEAM_NAME": r["TEAM_NAME"],
            "FWD_DVP_MULT": f_mult,
            "DEF_DVP_MULT": d_mult
        })
    pd.DataFrame(rows).to_csv("nhl_positional_dvp.csv", index=False)
    print(f"✅ Built positional NHL DvP (Forwards vs Defensemen) -> nhl_positional_dvp.csv")

if __name__ == "__main__":
    build_nhl_positional_dvp()
    fetch_nhl_team_pace()
    fetch_nhl_player_logs_for_slate()
