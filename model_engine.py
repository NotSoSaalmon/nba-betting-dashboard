import json
import math
import os
import pandas as pd

FALLBACK_PARAMS = {
    "PTS":  {"intercept": 0.0, "weights": {"l5_pm": 0.150, "l10_pm": 0.068, "l20_pm": 0.262, "sea_pm": 0.462, "l10_min": -0.00235, "is_home": 0.00677}, "oos_resid_std": 6.290},
    "REB":  {"intercept": 0.0, "weights": {"l5_pm": 0.111, "l10_pm": 0.168, "l20_pm": 0.278, "sea_pm": 0.375, "l10_min": -0.00124, "is_home": 0.00311}, "oos_resid_std": 2.581},
    "AST":  {"intercept": 0.0, "weights": {"l5_pm": 0.163, "l10_pm": 0.198, "l20_pm": 0.264, "sea_pm": 0.300, "l10_min": -0.00032, "is_home": 0.00293}, "oos_resid_std": 1.938},
    "FG3M": {"intercept": 0.0, "weights": {"l5_pm": 0.148, "l10_pm": 0.177, "l20_pm": 0.222, "sea_pm": 0.250, "l10_min": -0.00018, "is_home": 0.00147}, "oos_resid_std": 1.336},
    "PRA":  {"intercept": 0.0, "weights": {"l5_pm": 0.180, "l10_pm": 0.061, "l20_pm": 0.269, "sea_pm": 0.463, "l10_min": -0.00434, "is_home": 0.01278}, "oos_resid_std": 7.964},
    "PA":   {"intercept": 0.0, "weights": {"l5_pm": 0.173, "l10_pm": 0.076, "l20_pm": 0.275, "sea_pm": 0.449, "l10_min": -0.00317, "is_home": 0.00972}, "oos_resid_std": 6.843},
    "PR":   {"intercept": 0.0, "weights": {"l5_pm": 0.161, "l10_pm": 0.052, "l20_pm": 0.257, "sea_pm": 0.486, "l10_min": -0.00373, "is_home": 0.00985}, "oos_resid_std": 7.370},
    "RA":   {"intercept": 0.0, "weights": {"l5_pm": 0.117, "l10_pm": 0.158, "l20_pm": 0.279, "sea_pm": 0.374, "l10_min": -0.00155, "is_home": 0.00603}, "oos_resid_std": 3.502},
}

def _load_params():
    path = "nba_5yr_params.json"
    if os.path.exists(path) and os.path.getsize(path) > 5:
        try:
            loaded = json.load(open(path))
            if isinstance(loaded, dict) and loaded:
                return loaded
        except Exception:
            pass
    return FALLBACK_PARAMS

PARAMS_5YR = _load_params()

def _ensure_combos(df):
    if df is None or df.empty:
        return df
    if all(c in df.columns for c in ("PTS", "REB", "AST")) and ("PA" not in df.columns or "PR" not in df.columns):
        df = df.copy()
        for c in ("PTS", "REB", "AST"):
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
        df["PA"] = df["PTS"] + df["AST"]
        df["PR"] = df["PTS"] + df["REB"]
        df["RA"] = df["REB"] + df["AST"]
        df["PRA"] = df["PTS"] + df["REB"] + df["AST"]
    return df

def _norm_cdf_pct(z):
    return (0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))) * 100.0

def _dvp_multiplier(dvp_table, opponent, p_pos, stat):
    if dvp_table is None or not isinstance(dvp_table, pd.DataFrame) or dvp_table.empty:
        return 1.0, "Neutral DvP"
    try:
        sub = dvp_table
        for col in ("TEAM", "OPP", "OPP_ABBR", "TEAM_ABBR"):
            if col in sub.columns:
                m = sub[sub[col].astype(str).str.upper() == str(opponent).strip().upper()]
                if not m.empty:
                    sub = m
                    break
        if "POS" in sub.columns:
            p_grp = "C" if "C" in str(p_pos).upper() else ("G" if "G" in str(p_pos).upper() else "F")
            m = sub[sub["POS"].astype(str).str.upper().str.contains(p_grp, na=False)]
            if not m.empty:
                sub = m
        r = sub.iloc[0]
        if f"LG_{stat}_PER_MIN" in r.index:
            lg = float(r[f"LG_{stat}_PER_MIN"])
        elif stat == "PA":
            lg = float(r.get("LG_PTS_PER_MIN", 0.55)) + float(r.get("LG_AST_PER_MIN", 0.14))
        elif stat == "PR":
            lg = float(r.get("LG_PTS_PER_MIN", 0.55)) + float(r.get("LG_REB_PER_MIN", 0.24))
        elif stat == "RA":
            lg = float(r.get("LG_REB_PER_MIN", 0.24)) + float(r.get("LG_AST_PER_MIN", 0.14))
        elif stat == "PRA":
            lg = float(r.get("LG_PTS_PER_MIN", 0.55)) + float(r.get("LG_REB_PER_MIN", 0.24)) + float(r.get("LG_AST_PER_MIN", 0.14))
        else:
            lg = 0.0
        if f"{stat}_PER_MIN" in r.index:
            opp = float(r[f"{stat}_PER_MIN"])
        elif stat == "PA":
            opp = float(r.get("PTS_PER_MIN", 0.55)) + float(r.get("AST_PER_MIN", 0.14))
        elif stat == "PR":
            opp = float(r.get("PTS_PER_MIN", 0.55)) + float(r.get("REB_PER_MIN", 0.24))
        else:
            opp = lg
        if lg > 0 and opp > 0:
            # Cap DvP impact gently so 5-season player rate weights remain primary
            mult = max(0.94, min(1.06, 1.0 + ((opp / lg) - 1.0) * 0.45))
            if mult >= 1.025:
                return mult, f"Soft DvP (+{round((mult - 1.0) * 100, 1)}%)"
            if mult <= 0.975:
                return mult, f"Tough DvP ({round((mult - 1.0) * 100, 1)}%)"
    except Exception:
        pass
    return 1.0, "Neutral DvP"

def calculate_projection(
    p_df,
    all_players_df,
    player_name,
    stat,
    opponent,
    line,
    teams_df=None,
    shot_df=None,
    track_df=None,
    dvp_table=None,
    pos_df=None,
    out_players=None,
    market_line=None,
    sharp_over_prob=50.0,
    **kwargs,
):
    line_f = float(line)
    stat_u = str(stat).strip().upper()
    cfg = PARAMS_5YR.get(stat_u) or FALLBACK_PARAMS.get(stat_u) or FALLBACK_PARAMS["PTS"]
    w = cfg["weights"]
    resid_std = max(0.5, float(cfg.get("oos_resid_std", 4.0)))

    p_pos = "F"
    if pos_df is not None and isinstance(pos_df, pd.DataFrame) and not pos_df.empty and "PLAYER_NAME" in pos_df.columns and "POS" in pos_df.columns:
        pmatch = pos_df[pos_df["PLAYER_NAME"].astype(str).str.lower() == str(player_name).strip().lower()]
        if not pmatch.empty:
            p_pos = str(pmatch.iloc[0]["POS"])

    df = _ensure_combos(p_df)
    if df is None or df.empty or "MIN" not in df.columns or stat_u not in df.columns:
        return line_f, "OVER", 50.5, 0.0, False, 28.0, p_pos, "Neutral DvP", "5yr Baseline", "Normal"

    df = df.copy()
    df["MIN"] = pd.to_numeric(df["MIN"], errors="coerce").fillna(0.0)
    df[stat_u] = pd.to_numeric(df[stat_u], errors="coerce").fillna(0.0)
    valid = df[df["MIN"] >= 10.0]
    if valid.empty:
        valid = df

    # Anchor projected minutes to L10 + L20/Season (dampening single-game spikes)
    l10_min = float(valid["MIN"].head(10).mean())
    sea_min = float(valid["MIN"].mean())
    proj_min = round((l10_min * 0.65) + (sea_min * 0.35), 1)

    is_b2b = False
    is_home = 0.0
    if "GAME_DATE" in df.columns:
        dts = pd.to_datetime(df["GAME_DATE"], errors="coerce").dropna()
        if not dts.empty:
            today_d = pd.Timestamp.now().normalize()
            if (today_d - dts.iloc[0].normalize()).days == 1:
                is_b2b = True
    if "MATCHUP" in df.columns and not df.empty:
        last_m = str(df["MATCHUP"].iloc[0])
        if "@" in last_m and str(opponent).strip().upper() in last_m.upper():
            is_home = 1.0

    pm = valid[stat_u] / valid["MIN"].clip(lower=1.0)
    l5_pm = float(pm.head(5).mean())
    l10_pm = float(pm.head(10).mean())
    l20_pm = float(pm.head(20).mean())
    sea_pm = float(pm.mean())

    # Fitted 5-season rate formula (omits confounded is_b2b regression term)
    raw_rate = (
        float(cfg.get("intercept", 0.0))
        + w["l5_pm"] * l5_pm
        + w["l10_pm"] * l10_pm
        + w["l20_pm"] * l20_pm
        + w["sea_pm"] * sea_pm
        + w["l10_min"] * proj_min
        + w["is_home"] * is_home
    )
    base_proj = max(0.1, raw_rate * proj_min)

    dvp_mult, dvp_label = _dvp_multiplier(dvp_table, opponent, p_pos, stat_u)
    rest_mult = 0.985 if is_b2b else 1.0
    proj = round(max(0.1, base_proj * dvp_mult * rest_mult), 2)

    # Convert edge to win probability using true out-of-sample 2024-26 residual STD
    stat_over_prob = _norm_cdf_pct((proj - line_f) / resid_std)
    sh_over = float(sharp_over_prob) if sharp_over_prob is not None else 50.0
    if sh_over != 50.0:
        over_prob = (stat_over_prob * 0.70) + (sh_over * 0.30)
    else:
        over_prob = stat_over_prob

    lean = "OVER" if proj >= line_f else "UNDER"
    win_prob = round(min(74.0, max(50.5, over_prob if lean == "OVER" else (100.0 - over_prob))), 1)
    pct_edge = round(((proj - line_f) / max(0.5, line_f)) * 100.0, 2)
    fit_label = f"5yr Fit (STD {resid_std:.2f})"
    usage_note = "B2B (-1.5%)" if is_b2b else "Normal"

    return proj, lean, win_prob, pct_edge, is_b2b, proj_min, p_pos, dvp_label, fit_label, usage_note


def build_role_tier_dvp(all_players_df):
    """Brackets NBA players into Tier 1 (Alpha Engines), Tier 2 (Secondary Connectors), and Tier 3 (Role Finishers)
    and measures how each defense performs specifically against each player bracket ($0)."""
    if all_players_df is None or all_players_df.empty or "MATCHUP" not in all_players_df.columns:
        return {}, {}
    df = all_players_df[all_players_df["MIN"] >= 14].copy()
    if df.empty:
        return {}, {}

    for c in ["PTS", "REB", "AST", "FG3M"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["PRA"] = df["PTS"] + df["REB"] + df["AST"]
    df["PA"] = df["PTS"] + df["AST"]
    df["PR"] = df["PTS"] + df["REB"]
    df["RA"] = df["REB"] + df["AST"]

    # Classify each player into Role Tier based on season per-game averages
    p_avgs = df.groupby("PLAYER_NAME")[["PTS", "AST"]].mean()
    player_tier = {}
    for pname, r in p_avgs.iterrows():
        if r["PTS"] >= 23.5 or r["AST"] >= 6.5:
            player_tier[pname] = "T1_Alpha"
        elif r["PTS"] >= 12.5 or r["AST"] >= 3.2:
            player_tier[pname] = "T2_Connector"
        else:
            player_tier[pname] = "T3_Role"

    df["ROLE_TIER"] = df["PLAYER_NAME"].map(player_tier).fillna("T3_Role")
    df["OPP_ABBR"] = df["MATCHUP"].astype(str).apply(lambda m: m.split("vs.")[-1].strip() if "vs." in m else (m.split("@")[-1].strip() if "@" in m else ""))

    if "_dt" not in df.columns and "GAME_DATE" in df.columns:
        df["_dt"] = pd.to_datetime(df["GAME_DATE"], errors="coerce")
    if "_dt" in df.columns and not pd.isna(df["_dt"].max()):
        df = df[df["_dt"] >= (df["_dt"].max() - pd.Timedelta(days=30))]

    tier_dvp = {}
    for st in ["PTS", "REB", "AST", "PRA", "PA", "PR", "RA"]:
        df[f"{st}_PM"] = df[st] / df["MIN"].clip(lower=1.0)
        lg_t = df.groupby("ROLE_TIER")[f"{st}_PM"].mean().to_dict()
        opp_t = df.groupby(["OPP_ABBR", "ROLE_TIER"])[f"{st}_PM"].agg(["mean", "count"]).reset_index()
        for _, r in opp_t.iterrows():
            if r["count"] < 5:
                continue
            lv = lg_t.get(r["ROLE_TIER"], 0)
            if lv > 0:
                tier_dvp[(r["OPP_ABBR"], r["ROLE_TIER"], st)] = round(float(r["mean"]) / float(lv), 3)
    return player_tier, tier_dvp


team_abbr_map = {
    "ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BKN": "Brooklyn Nets",
    "CHA": "Charlotte Hornets", "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers",
    "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets", "DET": "Detroit Pistons",
    "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
    "LAC": "LA Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies",
    "MIA": "Miami Heat", "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves",
    "NOP": "New Orleans Pelicans", "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder",
    "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers", "PHX": "Phoenix Suns",
    "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs",
    "TOR": "Toronto Raptors", "UTA": "Utah Jazz", "WAS": "Washington Wizards"
}


full_to_abbr = {v: k for k, v in team_abbr_map.items()}


def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def load_all_data(base_path=""):
    all_players_df = pd.read_csv(f"{base_path}all_player_logs.csv")
    teams_df = pd.read_csv(f"{base_path}team_ratings.csv")
    pos_df = pd.read_csv(f"{base_path}player_positions.csv")
    shot_df = pd.read_csv(f"{base_path}player_shot_profile.csv")
    try:
        track_df = pd.read_csv(f"{base_path}player_tracking.csv")
    except FileNotFoundError:
        track_df = pd.DataFrame(columns=["PLAYER_NAME", "REB", "REB_CHANCES", "AST", "POTENTIAL_AST"])
    try:
        inj_df = pd.read_csv(f"{base_path}injuries_out.csv")
    except FileNotFoundError:
        inj_df = pd.DataFrame(columns=["PLAYER_NAME", "TEAM_NAME", "STATUS"])

    all_players_df["GAME_DATE"] = pd.to_datetime(all_players_df["GAME_DATE"])
    all_players_df["MIN"] = pd.to_numeric(all_players_df["MIN"], errors="coerce").fillna(0)
    all_players_df["PRA"] = all_players_df["PTS"] + all_players_df["REB"] + all_players_df["AST"]
    all_players_df["RA"] = all_players_df["REB"] + all_players_df["AST"]
    all_players_df = all_players_df.sort_values(by="GAME_DATE", ascending=False)

    pos_map = dict(zip(pos_df["PLAYER_NAME"], pos_df["POS"]))
    all_players_df["POS"] = all_players_df["PLAYER_NAME"].map(pos_map).fillna("G")
    all_players_df["OPP_ABBR"] = all_players_df["MATCHUP"].apply(lambda x: str(x).split(" ")[-1])

    dvp_logs = all_players_df[all_players_df["MIN"] >= 15].copy()
    dvp_grouped = dvp_logs.groupby(["OPP_ABBR", "POS"])[["MIN", "PTS", "REB", "AST", "PRA", "RA"]].sum().reset_index()
    for s in ["PTS", "REB", "AST", "PRA", "RA"]:
        dvp_grouped[f"{s}_PER_MIN"] = dvp_grouped[s] / dvp_grouped["MIN"]

    league_pos_avg = dvp_logs.groupby("POS")[["MIN", "PTS", "REB", "AST", "PRA", "RA"]].sum().reset_index()
    for s in ["PTS", "REB", "AST", "PRA", "RA"]:
        league_pos_avg[f"LG_{s}_PER_MIN"] = league_pos_avg[s] / league_pos_avg["MIN"]

    dvp_table = pd.merge(dvp_grouped, league_pos_avg[["POS", "LG_PTS_PER_MIN", "LG_REB_PER_MIN", "LG_AST_PER_MIN", "LG_PRA_PER_MIN", "LG_RA_PER_MIN"]], on="POS")

    return all_players_df, teams_df, shot_df, track_df, dvp_table, inj_df


def get_usage_boost(all_players_df, p_df, player_name, team_abbr, stat, out_players_set):
    team_logs = all_players_df[all_players_df["TEAM_ABBREVIATION"] == team_abbr]
    if team_logs.empty:
        return 1.0, ""

    star_stats = team_logs[team_logs["MIN"] >= 20].groupby("PLAYER_NAME")[["PTS", "AST"]].mean()
    star_stats["USAGE_PROXY"] = star_stats["PTS"] + (star_stats["AST"] * 1.5)
    top_stars = star_stats.sort_values(by="USAGE_PROXY", ascending=False).head(2).index.tolist()

    out_stars = [s for s in top_stars if s in out_players_set and s != player_name]
    if not out_stars:
        return 1.0, ""

    star_out = next(iter(out_stars))
    star_games = set(team_logs[team_logs["PLAYER_NAME"] == star_out]["GAME_ID"].unique())
    valid_p = p_df[p_df["MIN"] >= 15]
    without_df = valid_p[~valid_p["GAME_ID"].isin(star_games)]
    with_df = valid_p[valid_p["GAME_ID"].isin(star_games)]

    if len(without_df) >= 2 and len(with_df) >= 2 and with_df[stat].mean() > 0:
        actual_ratio = without_df[stat].mean() / with_df[stat].mean()
        boost_factor = max(1.0, min(1.22, 1 + (actual_ratio - 1) * 0.70))
    else:
        boost_factor = 1.12

    pct_bump = (boost_factor - 1.0) * 100
    last_name = star_out.split(" ")[-1]
    return boost_factor, f"⚡ +{pct_bump:.0f}% ({last_name} OUT)"


def build_opponent_shot_zone_vulnerabilities(all_players_df, shot_df):
    """Computes how much each NBA defense leaks PTS/FG3M/REB to specific player archetypes (Rim, 3PT, Pull-Up)."""
    if all_players_df.empty or shot_df.empty or "OPP_ABBR" not in all_players_df.columns:
        return {}
    p_col = "PLAYER_NAME" if "PLAYER_NAME" in all_players_df.columns else "PLAYER"
    sp_col = "PLAYER_NAME" if "PLAYER_NAME" in shot_df.columns else "PLAYER"
    arch_col = next((c for c in shot_df.columns if "ARCH" in c.upper() or "STYLE" in c.upper() or "ZONE" in c.upper()), None)
    if not arch_col:
        return {}
    merged = pd.merge(all_players_df[[p_col, "OPP_ABBR", "PTS", "FG3M"]].tail(4500), shot_df[[sp_col, arch_col]].drop_duplicates(), left_on=p_col, right_on=sp_col, how="inner")
    if merged.empty:
        return {}
    vuln = {}
    for arch, agrp in merged.groupby(arch_col):
        lg_pts = max(1.0, float(agrp["PTS"].mean()))
        for opp, ogrp in agrp.groupby("OPP_ABBR"):
            if len(ogrp) >= 6:
                ratio = round(max(0.90, min(1.12, float(ogrp["PTS"].mean()) / lg_pts)), 3)
                vuln[(str(opp).upper().strip(), str(arch))] = ratio
    return vuln

