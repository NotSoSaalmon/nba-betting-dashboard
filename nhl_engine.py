import os, math, pandas as pd
NHL_STD = {"SOG": 1.12, "PTS": 0.48, "GOALS": 0.38, "AST": 0.44, "PPP": 0.36, "SAVES": 5.20}
def load_nhl_context():
    tdf = pd.read_csv("nhl_team_stats.csv") if (os.path.exists("nhl_team_stats.csv") and os.path.getsize("nhl_team_stats.csv") > 5) else pd.DataFrame()
    pdf = pd.read_csv("nhl_player_logs.csv") if (os.path.exists("nhl_player_logs.csv") and os.path.getsize("nhl_player_logs.csv") > 5) else pd.DataFrame()
    t_map = {str(r["TEAM_NAME"]).lower(): r for _, r in tdf.iterrows()} if not tdf.empty else {}
    p_map = {str(r["PLAYER_NAME"]).lower(): r for _, r in pdf.iterrows()} if not pdf.empty else {}
    return t_map, p_map
def project_nhl_prop(player_name, stat_code, line_val, market_line, sharp_over_prob=50.0, game_total=6.0, matchup="", t_map=None, p_map=None):
    lv = float(line_val)
    ml = float(market_line) if market_line is not None else lv
    sh_over = float(sharp_over_prob) if sharp_over_prob is not None else 50.0
    gt = float(game_total) if game_total is not None else 6.0
    if lv <= 0 or stat_code not in NHL_STD:
        return None
    t_map, p_map = (t_map or {}), (p_map or {})
    prow = p_map.get(str(player_name).strip().lower())
    opp_sa_mult, opp_tag, stat_proj, toi_tag, hit_rate_str = 1.0, "", None, "", "-"
    if matchup and "@" in matchup and t_map:
        parts = [x.strip().lower() for x in matchup.split("@")]
        sa_vals = [float(t_map[tm]["SA_GP"]) for tm in parts if tm in t_map]
        if sa_vals and max(sa_vals) >= 32.2:
            opp_sa_mult = min(1.07, 1.0 + ((max(sa_vals) - 30.0) * 0.015))
            opp_tag = f"🎯 High-Shot Pace ({max(sa_vals):.1f} SA/G)"
    if prow is not None:
        toi = float(prow.get("L10_TOI", 0) or 0)
        if toi >= 19.5 and stat_code != "SAVES":
            toi_tag = f"⏱️ {toi:.1f}m TOI (Top Line)"
        if stat_code == "SOG" and float(prow.get("L10_SOG", 0) or 0) > 0:
            stat_proj = ((float(prow["L10_SOG"]) * 0.62) + (float(prow.get("SEA_SOG", prow["L10_SOG"])) * 0.38)) * opp_sa_mult
        elif stat_code == "SAVES" and float(prow.get("L10_SAVES", 0) or 0) > 0:
            stat_proj = ((float(prow["L10_SAVES"]) * 0.60) + (float(prow.get("SEA_SAVES", prow["L10_SAVES"])) * 0.40)) * opp_sa_mult
        elif f"L10_{stat_code}" in prow.index and float(prow.get(f"L10_{stat_code}", 0) or 0) > 0:
            stat_proj = float(prow[f"L10_{stat_code}"]) * opp_sa_mult
    tot_mult = 1.0 + max(-0.04, min(0.05, (gt - 6.0) * 0.035))
    mkt_anchor = ((ml * 0.55) + (lv * 0.45)) * tot_mult
    base_proj = ((stat_proj * 0.55) + (mkt_anchor * 0.45)) if (stat_proj is not None and stat_proj > 0) else mkt_anchor
    proj = round(max(0.1, base_proj + (((sh_over - 50.0) / 50.0) * (NHL_STD[stat_code] * 0.42))), 2)
    diff = proj - lv
    stat_prob = 50.0 + (math.erf((abs(diff) / NHL_STD[stat_code]) / math.sqrt(2.0)) * 50.0)
    stat_over = stat_prob if diff >= 0 else (100.0 - stat_prob)
    emp_over = stat_over
    if prow is not None and f"L10_{stat_code}_LIST" in prow.index:
        vals = [int(x) for x in str(prow.get(f"L10_{stat_code}_LIST", "")).split(",") if x.strip().isdigit()]
        if vals:
            emp_over = (sum(1 for x in vals if x > lv) / len(vals)) * 100.0
            hit_rate_str = f"{sum(1 for x in vals if x > lv) if emp_over >= 50.0 else sum(1 for x in vals if x < lv)}/{len(vals)}"
    model_over = (stat_over * 0.60) + (emp_over * 0.40)
    blended_over = ((sh_over * 0.52) + (model_over * 0.48)) if sh_over != 50.0 else model_over
    lean = "OVER" if blended_over >= 50.0 else "UNDER"
    win_prob = min(72.0, max(50.5, round(blended_over if lean == "OVER" else (100.0 - blended_over), 1)))
    s_side = sh_over if lean == "OVER" else (100.0 - sh_over)
    has_book = 1 if (((ml - lv) if lean == "OVER" else (lv - ml)) >= 0.40 or s_side >= 55.5) else 0
    badge = f"🔥 Book Edge ({ml} | {s_side:.0f}%)" if has_book else "📊 Model Edge"
    env = " • ".join([x for x in [f"🏒 Total {gt}", toi_tag, opp_tag] if x])
    return {"Proj": proj, "Lean": lean, "WinProb": win_prob, "Badge": badge, "Env": env, "HasBook": has_book, "HitRate": hit_rate_str}
