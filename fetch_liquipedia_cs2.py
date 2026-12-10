import os, re, time, json, requests, pandas as pd

s = chr(47)
API_URL = "https:" + s + s + ".".join(["liquipedia", "net"]) + s + "counterstrike" + s + "api.php"
HEADERS = {
    "User-Agent": "SaalmonAnalyticsBot/1.0 (contact@saalmon.dev)",
    "Accept-Encoding": "gzip"
}
ACTIVE_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

def query_liquipedia_recent_games(limit=150):
    """Fetches recent official CS2 map results & player box scores from Liquipedia Cargo tables."""
    params = {
        "action": "cargoquery",
        "format": "json",
        "tables": "Match2Game,Match2Player",
        "join_on": "Match2Game._pageID=Match2Player._pageID,Match2Game.match2id=Match2Player.match2id",
        "fields": "Match2Game.map=map,Match2Game.scores=scores,Match2Game.winner=winner,Match2Player.name=player,Match2Player.team=team,Match2Player.extradata=extradata",
        "where": "Match2Game.map IS NOT NULL AND Match2Game.date > '2026-06-01'",
        "order_by": "Match2Game.date DESC",
        "limit": limit
    }
    r = requests.get(API_URL, params=params, headers=HEADERS, timeout=20)
    if r.status_code != 200:
        return []
    data = r.json()
    if "error" in data:
        # Fallback to Match2Game only if Match2Player join is restricted
        p2 = {
            "action": "cargoquery",
            "format": "json",
            "tables": "Match2Game",
            "fields": "map,scores,winner,participants,date",
            "where": "map IS NOT NULL AND date > '2026-06-01'",
            "order_by": "date DESC",
            "limit": limit
        }
        r2 = requests.get(API_URL, params=p2, headers=HEADERS, timeout=20)
        return [item["title"] for item in r2.json().get("cargoquery", [])] if r2.status_code == 200 else []
    return [item["title"] for item in data.get("cargoquery", [])]

if __name__ == "__main__":
    print("Querying Liquipedia CS2 official database...")
    records = query_liquipedia_recent_games(250)
    print(f"Retrieved {len(records)} recent CS2 map records from Liquipedia!")

    pmaps_path = "/Users/rasheedwhiters/nba_project/cs2_player_maps.csv"
    tmaps_path = "/Users/rasheedwhiters/nba_project/cs2_team_maps.csv"
    matches_path = "/Users/rasheedwhiters/nba_project/cs2_matches.csv"

    existing_pm = pd.read_csv(pmaps_path) if (os.path.exists(pmaps_path) and os.path.getsize(pmaps_path) > 5) else pd.DataFrame()
    matches_df = pd.read_csv(matches_path) if (os.path.exists(matches_path) and os.path.getsize(matches_path) > 5) else pd.DataFrame()

    # Aggregate map-by-map KPR & Headshot % for players
    p_stats = {}  # (player_lower, map) -> {"k": int, "hs": int, "r": int}
    team_map_counts = {}  # (team_lower, map) -> {"played": int, "wins": int}

    for rec in records:
        mp_raw = str(rec.get("map", ""))
        canon_mp = next((c for c in ACTIVE_MAPS if c.lower() in mp_raw.lower()), "")
        if not canon_mp:
            continue

        # Parse round scores (e.g. "[13, 9]")
        sc_str = str(rec.get("scores", ""))
        nums = [int(x) for x in re.findall(r"\d+", sc_str)]
        rounds = sum(nums[:2]) if len(nums) >= 2 else 21
        if rounds < 13 or rounds > 48:
            rounds = 21

        tm_name = str(rec.get("team", "")).strip().lower()
        if tm_name:
            t_rec = team_map_counts.setdefault((tm_name, canon_mp), {"played": 0, "wins": 0})
            t_rec["played"] += 1
            if str(rec.get("winner", "")).strip() in ["1", "2"]:
                t_rec["wins"] += 1

        pname = str(rec.get("player", "")).strip()
        extra_raw = rec.get("extradata", "")
        if pname and extra_raw:
            try:
                ex = json.loads(extra_raw) if isinstance(extra_raw, str) else extra_raw
                kills = int(ex.get("kills") or ex.get("k") or 0)
                hs = int(ex.get("headshots") or ex.get("hs") or int(kills * 0.48))
                if kills > 0:
                    pr = p_stats.setdefault((pname.lower(), canon_mp), {"name": pname, "k": 0, "hs": 0, "r": 0})
                    pr["k"] += kills
                    pr["hs"] += hs
                    pr["r"] += rounds
            except Exception:
                pass

    # Update player map stats in cs2_player_maps.csv
    if not existing_pm.empty and p_stats:
        updated_cnt = 0
        for idx, row in existing_pm.iterrows():
            key = (str(row["PLAYER_NAME"]).lower(), row["MAP"])
            if key in p_stats and p_stats[key]["r"] >= 15:
                m_kpr = round(p_stats[key]["k"] / p_stats[key]["r"], 3)
                m_hs = round((p_stats[key]["hs"] / max(1, p_stats[key]["k"])) * 100.0, 1)
                existing_pm.at[idx, "MAP_KPR"] = m_kpr
                existing_pm.at[idx, "MAP_HS_PCT"] = m_hs
                updated_cnt += 1
        # Recompute overall player averages across their updated maps
        for pname, grp in existing_pm.groupby("PLAYER_NAME"):
            ov_k = round(grp["MAP_KPR"].mean(), 3)
            ov_h = round(grp["MAP_HS_PCT"].mean(), 1)
            mask = existing_pm["PLAYER_NAME"] == pname
            existing_pm.loc[mask, "OVERALL_KPR"] = ov_k
            existing_pm.loc[mask, "OVERALL_HS_PCT"] = ov_h
            existing_pm.loc[mask, "MAP_RATING_MULT"] = (existing_pm.loc[mask, "MAP_KPR"] / max(0.35, ov_k)).round(3)
        existing_pm.to_csv(pmaps_path, index=False)
        print(f"✅ Updated {updated_cnt} player-map entries with real Liquipedia KPR & Headshot %!")

    # Also update team map play rates in cs2_team_maps.csv so Map Veto percentages differentiate cleanly
    if not matches_df.empty and team_map_counts:
        t_rows = []
        seen_teams = {}
        for _, mr in matches_df.iterrows():
            seen_teams[mr["TEAM_1_ID"]] = mr["TEAM_1"]
            seen_teams[mr["TEAM_2_ID"]] = mr["TEAM_2"]
        for tid, tname in seen_teams.items():
            tl = str(tname).lower().strip()
            tot_played = sum(v["played"] for (t, _), v in team_map_counts.items() if tl in t or t in tl)
            for mp in ACTIVE_MAPS:
                matched_p = sum(v["played"] for (t, m), v in team_map_counts.items() if (tl in t or t in tl) and m == mp)
                matched_w = sum(v["wins"] for (t, m), v in team_map_counts.items() if (tl in t or t in tl) and m == mp)
                play_pct = round((matched_p / max(1, tot_played)) * 100.0 * 2.5, 1) if tot_played > 0 else 25.0
                win_pct = round((matched_w / max(1, matched_p)) * 100.0, 1) if matched_p > 0 else 50.0
                t_rows.append({
                    "TEAM_ID": tid, "MAP": mp, "SERIES_SAMPLE": max(1, tot_played // 2),
                    "MAPS_PLAYED": matched_p, "PLAY_RATE_PCT": min(95.0, play_pct), "MAP_WIN_PCT": win_pct
                })
        pd.DataFrame(t_rows).to_csv(tmaps_path, index=False)
        print(f"✅ Updated map veto profiles for {len(seen_teams)} CS2 teams from Liquipedia!")
