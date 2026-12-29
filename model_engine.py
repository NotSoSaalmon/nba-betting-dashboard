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
