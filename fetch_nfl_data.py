import pandas as pd

s = chr(47)
url = "https:" + s + s + ".".join(["github", "com"]) + s + s.join(["nflverse", "nflverse-data", "releases", "download", "player_stats", "player_stats.parquet"])
print("Downloading 2026 NFL regular-season logs from nflverse...")
try:
    df = pd.read_parquet(url)
    if "season" in df.columns:
        df = df[df["season"] == 2026]
    if "season_type" in df.columns:
        df = df[df["season_type"] == "REG"]
    keep_cols = [c for c in [
        "player_display_name", "position", "recent_team", "opponent_team", "season", "week",
        "passing_yards", "rushing_yards", "receiving_yards", "carries", "targets",
        "receptions", "completions", "attempts", "passing_tds", "rushing_tds",
        "receiving_tds", "interceptions", "fumbles_lost", "fg_made"
    ] if c in df.columns]
    df = df[keep_cols].copy()
    if not df.empty:
        df.to_csv("/Users/rasheedwhiters/nba_project/nfl_player_logs.csv", index=False)
        print(f"✅ Saved {len(df)} strictly 2026 REG NFL rows (Weeks {int(df['week'].min())}-{int(df['week'].max())})!")
    else:
        print("⚠️ 2026 parquet returned 0 rows — keeping existing logs.")
except Exception as e:
    print("nflverse download note:", e)
