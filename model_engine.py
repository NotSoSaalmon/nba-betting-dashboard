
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

import os
import json
import math
import pandas as pd
from datetime import datetime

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

def calculate_projection(p_df, all_players_df, player_name, stat, opp_name, line, teams_df, shot_df, track_df, dvp_table, out_players_set=None, is_home=True, game_total=226.0, spread=0.0, market_line=None, sharp_over_prob=50.0, **kwargs):
    if not p_df.empty and all(c in p_df.columns for c in ["PTS", "REB", "AST"]):
        p_df = p_df.copy()
        if "PRA" not in p_df.columns:
            p_df["PRA"] = pd.to_numeric(p_df["PTS"], errors="coerce").fillna(0) + pd.to_numeric(p_df["REB"], errors="coerce").fillna(0) + pd.to_numeric(p_df["AST"], errors="coerce").fillna(0)
        if "PA" not in p_df.columns:
            p_df["PA"] = pd.to_numeric(p_df["PTS"], errors="coerce").fillna(0) + pd.to_numeric(p_df["AST"], errors="coerce").fillna(0)
        if "PR" not in p_df.columns:
            p_df["PR"] = pd.to_numeric(p_df["PTS"], errors="coerce").fillna(0) + pd.to_numeric(p_df["REB"], errors="coerce").fillna(0)
        if "RA" not in p_df.columns:
            p_df["RA"] = pd.to_numeric(p_df["REB"], errors="coerce").fillna(0) + pd.to_numeric(p_df["AST"], errors="coerce").fillna(0)

    if out_players_set is None:
        out_players_set = set()

    player_pos = next(iter(p_df["POS"])) if not p_df.empty else "G"
    team_abbr = next(iter(p_df["TEAM_ABBREVIATION"])) if not p_df.empty else ""
    valid_df = p_df[p_df["MIN"] >= 15]
    if len(valid_df) < 5:
        valid_df = p_df

    l10 = valid_df.head(10)
    l5_min = valid_df.head(5)["MIN"].mean()
    l10_min = l10["MIN"].mean()
    proj_min = (l5_min * 0.65) + (l10_min * 0.35)

    rate_per_min = l10[stat].sum() / l10["MIN"].sum() if l10["MIN"].sum() > 0 else 0
    rate_proj = rate_per_min * proj_min
    raw_avg = (valid_df.head(5)[stat].mean() * 0.60) + (l10[stat].mean() * 0.40)
    baseline = (rate_proj * 0.60) + (raw_avg * 0.40)

    t_row = track_df[track_df["PLAYER_NAME"] == player_name]
    opp_volume_note = ""
    if not t_row.empty:
        tr = t_row.squeeze()
        if stat == "REB" and tr["REB_CHANCES"] > 0:
            expected_reb = tr["REB_CHANCES"] * 0.56
            baseline = (baseline * 0.70) + (expected_reb * 0.30)
            opp_volume_note = f"{tr['REB_CHANCES']:.1f} Reb Ch/g"
        elif stat == "AST" and tr["POTENTIAL_AST"] > 0:
            expected_ast = tr["POTENTIAL_AST"] * 0.52
            baseline = (baseline * 0.70) + (expected_ast * 0.30)
            opp_volume_note = f"{tr['POTENTIAL_AST']:.1f} Pot Ast/g"
        elif stat == "PRA" and (tr["REB_CHANCES"] > 0 or tr["POTENTIAL_AST"] > 0):
            opp_volume_note = f"{tr['REB_CHANCES']:.1f} RebCh / {tr['POTENTIAL_AST']:.1f} PotAst"
        elif stat == "RA" and (tr["REB_CHANCES"] > 0 or tr["POTENTIAL_AST"] > 0):
            expected_ra = (tr["REB_CHANCES"] * 0.56) + (tr["POTENTIAL_AST"] * 0.52)
            baseline = (baseline * 0.70) + (expected_ra * 0.30)
            opp_volume_note = f"{tr['REB_CHANCES']:.1f} RebCh / {tr['POTENTIAL_AST']:.1f} PotAst"

    split_df = valid_df[valid_df["MATCHUP"].str.contains("vs." if is_home else "@", na=False)]
    if len(split_df) >= 3:
        baseline = (baseline * 0.80) + (split_df[stat].mean() * 0.20)

    opp_abbr = full_to_abbr.get(opp_name, "")
    if opp_abbr:
        h2h_df = valid_df[valid_df["MATCHUP"].str.contains(opp_abbr, na=False)]
        if len(h2h_df) >= 1:
            baseline = (baseline * 0.85) + (h2h_df[stat].mean() * 0.15)

    adj_pct = 0.0
    opp_row = teams_df[teams_df["TEAM_NAME"] == opp_name]
    if not opp_row.empty:
        opp_stats = opp_row.squeeze()
        pace_diff = (opp_stats["PACE"] / teams_df["PACE"].mean()) - 1.0
        if stat == "PTS":
            stat_diff = (opp_stats["OPP_PTS"] / teams_df["OPP_PTS"].mean()) - 1.0
        elif stat == "REB":
            stat_diff = (opp_stats["OPP_REB"] / teams_df["OPP_REB"].mean()) - 1.0
        elif stat == "AST":
            stat_diff = (opp_stats["OPP_AST"] / teams_df["OPP_AST"].mean()) - 1.0
        elif stat == "RA":
            opp_ra = opp_stats["OPP_REB"] + opp_stats["OPP_AST"]
            lg_ra = (teams_df["OPP_REB"] + teams_df["OPP_AST"]).mean()
            stat_diff = (opp_ra / lg_ra) - 1.0
        else:
            opp_pra = opp_stats["OPP_PTS"] + opp_stats["OPP_REB"] + opp_stats["OPP_AST"]
            lg_pra = (teams_df["OPP_PTS"] + teams_df["OPP_REB"] + teams_df["OPP_AST"]).mean()
            stat_diff = (opp_pra / lg_pra) - 1.0
        adj_pct += (pace_diff * 0.30) + (stat_diff * 0.25)

    dvp_row = dvp_table[(dvp_table["OPP_ABBR"] == opp_abbr) & (dvp_table["POS"] == player_pos)]
    if dvp_row.empty:
        dvp_label = "Neutral"
    else:
        r = dvp_row.squeeze()
        if f"LG_{stat}_PER_MIN" in r.index:
            lg_rate = r[f"LG_{stat}_PER_MIN"]
        elif stat == "PA":
            lg_rate = r.get("LG_PTS_PER_MIN", 0.55) + r.get("LG_AST_PER_MIN", 0.14)
        elif stat == "PR":
            lg_rate = r.get("LG_PTS_PER_MIN", 0.55) + r.get("LG_REB_PER_MIN", 0.24)
        elif stat == "RA":
            lg_rate = r.get("LG_REB_PER_MIN", 0.24) + r.get("LG_AST_PER_MIN", 0.14)
        elif stat == "PRA":
            lg_rate = r.get("LG_PTS_PER_MIN", 0.55) + r.get("LG_REB_PER_MIN", 0.24) + r.get("LG_AST_PER_MIN", 0.14)
        else:
            lg_rate = 0.50
        if f"{stat}_PER_MIN" in r.index:
            opp_rate = r[f"{stat}_PER_MIN"]
        elif stat == "PA":
            opp_rate = r.get("PTS_PER_MIN", 0.55) + r.get("AST_PER_MIN", 0.14)
        elif stat == "PR":
            opp_rate = r.get("PTS_PER_MIN", 0.55) + r.get("REB_PER_MIN", 0.24)
        else:
            opp_rate = lg_rate
        ratio = opp_rate / lg_rate if lg_rate > 0 else 1.0
        adj_pct += (ratio - 1.0) * 0.35
        pct = (ratio - 1) * 100
        if pct >= 3.0:
            dvp_label = f"🟢 Soft vs {player_pos} ({pct:+.0f}%)"
        elif pct <= -3.0:
            dvp_label = f"🔴 Tough vs {player_pos} ({pct:+.0f}%)"
        else:
            dvp_label = f"🟡 Neutral vs {player_pos}"

    p_shot = shot_df[shot_df["PLAYER_NAME"] == player_name]
    shot_label = "Standard"
    if not p_shot.empty and not opp_row.empty:
        ps = p_shot.squeeze()
        opp_s = opp_row.squeeze()
        pct_3, pct_2 = ps["PCT_PTS_3PT"], ps["PCT_PTS_2PT"]
        if pct_3 >= 0.42:
            style = f"3PT ({pct_3*100:.0f}%)"
        elif ps["PCT_PTS_PAINT"] >= 0.55:
            style = f"Paint ({ps['PCT_PTS_PAINT']*100:.0f}%)"
        else:
            style = f"Balanced ({pct_2*100:.0f}% 2P)"

        if stat == "PTS":
            ratio_3 = opp_s["OPP_FG3M"] / teams_df["OPP_FG3M"].mean()
            ratio_2 = opp_s["OPP_FG2M"] / teams_df["OPP_FG2M"].mean()
            total_fg = pct_3 + pct_2
            w_ratio = ((pct_3 * ratio_3) + (pct_2 * ratio_2)) / total_fg if total_fg > 0 else 1.0
            adj_pct += (w_ratio - 1.0) * 0.40
            shot_label = f"{style} [{(w_ratio - 1)*100:+.1f}%]"
        else:
            shot_label = opp_volume_note if opp_volume_note else style

    adj_pct += ((game_total - 226.0) / 226.0) * 0.35
    if spread >= 13.5:
        adj_pct -= 0.035
    latest_game_date = p_df["GAME_DATE"].max().date()
    is_b2b = ((datetime.now().date() - latest_game_date).days == 1)
    # --- EDGE #2: Blowout & Garbage-Time Minutes Elasticity (Spread >= 11.5) ---
    edge_tags = []
    if abs(spread) >= 11.5 and proj_min >= 30.0:
        blowout_cut = 0.91 if abs(spread) >= 14.5 else 0.94
        proj_min *= blowout_cut
        edge_tags.append(f"🚨 Blowout ({abs(spread):.1f})")

    # --- EDGE #3: Foul-Trouble Risk (High PF/36 vs High-FTA Opponent) ---
    if "PF" in valid_df.columns and valid_df["MIN"].sum() > 0:
        pf_per_36 = (valid_df["PF"].sum() / valid_df["MIN"].sum()) * 36.0
        opp_fta_avg = teams_df["OPP_FTA"].mean() if "OPP_FTA" in teams_df.columns else 22.0
        opp_sub = teams_df[teams_df["TEAM_NAME"] == opp_name]
        opp_fta_val = next(iter(opp_sub["OPP_FTA"])) if (not opp_sub.empty and "OPP_FTA" in opp_sub.columns) else opp_fta_avg
        if pf_per_36 >= 3.2 and opp_fta_val >= opp_fta_avg * 1.03:
            proj_min *= 0.955
            edge_tags.append("⚠️ Foul Risk")

    # --- EDGE #4: First-Game-Back Minutes Restriction (7+ Day Layoff) ---
    p_dates = sorted(p_df["GAME_DATE"].dt.date.unique(), reverse=True)
    days_off = (datetime.now().date() - p_dates[0]).days if p_dates else 0
    recent_gap = (p_dates[0] - p_dates[1]).days if len(p_dates) >= 2 else 0
    if days_off >= 7:
        proj_min = min(proj_min * 0.78, 25.0)
        edge_tags.append("🩹 1st Game Back")
    elif recent_gap >= 7:
        proj_min = min(proj_min * 0.85, 27.0)
        edge_tags.append("🩹 2nd Game Back")

    if is_b2b:
        adj_pct -= 0.025

    adj_pct = max(-0.15, min(0.15, adj_pct))
    raw_model_proj = baseline * (1.0 + adj_pct)

    usage_factor, usage_note = get_usage_boost(all_players_df, p_df, player_name, team_abbr, stat, out_players_set)
    raw_model_proj = raw_model_proj * usage_factor

    # Load self-calibrating weights from past graded picks
    weights_path = "/Users/rasheedwhiters/nba_project/model_weights.json"
    if not os.path.exists(weights_path):
        weights_path = "model_weights.json"
    w_data = {}
    if os.path.exists(weights_path):
        with open(weights_path, "r") as wf:
            w_data = json.load(wf)

    raw_model_proj = raw_model_proj * (1.0 + w_data.get("global_bias_adj", 0.0))
    # Detect PrizePicks promo discounts (line is >15% below raw projection)
    if (stat == "PTS" and line >= 12.5 and line <= valid_df.head(10)["PTS"].mean() * 0.80 and (valid_df.head(10)["PTS"].mean() - line) >= 3.5):
        final_proj = raw_model_proj
    else:
        final_proj = (raw_model_proj * 0.55) + (line * 0.45)

    min_std_floors = {"PTS": 5.5, "REB": 2.6, "AST": 2.1, "PRA": 7.0, "RA": 4.2}
    season_std = valid_df[stat].std()
    floor_std = max(min_std_floors.get(stat, 2.5), line * 0.24)
    std_dev = floor_std if pd.isna(season_std) else max(season_std, floor_std)

    z_score = (final_proj - line) / std_dev
    prob_over = norm_cdf(z_score)
    if final_proj >= line:
        lean = "OVER"
        win_prob = prob_over * 100
    else:
        lean = "UNDER"
        win_prob = (1.0 - prob_over) * 100

    cat_key = f"{stat}_{lean}"
    cat_mult = w_data.get(cat_key, 1.0)
    cat_wr = w_data.get("win_rates", {}).get(cat_key, 60.0)

    # Extra strict quality gate for categories currently under 60% win rate
    # Penalize low-minute bench players (<24 mpg) or small samples (<12 games)
    if len(valid_df) < 12 or proj_min < 24.0:
        cat_mult *= 0.78

    # Strict 7/10 hit-rate gate for historically weaker categories (<55% win rate)
    if cat_wr < 55.0:
        l10_vals = l10[stat]
        l10_med = l10_vals.median()
        l10_hits = (l10_vals > line).sum() if lean == "OVER" else (l10_vals < line).sum()
        med_agrees = (l10_med > line) if lean == "OVER" else (l10_med < line)
        dvp_agrees = ("Soft" in dvp_label) if lean == "OVER" else ("Tough" in dvp_label)
        if l10_hits < 7 or not med_agrees or not dvp_agrees:
            cat_mult *= 0.75
    elif cat_wr < 60.0:
        l10_vals = l10[stat]
        l10_med = l10_vals.median()
        l10_hits = (l10_vals > line).sum() if lean == "OVER" else (l10_vals < line).sum()
        med_agrees = (l10_med > line) if lean == "OVER" else (l10_med < line)
        # Penalize probability if L10 hit rate is below 6/10 or median disagrees
        if l10_hits < 6 or not med_agrees:
            cat_mult *= 0.82

    # Universal DvP Alignment: OVER requires Soft DvP, UNDER requires Tough DvP
    dvp_aligned = ("Soft" in dvp_label) if lean == "OVER" else ("Tough" in dvp_label)
    if not dvp_aligned:
        cat_mult *= 0.40

    # Factor in Cross-Book Line Discrepancies & Sharp Market No-Vig +EV
    if market_line is not None and market_line > 0:
        line_adv = (market_line - line) if lean == "OVER" else (line - market_line)
        if abs(line_adv) >= 0.5:
            # +2.5% win prob per 0.5-pt book advantage (capped at +6%), -3.0% penalty if market moved against us
            win_prob += max(-7.5, min(6.0, line_adv * (5.0 if line_adv > 0 else 6.0)))

    if sharp_over_prob is not None and sharp_over_prob != 50.0:
        market_side_prob = sharp_over_prob if lean == "OVER" else (100.0 - sharp_over_prob)
        if market_side_prob > 50.0:
            win_prob = (win_prob * 0.75) + (market_side_prob * 0.25)

    win_prob = 50.0 + ((win_prob - 50.0) * cat_mult)
    is_promo = (float(line) <= 1.5) or (market_line is not None and float(market_line) > 0 and float(line) < float(market_line) * 0.55)
    prob_cap = 78.0 if is_promo else 66.5
    win_prob = max(50.5, min(prob_cap, win_prob))
    if is_promo:
        usage_note = f"🏷️ PROMO {usage_note}".strip()
    pct_edge = ((final_proj - line) / line) * 100 if line > 0 else 0
    return final_proj, lean, win_prob, pct_edge, is_b2b, round(proj_min, 1), player_pos, dvp_label, shot_label, usage_note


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
    w_sum = max(0.01, w["l5_pm"] + w["l10_pm"] + w["l20_pm"] + w["sea_pm"])
    raw_rate = (
        (w["l5_pm"] / w_sum) * l5_pm
        + (w["l10_pm"] / w_sum) * l10_pm
        + (w["l20_pm"] / w_sum) * l20_pm
        + (w["sea_pm"] / w_sum) * sea_pm
        + w["is_home"] * is_home
    )
    base_proj = max(0.1, raw_rate * proj_min)

    dvp_mult, dvp_label = _dvp_multiplier(dvp_table, opponent, p_pos, stat_u)
    rest_mult = 0.985 if is_b2b else 1.0
    out_bump = 1.0
    usage_note = "Normal"
    _tm_col = "TEAM_ABBREVIATION" if "TEAM_ABBREVIATION" in df.columns else ("TEAM" if "TEAM" in df.columns else "")
    _own_tm = str(df[_tm_col].iloc[0]).strip().upper() if (_tm_col and not df.empty) else ""
    _same_tm_out = set()
    _me_low = str(player_name).strip().lower()

    # 1. Check injuries_out.csv and manual_injuries.csv directly (respects TEAM column edits)
    for _ipath in ("injuries_out.csv", "manual_injuries.csv"):
        if os.path.exists(_ipath) and os.path.getsize(_ipath) > 5:
            try:
                _idf = pd.read_csv(_ipath)
                _icols = {c.upper(): c for c in _idf.columns}
                _pcol = _icols.get("PLAYER_NAME") or _icols.get("PLAYER")
                _tcol = _icols.get("TEAM") or _icols.get("TEAM_ABBREVIATION") or _icols.get("TEAM_NAME")
                _scol = _icols.get("STATUS")
                if _pcol:
                    for _, _ir in _idf.iterrows():
                        _nm = str(_ir[_pcol]).strip()
                        if not _nm or _nm.lower() in ("nan", _me_low):
                            continue
                        if _scol and pd.notna(_ir[_scol]) and "OUT" not in str(_ir[_scol]).upper():
                            continue
                        _it = str(_ir[_tcol]).strip().upper() if (_tcol and pd.notna(_ir[_tcol])) else ""
                        if _own_tm and _it and (_own_tm in _it or _it in _own_tm):
                            _same_tm_out.add(_nm.lower())
            except Exception:
                pass

    # 2. Also check out_players passed in from app.py matched via all_players_df
    if out_players and _own_tm and all_players_df is not None and isinstance(all_players_df, pd.DataFrame):
        _ap_tm = "TEAM_ABBREVIATION" if "TEAM_ABBREVIATION" in all_players_df.columns else ("TEAM" if "TEAM" in all_players_df.columns else "")
        if _ap_tm and "PLAYER_NAME" in all_players_df.columns:
            _out_set = {str(x).strip().lower() for x in (out_players.keys() if isinstance(out_players, dict) else out_players)} - {_me_low}
            _tm_roster = set(
                all_players_df[all_players_df[_ap_tm].astype(str).str.upper() == _own_tm]["PLAYER_NAME"]
                .astype(str).str.strip().str.lower()
            )
            _same_tm_out.update(_tm_roster & _out_set)

    if _same_tm_out:
        _my_pts = float(valid["PTS"].head(15).mean()) if "PTS" in valid.columns else 15.0
        _total_boost = 0.0
        _key_tags = []
        for _out_nm in sorted(_same_tm_out):
            _o_pts, _o_ast, _o_reb = 8.0, 2.0, 3.0
            if all_players_df is not None and isinstance(all_players_df, pd.DataFrame) and "PLAYER_NAME" in all_players_df.columns:
                _odf = all_players_df[all_players_df["PLAYER_NAME"].astype(str).str.strip().str.lower() == _out_nm]
                if not _odf.empty:
                    _odf = _odf.head(15)
                    if "PTS" in _odf.columns:
                        _o_pts = float(pd.to_numeric(_odf["PTS"], errors="coerce").fillna(0.0).mean())
                    if "AST" in _odf.columns:
                        _o_ast = float(pd.to_numeric(_odf["AST"], errors="coerce").fillna(0.0).mean())
                    if "REB" in _odf.columns:
                        _o_reb = float(pd.to_numeric(_odf["REB"], errors="coerce").fillna(0.0).mean())
            _out_load = _o_pts + (1.5 * _o_ast)
            if _out_load < 11.0 and _o_reb < 6.5:
                continue
            _b = 0.0
            if stat_u in ("PTS", "FG3M", "PA", "PR", "PRA"):
                if _o_pts >= 20.0 and _o_pts >= _my_pts:
                    _b = 0.045
                elif _o_pts >= 18.0:
                    _b = 0.025
                elif _o_pts >= 11.0:
                    _b = 0.012
            if stat_u in ("AST", "PA", "RA", "PRA") and _o_ast >= 4.5:
                _b = max(_b, 0.04 if _o_ast >= 6.5 else 0.02)
            if stat_u in ("REB", "PR", "RA", "PRA") and _o_reb >= 6.5:
                _b = max(_b, 0.04 if _o_reb >= 9.0 else 0.02)
            _o_pos = ""
            _o_min = 0.0
            if pos_df is not None and isinstance(pos_df, pd.DataFrame) and "PLAYER_NAME" in pos_df.columns and "POS" in pos_df.columns:
                _opm = pos_df[pos_df["PLAYER_NAME"].astype(str).str.strip().str.lower() == _out_nm]
                if not _opm.empty:
                    _o_pos = str(_opm.iloc[0]["POS"]).upper()
            if all_players_df is not None and isinstance(all_players_df, pd.DataFrame) and "PLAYER_NAME" in all_players_df.columns and "MIN" in all_players_df.columns:
                _omdf = all_players_df[all_players_df["PLAYER_NAME"].astype(str).str.strip().str.lower() == _out_nm].head(15)
                if not _omdf.empty:
                    _o_min = float(pd.to_numeric(_omdf["MIN"], errors="coerce").fillna(0.0).mean())
            _my_grp = "C" if "C" in str(p_pos).upper() else ("G" if "G" in str(p_pos).upper() else "F")
            _out_grp = "C" if "C" in _o_pos else ("G" if "G" in _o_pos else ("F" if "F" in _o_pos else ""))
            _same_pos_starter = bool(_out_grp and _out_grp == _my_grp and _o_min >= 24.0)
            if _same_pos_starter:
                _b += 0.03
            if _b > 0.0:
                _total_boost += _b
                if _o_pts >= 20.0 and _o_pts >= _my_pts:
                    _role = f"#1 {_my_grp} OUT" if _same_pos_starter else "#1 OUT"
                elif _same_pos_starter:
                    _role = f"Start {_my_grp} OUT"
                else:
                    _role = "Starter OUT"
                _key_tags.append(f"{_out_nm.title().split()[-1]} ({_role})")
        if _total_boost > 0.0:
            out_bump = min(1.10, 1.0 + _total_boost)
            usage_note = f"{', '.join(_key_tags[:2])} +{round((out_bump - 1.0) * 100, 1)}%"
    base_proj *= out_bump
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
    fit_label = f"{stat_u} • Bounce ±{resid_std:.1f}"
    usage_note = "B2B (-1.5%)" if is_b2b else (usage_note if "usage_note" in locals() else "Normal")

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


