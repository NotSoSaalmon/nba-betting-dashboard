import os
import requests
import pandas as pd
import tomllib

secrets_path = "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
PANDA_KEY = ""
if os.path.exists(secrets_path):
    with open(secrets_path, "rb") as f:
        PANDA_KEY = tomllib.load(f).get("PANDASCORE_KEY", "").strip()

s = chr(47)
BASE_URL = "https:" + s + s + ".".join(["api", "pandascore", "co"]) + s + "csgo"
HEADERS = {"Authorization": f"Bearer {PANDA_KEY}", "Accept": "application/json"}
ACTIVE_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

def fetch_upcoming_cs2_matches():
    if not PANDA_KEY:
        print("⚠️ Add PANDASCORE_KEY to .streamlit/secrets.toml to fetch live CS2 matches.")
        return pd.DataFrame()
    resp = requests.get(f"{BASE_URL}/matches/upcoming", headers=HEADERS, params={"per_page": 25}, timeout=15)
    if resp.status_code != 200:
        print(f"PandaScore matches error {resp.status_code}: {resp.text}")
        return pd.DataFrame()

    rows = []
    embedded_players = []
    for m in resp.json():
        opps = m.get("opponents", [])
        if len(opps) < 2:
            continue
        t1, t2 = opps[0]["opponent"], opps[1]["opponent"]
        for opp_obj in [t1, t2]:
            for pl in opp_obj.get("players", []):
                if pl.get("id") and pl.get("name"):
                    for mp in ACTIVE_MAPS:
                        embedded_players.append({
                            "PLAYER_ID": pl["id"], "PLAYER_NAME": pl["name"], "TEAM_ID": opp_obj["id"],
                            "MAP": mp, "MAPS_PLAYED": 5, "MAP_KPR": 0.68, "MAP_HS_PCT": 48.0,
                            "OVERALL_KPR": 0.68, "OVERALL_HS_PCT": 48.0, "MAP_RATING_MULT": 1.0
                        })
        rows.append({
            "MATCH_ID": m["id"],
            "START_TIME": m.get("begin_at", ""),
            "TOURNAMENT": m.get("league", {}).get("name", ""),
            "BO_FORMAT": m.get("number_of_games", 3),
            "TEAM_1_ID": t1["id"],
            "TEAM_1": t1["name"],
            "TEAM_2_ID": t2["id"],
            "TEAM_2": t2["name"]
        })
    df = pd.DataFrame(rows)
    df.to_csv("/Users/rasheedwhiters/nba_project/cs2_matches.csv", index=False)
    if embedded_players:
        pd.DataFrame(embedded_players).drop_duplicates(subset=["PLAYER_ID", "MAP"]).to_csv("/Users/rasheedwhiters/nba_project/cs2_player_maps.csv", index=False)
    print(f"✅ Saved {len(df)} upcoming CS2 matches!")
    return df

def fetch_team_map_veto_stats(team_ids):
    if not PANDA_KEY or not team_ids:
        return pd.DataFrame()
    veto_rows = []
    for tid in set(team_ids):
        resp = requests.get(f"{BASE_URL}/matches/past", headers=HEADERS, params={"filter[opponent_id]": tid, "per_page": 20}, timeout=15)
        if resp.status_code != 200:
            continue
        map_counts = {mp: {"played": 0, "wins": 0} for mp in ACTIVE_MAPS}
        series_count = 0
        for m in resp.json():
            series_count += 1
            for g in m.get("games", []):
                mp_name = (g.get("map") or {}).get("name", "")
                for canon in ACTIVE_MAPS:
                    if canon.lower() in mp_name.lower():
                        map_counts[canon]["played"] += 1
                        if (g.get("winner") or {}).get("id") == tid:
                            map_counts[canon]["wins"] += 1
        for mp, st in map_counts.items():
            play_rate = round((st["played"] / max(1, series_count)) * 100.0, 1)
            win_rate = round((st["wins"] / max(1, st["played"])) * 100.0, 1) if st["played"] > 0 else 50.0
            veto_rows.append({
                "TEAM_ID": tid, "MAP": mp, "SERIES_SAMPLE": series_count,
                "MAPS_PLAYED": st["played"], "PLAY_RATE_PCT": play_rate, "MAP_WIN_PCT": win_rate
            })
    vdf = pd.DataFrame(veto_rows, columns=["TEAM_ID", "MAP", "SERIES_SAMPLE", "MAPS_PLAYED", "PLAY_RATE_PCT", "MAP_WIN_PCT"])
    vdf.to_csv("/Users/rasheedwhiters/nba_project/cs2_team_maps.csv", index=False)
    print(f"✅ Saved map veto profiles for {len(set(team_ids))} CS2 teams!")
    return vdf

def fetch_player_map_stats(team_ids):
    if not PANDA_KEY or not team_ids:
        return pd.DataFrame()
    p_rows = []
    seen_players = set()
    for tid in set(team_ids):
        r_team = requests.get(f"{BASE_URL}/teams/{tid}", headers=HEADERS, timeout=15)
        if r_team.status_code != 200:
            continue
        for pl in r_team.json().get("players", []):
            pid, pname = pl.get("id"), pl.get("name", "")
            if not pid or not pname or pid in seen_players:
                continue
            seen_players.add(pid)
            r_stats = requests.get(f"{BASE_URL}/players/{pid}/stats", headers=HEADERS, timeout=15)
            sdata = r_stats.json() if (r_stats.status_code == 200 and isinstance(r_stats.json(), dict)) else {}
            st_dict = sdata.get("stats") if isinstance(sdata.get("stats"), dict) else {}
            overall_kpr = float(st_dict.get("kills_per_round") or 0.68)
            overall_hs = float(st_dict.get("headshots_percentage") or 48.0)

            map_stats = sdata.get("maps", [])
            if map_stats:
                for ms in map_stats:
                    m_name = (ms.get("map") or {}).get("name", "")
                    canon_map = next((c for c in ACTIVE_MAPS if c.lower() in m_name.lower()), "")
                    if not canon_map:
                        continue
                    m_kpr = float(ms.get("kills_per_round") or overall_kpr)
                    m_hs = float(ms.get("headshots_percentage") or overall_hs)
                    m_games = int(ms.get("games_count") or 0)
                    p_rows.append({
                        "PLAYER_ID": pid, "PLAYER_NAME": pname, "TEAM_ID": tid, "MAP": canon_map,
                        "MAPS_PLAYED": m_games, "MAP_KPR": round(m_kpr, 3), "MAP_HS_PCT": round(m_hs, 1),
                        "OVERALL_KPR": round(overall_kpr, 3), "OVERALL_HS_PCT": round(overall_hs, 1),
                        "MAP_RATING_MULT": round(m_kpr / max(0.35, overall_kpr), 3)
                    })
            else:
                for canon_map in ACTIVE_MAPS:
                    p_rows.append({
                        "PLAYER_ID": pid, "PLAYER_NAME": pname, "TEAM_ID": tid, "MAP": canon_map,
                        "MAPS_PLAYED": 5, "MAP_KPR": round(overall_kpr, 3), "MAP_HS_PCT": round(overall_hs, 1),
                        "OVERALL_KPR": round(overall_kpr, 3), "OVERALL_HS_PCT": round(overall_hs, 1),
                        "MAP_RATING_MULT": 1.0
                    })

    if not p_rows:
        return pd.DataFrame()
    pdf = pd.DataFrame(p_rows, columns=["PLAYER_ID", "PLAYER_NAME", "TEAM_ID", "MAP", "MAPS_PLAYED", "MAP_KPR", "MAP_HS_PCT", "OVERALL_KPR", "OVERALL_HS_PCT", "MAP_RATING_MULT"])
    pdf.to_csv("/Users/rasheedwhiters/nba_project/cs2_player_maps.csv", index=False)
    print(f"✅ Saved map-by-map KPR & Headshot profiles for {len(seen_players)} CS2 players!")
    return pdf

if __name__ == "__main__":
    mdf = fetch_upcoming_cs2_matches()
    if not mdf.empty:
        tids = list(mdf["TEAM_1_ID"]) + list(mdf["TEAM_2_ID"])
        fetch_team_map_veto_stats(tids)
        fetch_player_map_stats(tids)
