import math
import pandas as pd

NFL_13_STATS = [
    "ANYTIME_TD", "REC_YDS", "RUSH_YDS", "RUSH_ATT", "PASS_ATT",
    "PASS_TDS", "RECEPTIONS", "FANTASY_PP", "FG_MADE", "REC_TARGETS",
    "PASS_COMP", "LONGEST_COMP", "LONGEST_RUSH"
]

STAT_STD = {
    "ANYTIME_TD": 0.45, "REC_YDS": 23.5, "RUSH_YDS": 24.0, "RUSH_ATT": 4.2,
    "PASS_ATT": 6.2, "PASS_TDS": 0.85, "RECEPTIONS": 1.85, "FANTASY_PP": 5.8,
    "FG_MADE": 0.85, "REC_TARGETS": 2.3, "PASS_COMP": 4.5,
    "LONGEST_COMP": 11.5, "LONGEST_RUSH": 8.5,
}

DOME_TEAMS = {"DET", "MIN", "DAL", "ATL", "NO", "LV", "LAR", "LAC", "IND", "HOU", "ARI"}
COLD_OUTDOOR_TEAMS = {"BUF", "CHI", "GB", "CLE", "NE", "NYJ", "NYG", "PIT", "BAL", "DEN", "KC", "PHI", "CIN"}

def compute_prizepicks_nfl_fantasy(row):
    pass_yds = float(row.get("PASS_YDS", 0) or 0)
    pass_tds = float(row.get("PASS_TDS", 0) or 0)
    ints = float(row.get("INTERCEPTIONS", 0) or 0)
    rush_yds = float(row.get("RUSH_YDS", 0) or 0)
    rec_yds = float(row.get("REC_YDS", 0) or 0)
    recs = float(row.get("RECEPTIONS", 0) or 0)
    rush_tds = float(row.get("RUSH_TDS", 0) or 0)
    rec_tds = float(row.get("REC_TDS", 0) or 0)
    fumbles = float(row.get("FUMBLES_LOST", 0) or 0)
    return round(
        (pass_yds * 0.04) + (pass_tds * 4.0) - (ints * 2.0)
        + (rush_yds * 0.10) + (rec_yds * 0.10) + (recs * 1.0)
        + ((rush_tds + rec_tds) * 6.0) - (fumbles * 2.0),
        2
    )

def build_nfl_dvp_multipliers(logs_df):
    logs_df = normalize_nfl_logs_columns(logs_df)
    if logs_df.empty:
        return {}
    cols = {c.upper(): c for c in logs_df.columns}
    opp_col = cols.get("OPPONENT") or cols.get("OPP")
    pos_col = cols.get("POSITION") or cols.get("POS")
    if not opp_col or not pos_col:
        return {}
    dvp = {}
    for pos, stat_key in [("QB", "PASS_YDS"), ("RB", "RUSH_YDS"), ("WR", "REC_YDS"), ("TE", "REC_YDS")]:
        scol = cols.get(stat_key)
        if not scol:
            continue
        sub = logs_df[logs_df[pos_col].astype(str).str.upper() == pos].copy()
        sub[scol] = pd.to_numeric(sub[scol], errors="coerce")
        sub = sub.dropna(subset=[scol, opp_col])
        if sub.empty:
            continue
        lg_avg = max(1.0, float(sub[scol].mean()))
        for opp, ogrp in sub.groupby(opp_col):
            if len(ogrp) >= 3:
                mult = round(max(0.86, min(1.16, float(ogrp[scol].mean()) / lg_avg)), 3)
                dvp[(str(opp).upper().strip(), pos)] = mult
    return dvp

def build_active_nfl_depth_chart(logs_df, out_players_set=None):
    logs_df = normalize_nfl_logs_columns(logs_df)
    out_set = {x.strip().lower() for x in (out_players_set or set())}
    if logs_df.empty:
        return {}
    cols = {c.upper(): c for c in logs_df.columns}
    p_col = cols.get("PLAYER_NAME") or cols.get("PLAYER")
    t_col = cols.get("TEAM") or cols.get("RECENT_TEAM")
    pos_col = cols.get("POSITION") or cols.get("POS")
    w_col = cols.get("WEEK")
    if not p_col or not t_col:
        return {}
    df = logs_df.sort_values(by=w_col) if w_col else logs_df.copy()
    active_roles = {}
    for tm, tgrp in df.groupby(t_col):
        recent = tgrp.tail(65)
        p_stats = []
        for pname, psub in recent.groupby(p_col):
            pos = str(next(iter(psub[pos_col]))).upper().strip() if pos_col else ""
            p_att = float(pd.to_numeric(psub[cols["PASS_ATT"]], errors="coerce").fillna(0).mean()) if "PASS_ATT" in cols else 0.0
            r_att = float(pd.to_numeric(psub[cols["RUSH_ATT"]], errors="coerce").fillna(0).mean()) if "RUSH_ATT" in cols else 0.0
            tgts = float(pd.to_numeric(psub[cols["REC_TARGETS"]], errors="coerce").fillna(0).mean()) if "REC_TARGETS" in cols else 0.0
            fg_att = float(pd.to_numeric(psub[cols["FG_MADE"]], errors="coerce").fillna(0).mean()) if "FG_MADE" in cols else 0.0
            is_out = pname.strip().lower() in out_set
            p_stats.append({"name": pname.strip(), "pos": pos, "p_att": p_att, "r_att": r_att, "tgts": tgts, "fg": fg_att, "is_out": is_out})
        sdf = pd.DataFrame(p_stats)
        if sdf.empty:
            continue
        qbs = sdf[(sdf["pos"] == "QB") | (sdf["p_att"] >= 8.0)].sort_values(by="p_att", ascending=False)
        healthy_qbs = qbs[~qbs["is_out"]]
        backup_qb_active = bool(not qbs.empty and qbs.iloc[0]["is_out"])
        if not healthy_qbs.empty:
            active_roles[healthy_qbs.iloc[0]["name"].lower()] = {"role": "QB1 (Promoted QB2)" if backup_qb_active else "QB1", "team": str(tm).upper().strip(), "backup_qb_active": backup_qb_active, "usage_boost": 1.0}
        rbs = sdf[(sdf["pos"] == "RB") | ((sdf["pos"] != "QB") & (sdf["r_att"] >= 4.0))].sort_values(by="r_att", ascending=False)
        healthy_rbs = rbs[~rbs["is_out"]]
        rb_out = bool(len(rbs) >= 2 and (rbs.iloc[0]["is_out"] or rbs.iloc[1]["is_out"]))
        if not healthy_rbs.empty:
            rb1_c = max(1.0, float(healthy_rbs.iloc[0]["r_att"]))
            active_roles[healthy_rbs.iloc[0]["name"].lower()] = {"role": "RB1", "team": str(tm).upper().strip(), "backup_qb_active": backup_qb_active, "usage_boost": 1.12 if rb_out else 1.0}
            if len(healthy_rbs) >= 2 and (float(healthy_rbs.iloc[1]["r_att"]) / (rb1_c + float(healthy_rbs.iloc[1]["r_att"]))) >= 0.32:
                active_roles[healthy_rbs.iloc[1]["name"].lower()] = {"role": "RB2 (Split)", "team": str(tm).upper().strip(), "backup_qb_active": backup_qb_active, "usage_boost": 1.0}
        wrs = sdf[sdf["pos"] == "WR"].sort_values(by="tgts", ascending=False)
        healthy_wrs = wrs[~wrs["is_out"]]
        wr_out = bool(len(wrs) >= 2 and (wrs.iloc[0]["is_out"] or wrs.iloc[1]["is_out"]))
        for idx_w, (_, wrow) in enumerate(healthy_wrs.head(2).iterrows()):
            active_roles[wrow["name"].lower()] = {"role": f"WR{idx_w + 1}", "team": str(tm).upper().strip(), "backup_qb_active": backup_qb_active, "usage_boost": 1.10 if wr_out else 1.0}
        tes = sdf[sdf["pos"] == "TE"].sort_values(by="tgts", ascending=False)
        healthy_tes = tes[~tes["is_out"]]
        for idx_t, (_, trow) in enumerate(healthy_tes.head(2).iterrows()):
            active_roles[trow["name"].lower()] = {"role": f"TE{idx_t + 1}", "team": str(tm).upper().strip(), "backup_qb_active": backup_qb_active, "usage_boost": 1.06 if wr_out else 1.0}
        ks = sdf[(sdf["pos"] == "K") | (sdf["fg"] > 0)].sort_values(by="fg", ascending=False)
        healthy_ks = ks[~ks["is_out"]]
        if not healthy_ks.empty:
            active_roles[healthy_ks.iloc[0]["name"].lower()] = {"role": "K1", "team": str(tm).upper().strip(), "backup_qb_active": backup_qb_active, "usage_boost": 1.0}
    return active_roles

def project_nfl_player_stat(p_logs, stat_code, line_val, role_info, game_total=45.5, spread=0.0, sharp_over_prob=50.0, opp_team="", home_team="", dvp_map=None):
    p_logs = normalize_nfl_logs_columns(p_logs)
    if p_logs.empty or stat_code not in NFL_13_STATS:
        return None
    cols = {c.upper(): c for c in p_logs.columns}
    df = p_logs.copy()
    if "FANTASY_PP" not in cols:
        df["FANTASY_PP"] = df.apply(compute_prizepicks_nfl_fantasy, axis=1)
        cols["FANTASY_PP"] = "FANTASY_PP"
    if "ANYTIME_TD" not in cols:
        r_td = pd.to_numeric(df[cols["RUSH_TDS"]], errors="coerce").fillna(0) if "RUSH_TDS" in cols else pd.Series(0.0, index=df.index)
        c_td = pd.to_numeric(df[cols["REC_TDS"]], errors="coerce").fillna(0) if "REC_TDS" in cols else pd.Series(0.0, index=df.index)
        df["ANYTIME_TD"] = ((r_td + c_td) >= 1).astype(float)
        cols["ANYTIME_TD"] = "ANYTIME_TD"

    scol = cols.get(stat_code)
    if not scol:
        return None
    vals = pd.to_numeric(df[scol], errors="coerce").dropna().tail(6)
    if len(vals) < 3:
        return None

    l3_m = float(vals.tail(3).mean())
    sea_m = float(vals.mean())
    base_proj = (l3_m * 0.62) + (sea_m * 0.38)
    # Volume Trend Confirmation: check underlying carries or targets momentum
    opp_vol_boost = 1.0
    if stat_code in ["RUSH_YDS", "FANTASY_PP"] and "RUSH_ATT" in cols:
        c_v = pd.to_numeric(df[cols["RUSH_ATT"]], errors="coerce").dropna().tail(6)
        if len(c_v) >= 3:
            if c_v.tail(3).mean() >= c_v.mean() * 1.06: opp_vol_boost = 1.03
            elif c_v.tail(3).mean() <= c_v.mean() * 0.88: opp_vol_boost = 0.96
    elif stat_code in ["REC_YDS", "RECEPTIONS", "FANTASY_PP"] and "REC_TARGETS" in cols:
        t_v = pd.to_numeric(df[cols["REC_TARGETS"]], errors="coerce").dropna().tail(6)
        if len(t_v) >= 3:
            if t_v.tail(3).mean() >= t_v.mean() * 1.06: opp_vol_boost = 1.03
            elif t_v.tail(3).mean() <= t_v.mean() * 0.88: opp_vol_boost = 0.96
    base_proj *= opp_vol_boost
    # Same-Season Head-to-Head (H2H) Rematch History (18% weight when player already faced opp_team in 2026)
    h2h_tag = ""
    if opp_team and "OPPONENT" in cols and stat_code != "ANYTIME_TD":
        h2h_sub = df[df[cols["OPPONENT"]].astype(str).str.upper().str.strip() == str(opp_team).upper().strip()]
        h2h_vals = pd.to_numeric(h2h_sub[scol], errors="coerce").dropna()
        if not h2h_vals.empty:
            h2h_avg = round(float(h2h_vals.mean()), 1)
            base_proj = (base_proj * 0.82) + (h2h_avg * 0.18)
            h2h_tag = f"⚔️ H2H: {h2h_avg}" 
    role_str = role_info.get("role", "")
    pos_key = next((p for p in ["QB", "RB", "WR", "TE", "K"] if role_str.startswith(p)), "")

    pace_mult = 1.0 + ((float(game_total or 45.5) - 45.5) * 0.006)
    script_mult = 1.0
    if pos_key == "RB" and stat_code in ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH"]:
        script_mult = 1.0 + max(-0.08, min(0.08, (-float(spread or 0.0)) * 0.01))
    elif pos_key in ["QB", "WR", "TE"] and stat_code in ["PASS_ATT", "PASS_COMP", "REC_YDS", "RECEPTIONS", "REC_TARGETS"]:
        script_mult = 1.0 + max(-0.06, min(0.08, float(spread or 0.0) * 0.008))

    dvp_mult = dvp_map.get((str(opp_team).upper().strip(), pos_key), 1.0) if (dvp_map and opp_team and pos_key in ["QB", "RB", "WR", "TE"]) else 1.0

    h_code = str(home_team or role_info.get("team", "")).upper().strip()
    weather_mult, weather_tag = 1.0, ""
    if h_code in DOME_TEAMS and stat_code in ["PASS_ATT", "PASS_COMP", "REC_YDS", "LONGEST_COMP", "FG_MADE", "FANTASY_PP"]:
        weather_mult, weather_tag = 1.03, "🏟️ Dome Boost"
    elif h_code in COLD_OUTDOOR_TEAMS:
        if stat_code in ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH"]:
            weather_mult, weather_tag = 1.03, "❄️ Dec Run Tilt"
        elif stat_code in ["LONGEST_COMP", "FG_MADE"]:
            weather_mult, weather_tag = 0.96, "🌬️ Outdoor Wind Risk"

    usage_mult = float(role_info.get("usage_boost", 1.0))
    qb2_mult = 0.93 if (role_info.get("backup_qb_active") and pos_key in ["WR", "TE"] and stat_code in ["REC_YDS", "ANYTIME_TD", "LONGEST_COMP"]) else 1.0

    raw_mult = max(0.86, min(1.14, pace_mult * script_mult * dvp_mult * weather_mult * usage_mult * qb2_mult))
    stat_proj = base_proj * raw_mult
    # Anchor 72% statistical projection + 28% PrizePicks/Vegas line (prevents outlier 4-game spikes from overshooting)
    if stat_code != "ANYTIME_TD" and float(line_val or 0) > 0:
        stat_proj = (stat_proj * 0.68) + (float(line_val) * 0.32)
    proj = round(stat_proj, 2 if stat_code == "ANYTIME_TD" else 1)

    if stat_code == "ANYTIME_TD":
        hist_td_pct = min(75.0, max(12.0, proj * 100.0))
        td_prob = round((hist_td_pct * 0.55) + (float(sharp_over_prob) * 0.45), 1) if (sharp_over_prob and float(sharp_over_prob) != 50.0) else round(hist_td_pct, 1)
        if pos_key == "QB":
            r_att_col = cols.get("RUSH_ATT")
            if r_att_col and pd.to_numeric(df[r_att_col], errors="coerce").fillna(0).mean() >= 4.5:
                td_prob = min(74.0, round(td_prob + 3.5, 1))
        # Anytime TD on PrizePicks is an OVER-only square — never recommend UNDER 0.5 TD
        if td_prob < 58.5:
            return None
        lean = "OVER"
        win_prob = min(72.0, round(td_prob, 1))
    else:
        diff = proj - float(line_val)
        lean = "OVER" if diff > 0 else "UNDER"
        z = abs(diff) / STAT_STD.get(stat_code, 10.0)
        raw_prob = 50.0 + (math.erf(z / math.sqrt(2.0)) * 50.0)
        if sharp_over_prob and float(sharp_over_prob) != 50.0:
            book_side = float(sharp_over_prob) if lean == "OVER" else (100.0 - float(sharp_over_prob))
            raw_prob = (raw_prob * 0.72) + (book_side * 0.28)
        win_prob = min(70.5, max(50.5, round(raw_prob, 1)))

    note_parts = [f"Role: {role_str}"]
    if dvp_mult >= 1.05: note_parts.append(f"🎯 {pos_key} Target/Yard Funnel (+{int(round((dvp_mult-1)*100))}%)")
    elif dvp_mult <= 0.94: note_parts.append(f"🔴 Tough {pos_key} DvP")
    if usage_mult > 1.0: note_parts.append("📈 Injury Usage Boost")
    if weather_tag: note_parts.append(weather_tag)
    if h2h_tag: note_parts.append(h2h_tag)
    if role_info.get("backup_qb_active"): note_parts.append("⚠️ QB2 Starting")

    return {"Proj": proj, "Lean": lean, "WinProb": win_prob, "Role": role_str, "Note": " | ".join(note_parts)}

def project_nfl_player_stat(p_logs, stat_code, line_val, role_info, game_total=45.5, spread=0.0, sharp_over_prob=50.0, opp_team="", home_team="", dvp_map=None):
    if p_logs.empty or stat_code not in NFL_13_STATS:
        return None
    cols = {c.upper(): c for c in p_logs.columns}
    df = p_logs.copy()
    if "FANTASY_PP" not in cols:
        df["FANTASY_PP"] = df.apply(compute_prizepicks_nfl_fantasy, axis=1)
        cols["FANTASY_PP"] = "FANTASY_PP"
    if "ANYTIME_TD" not in cols:
        r_td = pd.to_numeric(df[cols["RUSH_TDS"]], errors="coerce").fillna(0) if "RUSH_TDS" in cols else pd.Series(0.0, index=df.index)
        c_td = pd.to_numeric(df[cols["REC_TDS"]], errors="coerce").fillna(0) if "REC_TDS" in cols else pd.Series(0.0, index=df.index)
        df["ANYTIME_TD"] = ((r_td + c_td) >= 1).astype(float)
        cols["ANYTIME_TD"] = "ANYTIME_TD"

    scol = cols.get(stat_code)
    if not scol:
        return None
    vals = pd.to_numeric(df[scol], errors="coerce").dropna()
    if len(vals) < 3:
        return None

    base_proj = (float(vals.tail(4).mean()) * 0.58) + (float(vals.mean()) * 0.42)
    role_str = role_info.get("role", "")
    pos_key = next((p for p in ["QB", "RB", "WR", "TE", "K"] if role_str.startswith(p)), "")

    pace_mult = 1.0 + ((float(game_total or 45.5) - 45.5) * 0.006)
    script_mult = 1.0
    if pos_key == "RB" and stat_code in ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH"]:
        script_mult = 1.0 + max(-0.08, min(0.08, (-float(spread or 0.0)) * 0.01))
    elif pos_key in ["QB", "WR", "TE"] and stat_code in ["PASS_ATT", "PASS_COMP", "REC_YDS", "RECEPTIONS", "REC_TARGETS"]:
        script_mult = 1.0 + max(-0.06, min(0.08, float(spread or 0.0) * 0.008))

    dvp_mult = dvp_map.get((str(opp_team).upper().strip(), pos_key), 1.0) if (dvp_map and opp_team and pos_key in ["QB", "RB", "WR", "TE"]) else 1.0

    h_code = str(home_team or role_info.get("team", "")).upper().strip()
    weather_mult, weather_tag = 1.0, ""
    if h_code in DOME_TEAMS and stat_code in ["PASS_ATT", "PASS_COMP", "REC_YDS", "LONGEST_COMP", "FG_MADE", "FANTASY_PP"]:
        weather_mult, weather_tag = 1.03, "🏟️ Dome Boost"
    elif h_code in COLD_OUTDOOR_TEAMS:
        if stat_code in ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH"]:
            weather_mult, weather_tag = 1.03, "❄️ Dec Run Tilt"
        elif stat_code in ["LONGEST_COMP", "FG_MADE"]:
            weather_mult, weather_tag = 0.96, "🌬️ Outdoor Wind Risk"

    usage_mult = float(role_info.get("usage_boost", 1.0))
    qb2_mult = 0.93 if (role_info.get("backup_qb_active") and pos_key in ["WR", "TE"] and stat_code in ["REC_YDS", "ANYTIME_TD", "LONGEST_COMP"]) else 1.0

    proj = round(base_proj * pace_mult * script_mult * dvp_mult * weather_mult * usage_mult * qb2_mult, 2 if stat_code == "ANYTIME_TD" else 1)

    if stat_code == "ANYTIME_TD":
        hist_td_pct = min(75.0, max(12.0, proj * 100.0))
        td_prob = round((hist_td_pct * 0.55) + (float(sharp_over_prob) * 0.45), 1) if (sharp_over_prob and float(sharp_over_prob) != 50.0) else round(hist_td_pct, 1)
        if pos_key == "QB":
            r_att_col = cols.get("RUSH_ATT")
            if r_att_col and pd.to_numeric(df[r_att_col], errors="coerce").fillna(0).mean() >= 4.5:
                td_prob = min(74.0, round(td_prob + 3.5, 1))
        lean = "OVER" if td_prob >= 57.5 else "UNDER"
        win_prob = min(72.0, max(50.5, td_prob if lean == "OVER" else round(100.0 - td_prob, 1)))
    else:
        diff = proj - float(line_val)
        lean = "OVER" if diff > 0 else "UNDER"
        z = abs(diff) / STAT_STD.get(stat_code, 10.0)
        raw_prob = 50.0 + (math.erf(z / math.sqrt(2.0)) * 50.0)
        if sharp_over_prob and float(sharp_over_prob) != 50.0:
            book_side = float(sharp_over_prob) if lean == "OVER" else (100.0 - float(sharp_over_prob))
            raw_prob = (raw_prob * 0.72) + (book_side * 0.28)
        win_prob = min(70.5, max(50.5, round(raw_prob, 1)))

    note_parts = [f"Role: {role_str}"]
    if dvp_mult >= 1.05: note_parts.append(f"🟢 Soft {pos_key} DvP")
    elif dvp_mult <= 0.94: note_parts.append(f"🔴 Tough {pos_key} DvP")
    if usage_mult > 1.0: note_parts.append("📈 Injury Usage Boost")
    if weather_tag: note_parts.append(weather_tag)
    if role_info.get("backup_qb_active"): note_parts.append("⚠️ QB2 Starting")

    return {"Proj": proj, "Lean": lean, "WinProb": win_prob, "Role": role_str, "Note": " | ".join(note_parts)}

def project_nfl_player_stat(p_logs, stat_code, line_val, role_info, game_total=45.5, spread=0.0, sharp_over_prob=50.0, opp_team="", home_team="", dvp_map=None):
    if p_logs.empty or stat_code not in NFL_13_STATS:
        return None
    cols = {c.upper(): c for c in p_logs.columns}
    df = p_logs.copy()
    if "FANTASY_PP" not in cols:
        df["FANTASY_PP"] = df.apply(compute_prizepicks_nfl_fantasy, axis=1)
        cols["FANTASY_PP"] = "FANTASY_PP"
    if "ANYTIME_TD" not in cols:
        r_td = pd.to_numeric(df[cols["RUSH_TDS"]], errors="coerce").fillna(0) if "RUSH_TDS" in cols else pd.Series(0.0, index=df.index)
        c_td = pd.to_numeric(df[cols["REC_TDS"]], errors="coerce").fillna(0) if "REC_TDS" in cols else pd.Series(0.0, index=df.index)
        df["ANYTIME_TD"] = ((r_td + c_td) >= 1).astype(float)
        cols["ANYTIME_TD"] = "ANYTIME_TD"

    scol = cols.get(stat_code)
    if not scol:
        return None
    vals = pd.to_numeric(df[scol], errors="coerce").dropna()
    if len(vals) < 3:
        return None

    base_proj = (float(vals.tail(4).mean()) * 0.58) + (float(vals.mean()) * 0.42)
    role_str = role_info.get("role", "")
    pos_key = next((p for p in ["QB", "RB", "WR", "TE", "K"] if role_str.startswith(p)), "")

    pace_mult = 1.0 + ((float(game_total or 45.5) - 45.5) * 0.006)
    script_mult = 1.0
    if pos_key == "RB" and stat_code in ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH"]:
        script_mult = 1.0 + max(-0.08, min(0.08, (-float(spread or 0.0)) * 0.01))
    elif pos_key in ["QB", "WR", "TE"] and stat_code in ["PASS_ATT", "PASS_COMP", "REC_YDS", "RECEPTIONS", "REC_TARGETS"]:
        script_mult = 1.0 + max(-0.06, min(0.08, float(spread or 0.0) * 0.008))

    dvp_mult = dvp_map.get((str(opp_team).upper().strip(), pos_key), 1.0) if (dvp_map and opp_team and pos_key in ["QB", "RB", "WR", "TE"]) else 1.0

    h_code = str(home_team or role_info.get("team", "")).upper().strip()
    weather_mult, weather_tag = 1.0, ""
    if h_code in DOME_TEAMS and stat_code in ["PASS_ATT", "PASS_COMP", "REC_YDS", "LONGEST_COMP", "FG_MADE", "FANTASY_PP"]:
        weather_mult, weather_tag = 1.03, "🏟️ Dome Boost"
    elif h_code in COLD_OUTDOOR_TEAMS:
        if stat_code in ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH"]:
            weather_mult, weather_tag = 1.03, "❄️ Dec Run Tilt"
        elif stat_code in ["LONGEST_COMP", "FG_MADE"]:
            weather_mult, weather_tag = 0.96, "🌬️ Outdoor Wind Risk"

    usage_mult = float(role_info.get("usage_boost", 1.0))
    qb2_mult = 0.93 if (role_info.get("backup_qb_active") and pos_key in ["WR", "TE"] and stat_code in ["REC_YDS", "ANYTIME_TD", "LONGEST_COMP"]) else 1.0

    proj = round(base_proj * pace_mult * script_mult * dvp_mult * weather_mult * usage_mult * qb2_mult, 2 if stat_code == "ANYTIME_TD" else 1)

    if stat_code == "ANYTIME_TD":
        hist_td_pct = min(75.0, max(12.0, proj * 100.0))
        td_prob = round((hist_td_pct * 0.55) + (float(sharp_over_prob) * 0.45), 1) if (sharp_over_prob and float(sharp_over_prob) != 50.0) else round(hist_td_pct, 1)
        if pos_key == "QB":
            r_att_col = cols.get("RUSH_ATT")
            if r_att_col and pd.to_numeric(df[r_att_col], errors="coerce").fillna(0).mean() >= 4.5:
                td_prob = min(74.0, round(td_prob + 3.5, 1))
        lean = "OVER" if td_prob >= 57.5 else "UNDER"
        win_prob = min(72.0, max(50.5, td_prob if lean == "OVER" else round(100.0 - td_prob, 1)))
    else:
        diff = proj - float(line_val)
        lean = "OVER" if diff > 0 else "UNDER"
        z = abs(diff) / STAT_STD.get(stat_code, 10.0)
        raw_prob = 50.0 + (math.erf(z / math.sqrt(2.0)) * 50.0)
        if sharp_over_prob and float(sharp_over_prob) != 50.0:
            book_side = float(sharp_over_prob) if lean == "OVER" else (100.0 - float(sharp_over_prob))
            raw_prob = (raw_prob * 0.72) + (book_side * 0.28)
        win_prob = min(70.5, max(50.5, round(raw_prob, 1)))

    note_parts = [f"Role: {role_str}"]
    if dvp_mult >= 1.05: note_parts.append(f"🟢 Soft {pos_key} DvP")
    elif dvp_mult <= 0.94: note_parts.append(f"🔴 Tough {pos_key} DvP")
    if usage_mult > 1.0: note_parts.append("📈 Injury Usage Boost")
    if weather_tag: note_parts.append(weather_tag)
    if role_info.get("backup_qb_active"): note_parts.append("⚠️ QB2 Starting")

    return {"Proj": proj, "Lean": lean, "WinProb": win_prob, "Role": role_str, "Note": " | ".join(note_parts)}

nfl_abbr_map = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL",
    "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
    "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL",
    "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX",
    "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC",
    "Los Angeles Rams": "LAR", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN",
    "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT",
    "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB",
    "Tennessee Titans": "TEN", "Washington Commanders": "WAS"
}


def normalize_nfl_logs_columns(df):
    if df.empty:
        return df
    rename_map = {
        "player_display_name": "PLAYER_NAME",
        "recent_team": "TEAM",
        "opponent_team": "OPPONENT",
        "passing_yards": "PASS_YDS",
        "rushing_yards": "RUSH_YDS",
        "receiving_yards": "REC_YDS",
        "carries": "RUSH_ATT",
        "targets": "REC_TARGETS",
        "completions": "PASS_COMP",
        "attempts": "PASS_ATT",
        "passing_tds": "PASS_TDS",
        "rushing_tds": "RUSH_TDS",
        "receiving_tds": "REC_TDS",
        "fg_made": "FG_MADE",
    }
    for k, v in rename_map.items():
        if k in df.columns and v not in df.columns:
            df[v] = df[k]
    return df

def load_nfl_data():
    import os
    logs = normalize_nfl_logs_columns(pd.read_csv("nfl_player_logs.csv")) if (os.path.exists("nfl_player_logs.csv") and os.path.getsize("nfl_player_logs.csv") > 5) else pd.DataFrame()
    odds = pd.read_csv("nfl_live_odds.csv") if (os.path.exists("nfl_live_odds.csv") and os.path.getsize("nfl_live_odds.csv") > 5) else pd.DataFrame()
    return logs, odds

def calculate_nfl_projection(player_name, stat_code, line_val, logs_df, game_total=45.5, spread=0.0, sharp_over_prob=50.0, opp_team="", home_team="", out_set=None):
    if logs_df.empty:
        return None
    cols = {c.upper(): c for c in logs_df.columns}
    p_col = cols.get("PLAYER_NAME") or cols.get("PLAYER")
    if not p_col:
        return None
    p_logs = logs_df[logs_df[p_col].astype(str).str.lower() == player_name.strip().lower()]
    if p_logs.empty:
        return None
    roles = build_active_nfl_depth_chart(logs_df, out_set)
    r_info = roles.get(player_name.strip().lower())
    if not r_info:
        return None
    dvp_map = build_nfl_dvp_multipliers(logs_df)
    return project_nfl_player_stat(p_logs, stat_code, line_val, r_info, game_total, spread, sharp_over_prob, opp_team, home_team, dvp_map)
