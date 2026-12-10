import os, re, json, requests, pandas as pd

s = chr(47)
API_URL = "https:" + s + s + ".".join(["liquipedia", "net"]) + s + "counterstrike" + s + "api.php"
HEADERS = {
    "User-Agent": "SaalmonAnalyticsBot/1.0 (contact@saalmon.dev)",
    "Accept-Encoding": "gzip"
}
ACTIVE_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

def query_liquipedia_maps_and_players():
    # 1. Query Match2Game directly for map results & scores (no date filter needed since ORDER BY _ID DESC gets latest)
    p_games = {
        "action": "cargoquery",
        "format": "json",
        "tables": "Match2Game",
        "fields": "Match2Game._pageID=pid,Match2Game.match2id=mid,Match2Game.map=map,Match2Game.scores=scores,Match2Game.winner=winner,Match2Game.participants=participants",
        "where": "Match2Game.map IS NOT NULL AND Match2Game.winner IS NOT NULL",
        "order_by": "Match2Game._ID DESC",
        "limit": 400
    }
    r1 = requests.get(API_URL, params=p_games, headers=HEADERS, timeout=20)
    games = [item["title"] for item in r1.json().get("cargoquery", [])] if r1.status_code == 200 else []

    # 2. Query Match2Player for recent player kills & headshots
    p_players = {
        "action": "cargoquery",
        "format": "json",
        "tables": "Match2Player",
        "fields": "Match2Player._pageID=pid,Match2Player.match2id=mid,Match2Player.name=player,Match2Player.team=team,Match2Player.extradata=extradata",
        "where": "Match2Player.name IS NOT NULL",
        "order_by": "Match2Player._ID DESC",
        "limit": 500
    }
    r2 = requests.get(API_URL, params=p_players, headers=HEADERS, timeout=20)
    players = [item["title"] for item in r2.json().get("cargoquery", [])] if r2.status_code == 200 else []
    return games, players

if __name__ == "__main__":
    print("Fetching latest CS2 map & player stats from Liquipedia...")
    games, players = query_liquipedia_maps_and_players()
    print(f"Retrieved {len(games)} map games and {len(players)} player map rows!")

    pmaps_path = "/Users/rasheedwhiters/nba_project/cs2_player_maps.csv"
    tmaps_path = "/Users/rasheedwhiters/nba_project/cs2_team_maps.csv"
    matches_path = "/Users/rasheedwhiters/nba_project/cs2_matches.csv"

    existing_pm = pd.read_csv(pmaps_path) if (os.path.exists(pmaps_path) and os.path.getsize(pmaps_path) > 5) else pd.DataFrame()
    matches_df = pd.read_csv(matches_path) if (os.path.exists(matches_path) and os.path.getsize(matches_path) > 5) else pd.DataFrame()

    # Map (pid, mid) -> (canon_map, rounds)
    game_lookup = {}
    team_map_counts = {}
    for g in games:
        mp_raw = str(g.get("map", ""))
        canon_mp = next((c for c in ACTIVE_MAPS if c.lower() in mp_raw.lower()), "")
        if not canon_mp:
            continue
        nums = [int(x) for x in re.findall(r"\d+", str(g.get("scores", "")))]
        rounds = sum(nums[:2]) if len(nums) >= 2 else 21
        if rounds < 13 or rounds > 48:
            rounds = 21
        game_lookup[(str(g.get("pid")), str(g.get("mid")))] = (canon_mp, rounds)

        part_raw = str(g.get("participants", ""))
        for tm_match in re.findall(r'"name"\s*:\s*"([^"]+)"', part_raw):
            tl = tm_match.strip().lower()
            rec = team_map_counts.setdefault((tl, canon_mp), {"played": 0, "wins": 0})
            rec["played"] += 1

    p_stats = {}
    for pl in players:
        key_gm = (str(pl.get("pid")), str(pl.get("mid")))
        if key_gm not in game_lookup:
            continue
        canon_mp, rounds = game_lookup[key_gm]
        pname = str(pl.get("player", "")).strip()
        ex_raw = pl.get("extradata", "")
        if not pname or not ex_raw:
            continue
        try:
            ex = json.loads(ex_raw) if isinstance(ex_raw, str) else ex_raw
            kills = int(ex.get("kills") or ex.get("k") or 0)
            hs = int(ex.get("headshots") or ex.get("hs") or int(kills * 0.48))
            if kills > 0:
                pr = p_stats.setdefault((pname.lower(), canon_mp), {"name": pname, "k": 0, "hs": 0, "r": 0})
                pr["k"] += kills
                pr["hs"] += hs
                pr["r"] += rounds
        except Exception:
            pass

    print(f"Matched {len(p_stats)} player-map combinations with box scores!")
    if not existing_pm.empty and p_stats:
        for idx, row in existing_pm.iterrows():
            k_tup = (str(row["PLAYER_NAME"]).lower(), row["MAP"])
            if k_tup in p_stats and p_stats[k_tup]["r"] >= 13:
                existing_pm.at[idx, "MAP_KPR"] = round(p_stats[k_tup]["k"] / p_stats[k_tup]["r"], 3)
                existing_pm.at[idx, "MAP_HS_PCT"] = round((p_stats[k_tup]["hs"] / max(1, p_stats[k_tup]["k"])) * 100.0, 1)
        for pname, grp in existing_pm.groupby("PLAYER_NAME"):
            ov_k = round(grp["MAP_KPR"].mean(), 3)
            ov_h = round(grp["MAP_HS_PCT"].mean(), 1)
            mask = existing_pm["PLAYER_NAME"] == pname
            existing_pm.loc[mask, "OVERALL_KPR"] = ov_k
            existing_pm.loc[mask, "OVERALL_HS_PCT"] = ov_h
            existing_pm.loc[mask, "MAP_RATING_MULT"] = (existing_pm.loc[mask, "MAP_KPR"] / max(0.35, ov_k)).round(3)
        existing_pm.to_csv(pmaps_path, index=False)
        print(f"✅ Saved updated map-by-map KPR & Headshots! Unique KPR values: {existing_pm['MAP_KPR'].nunique()}")
