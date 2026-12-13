import math
import pandas as pd

NFL_13_STATS = [
    "ANYTIME_TD", "REC_YDS", "RUSH_YDS", "RUSH_ATT", "PASS_ATT",
    "PASS_TDS", "RECEPTIONS", "FANTASY_PP", "FG_MADE", "REC_TARGETS",
    "PASS_COMP", "LONGEST_COMP", "LONGEST_RUSH"
]

STAT_STD = {
    "ANYTIME_TD": 0.45,
    "REC_YDS": 23.5,
    "RUSH_YDS": 24.0,
    "RUSH_ATT": 4.2,
    "PASS_ATT": 6.2,
    "PASS_TDS": 0.85,
    "RECEPTIONS": 1.85,
    "FANTASY_PP": 5.8,
    "FG_MADE": 0.85,
    "REC_TARGETS": 2.3,
    "PASS_COMP": 4.5,
    "LONGEST_COMP": 11.5,
    "LONGEST_RUSH": 8.5,
}

def compute_prizepicks_nfl_fantasy(row):
    """Computes exact PrizePicks NFL Fantasy Score from a game box score row."""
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

def build_active_nfl_depth_chart(logs_df, out_players_set=None):
    """
    Identifies active QB1 (auto-promoting QB2 if QB1 is OUT), WR1, WR2, RB1 (+ split-carry RB2),
    TE1, TE2, and starting K for every NFL team.
    """
    out_set = {x.strip().lower() for x in (out_players_set or set())}
    if logs_df.empty:
        return {}

    # Normalize column names
    cols = {c.upper(): c for c in logs_df.columns}
    p_col = cols.get("PLAYER_NAME") or cols.get("PLAYER")
    t_col = cols.get("TEAM") or cols.get("RECENT_TEAM")
    pos_col = cols.get("POSITION") or cols.get("POS")
    w_col = cols.get("WEEK")
    if not p_col or not t_col:
        return {}

    df = logs_df.copy()
    if w_col:
        df = df.sort_values(by=w_col)

    # Use last 4 team games to determine current depth chart roles
    active_roles = {}  # player_lower -> {"role": "QB1", "team": "KC", "backup_qb_active": bool}

    for tm, tgrp in df.groupby(t_col):
        recent = tgrp.tail(65)
        p_stats = []
        for pname, psub in recent.groupby(p_col):
            pos = str(next(iter(psub[pos_col]))).upper().strip() if pos_col else ""
            p_att = pd.to_numeric(psub.get(cols.get("PASS_ATT", ""), 0), errors="coerce").fillna(0).mean()
            r_att = pd.to_numeric(psub.get(cols.get("RUSH_ATT", ""), 0), errors="coerce").fillna(0).mean()
            tgts = pd.to_numeric(psub.get(cols.get("REC_TARGETS", cols.get("TARGETS", "")), 0), errors="coerce").fillna(0).mean()
            fg_att = pd.to_numeric(psub.get(cols.get("FG_MADE", ""), 0), errors="coerce").fillna(0).mean()
            is_out = pname.strip().lower() in out_set
            p_stats.append({
                "name": pname.strip(), "pos": pos, "p_att": p_att,
                "r_att": r_att, "tgts": tgts, "fg": fg_att, "is_out": is_out
            })

        sdf = pd.DataFrame(p_stats)
        if sdf.empty:
            continue

        # 1. QB1 (with automatic QB2 promotion if QB1 is OUT)
        qbs = sdf[(sdf["pos"] == "QB") | (sdf["p_att"] >= 8.0)].sort_values(by="p_att", ascending=False)
        healthy_qbs = qbs[~qbs["is_out"]]
        backup_qb_active = False
        if not qbs.empty and qbs.iloc[0]["is_out"]:
            backup_qb_active = True
        if not healthy_qbs.empty:
            active_roles[healthy_qbs.iloc[0]["name"].lower()] = {
                "role": "QB1 (Promoted QB2)" if backup_qb_active else "QB1",
                "team": tm,
                "backup_qb_active": backup_qb_active
            }

        # 2. RB1 + Split-Backfield RB2 (if RB2 gets >= 32% of team RB carries)
        rbs = sdf[(sdf["pos"] == "RB") | ((sdf["pos"] != "QB") & (sdf["r_att"] >= 4.0))].sort_values(by="r_att", ascending=False)
        healthy_rbs = rbs[~rbs["is_out"]]
        if not healthy_rbs.empty:
            rb1_carries = max(1.0, float(healthy_rbs.iloc[0]["r_att"]))
            active_roles[healthy_rbs.iloc[0]["name"].lower()] = {"role": "RB1", "team": tm, "backup_qb_active": backup_qb_active}
            if len(healthy_rbs) >= 2:
                rb2_carries = float(healthy_rbs.iloc[1]["r_att"])
                if rb2_carries / (rb1_carries + rb2_carries) >= 0.32:
                    active_roles[healthy_rbs.iloc[1]["name"].lower()] = {"role": "RB2 (Split)", "team": tm, "backup_qb_active": backup_qb_active}

        # 3. WR1 & WR2
        wrs = sdf[sdf["pos"] == "WR"].sort_values(by="tgts", ascending=False)
        healthy_wrs = wrs[~wrs["is_out"]]
        for idx_w, (_, wrow) in enumerate(healthy_wrs.head(2).iterrows()):
            active_roles[wrow["name"].lower()] = {"role": f"WR{idx_w + 1}", "team": tm, "backup_qb_active": backup_qb_active}

        # 4. TE1 & TE2
        tes = sdf[sdf["pos"] == "TE"].sort_values(by="tgts", ascending=False)
        healthy_tes = tes[~tes["is_out"]]
        for idx_t, (_, trow) in enumerate(healthy_tes.head(2).iterrows()):
            active_roles[trow["name"].lower()] = {"role": f"TE{idx_t + 1}", "team": tm, "backup_qb_active": backup_qb_active}

        # 5. Starting Kicker (for FG_MADE)
        ks = sdf[(sdf["pos"] == "K") | (sdf["fg"] > 0)].sort_values(by="fg", ascending=False)
        healthy_ks = ks[~ks["is_out"]]
        if not healthy_ks.empty:
            active_roles[healthy_ks.iloc[0]["name"].lower()] = {"role": "K1", "team": tm, "backup_qb_active": backup_qb_active}

    return active_roles

def project_nfl_player_stat(p_logs, stat_code, line_val, role_info, game_total=45.5, spread=0.0, sharp_over_prob=50.0):
    """
    Projects any of the 13 NFL categories using L4/Season weighted form, Game Script (spread/total),
    and QB2 backup adjustment when starting QB1 is injured.
    """
    if p_logs.empty or stat_code not in NFL_13_STATS:
        return None

    cols = {c.upper(): c for c in p_logs.columns}
    df = p_logs.copy()
    if "FANTASY_PP" not in cols:
        df["FANTASY_PP"] = df.apply(compute_prizepicks_nfl_fantasy, axis=1)
        cols["FANTASY_PP"] = "FANTASY_PP"

    if "ANYTIME_TD" not in cols:
        r_td = pd.to_numeric(df.get(cols.get("RUSH_TDS", ""), 0), errors="coerce").fillna(0)
        c_td = pd.to_numeric(df.get(cols.get("REC_TDS", ""), 0), errors="coerce").fillna(0)
        df["ANYTIME_TD"] = ((r_td + c_td) >= 1).astype(float)
        cols["ANYTIME_TD"] = "ANYTIME_TD"

    scol = cols.get(stat_code)
    if not scol:
        return None

    vals = pd.to_numeric(df[scol], errors="coerce").dropna()
    if len(vals) < 3:
        return None

    season_avg = float(vals.mean())
    l4_avg = float(vals.tail(4).mean())
    base_proj = (l4_avg * 0.58) + (season_avg * 0.42)

    # Game Script & Vegas Total Elasticity
    pace_mult = 1.0 + ((float(game_total or 45.5) - 45.5) * 0.006)
    role_str = role_info.get("role", "")
    script_mult = 1.0
    if "RB" in role_str and stat_code in ["RUSH_YDS", "RUSH_ATT", "LONGEST_RUSH"]:
        # Favored RBs get more clock-killing carries; heavy underdogs lose carries
        script_mult = 1.0 + max(-0.08, min(0.08, (-float(spread or 0.0)) * 0.01))
    elif any(k in role_str for k in ["QB", "WR", "TE"]) and stat_code in ["PASS_ATT", "PASS_COMP", "REC_YDS", "RECEPTIONS", "REC_TARGETS"]:
        # Trailing teams throw more
        script_mult = 1.0 + max(-0.06, min(0.08, float(spread or 0.0) * 0.008))

    # Backup QB Adjustment: if QB2 was promoted due to QB1 injury, pass catchers see ~7% efficiency dip
    qb2_mult = 1.0
    if role_info.get("backup_qb_active") and any(k in role_str for k in ["WR", "TE"]) and stat_code in ["REC_YDS", "ANYTIME_TD", "LONGEST_COMP"]:
        qb2_mult = 0.93

    proj = round(base_proj * pace_mult * script_mult * qb2_mult, 2 if stat_code == "ANYTIME_TD" else 1)

    if stat_code == "ANYTIME_TD":
        # Blend historical TD hit rate (including QB rushing/goal-line TDs) with sharp sportsbook Anytime TD implied probability
        hist_td_pct = min(75.0, max(12.0, proj * 100.0))
        if sharp_over_prob and float(sharp_over_prob) != 50.0:
            td_prob = round((hist_td_pct * 0.55) + (float(sharp_over_prob) * 0.45), 1)
        else:
            td_prob = round(hist_td_pct, 1)
        # Mobile QB goal-line sneak/scramble boost when QB averages >= 4.5 rush attempts/game
        if "QB" in role_str:
            r_att_col = cols.get("RUSH_ATT")
            if r_att_col and pd.to_numeric(df[r_att_col], errors="coerce").fillna(0).mean() >= 4.5:
                td_prob = min(74.0, round(td_prob + 3.5, 1))
        lean = "OVER" if td_prob >= 57.5 else "UNDER"
        win_prob = min(72.0, max(50.5, td_prob if lean == "OVER" else round(100.0 - td_prob, 1)))
    else:
        diff = proj - float(line_val)
        lean = "OVER" if diff > 0 else "UNDER"
        std = STAT_STD.get(stat_code, 10.0)
        z = abs(diff) / std
        win_prob = min(70.5, max(50.5, round(50.0 + (math.erf(z / math.sqrt(2.0)) * 50.0), 1)))

    note_parts = [f"Role: {role_str}"]
    if role_info.get("backup_qb_active"):
        note_parts.append("⚠️ QB2 Starting")
    return {
        "Proj": proj,
        "Lean": lean,
        "WinProb": win_prob,
        "Role": role_str,
        "Note": " | ".join(note_parts)
    }
