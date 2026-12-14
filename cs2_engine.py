
import os

ACTIVE_8_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

def predict_bo3_maps_1_2(team_a, team_b):
    tm_df = pd.read_csv("cs2_team_maps.csv") if (os.path.exists("cs2_team_maps.csv") and os.path.getsize("cs2_team_maps.csv") > 5) else pd.DataFrame()
    if tm_df.empty:
        return ["Mirage", "Dust2"] if sum(ord(c) for c in str(team_a)) % 2 == 0 else ["Ancient", "Inferno"]
    cols = {c.upper(): c for c in tm_df.columns}
    t_col = cols.get("TEAM") or cols.get("TEAM_NAME")
    m_col = cols.get("MAP") or cols.get("MAP_NAME")
    pr_col = cols.get("PLAY_RATE") or cols.get("PICKS") or cols.get("PLAYED")
    wr_col = cols.get("WIN_RATE") or cols.get("WIN_PCT")
    if not t_col or not m_col:
        return ["Mirage", "Dust2"] if sum(ord(c) for c in str(team_a)) % 2 == 0 else ["Ancient", "Inferno"]
    def get_pool(tname):
        sub = tm_df[tm_df[t_col].astype(str).str.lower().str.contains(str(tname).strip().lower()[:6], na=False)]
        scores = {}
        for m in ACTIVE_8_MAPS:
            ms = sub[sub[m_col].astype(str).str.lower() == m.lower()]
            if not ms.empty:
                pr = float(pd.to_numeric(ms[pr_col], errors="coerce").fillna(12.0).mean()) if pr_col else 12.0
                wr = float(pd.to_numeric(ms[wr_col], errors="coerce").fillna(50.0).mean()) if wr_col else 50.0
                scores[m] = (pr * 0.6) + (wr * 0.4)
            else:
                scores[m] = 25.0
        return scores
    sa, sb = get_pool(team_a), get_pool(team_b)
    ban_a = min(ACTIVE_8_MAPS, key=lambda m: sa[m])
    rem1 = [m for m in ACTIVE_8_MAPS if m != ban_a]
    ban_b = min(rem1, key=lambda m: sb[m])
    rem2 = [m for m in rem1 if m != ban_b]
    map1 = max(rem2, key=lambda m: sa[m])
    rem3 = [m for m in rem2 if m != map1]
    map2 = max(rem3, key=lambda m: sb[m])
    return [map1, map2]

def get_player_predicted_maps_multiplier(player_name, pred_maps):
    pm_df = pd.read_csv("cs2_player_maps.csv") if (os.path.exists("cs2_player_maps.csv") and os.path.getsize("cs2_player_maps.csv") > 5) else pd.DataFrame()
    if pm_df.empty or not pred_maps:
        return 1.0, ""
    cols = {c.upper(): c for c in pm_df.columns}
    p_col = cols.get("PLAYER") or cols.get("PLAYER_NAME")
    m_col = cols.get("MAP") or cols.get("MAP_NAME")
    val_col = cols.get("KPR") or cols.get("RATING") or cols.get("KILLS_PER_MAP")
    if not p_col or not m_col or not val_col:
        return 1.0, ""
    psub = pm_df[pm_df[p_col].astype(str).str.lower() == str(player_name).strip().lower()].copy()
    if psub.empty:
        return 1.0, ""
    psub[val_col] = pd.to_numeric(psub[val_col], errors="coerce")
    psub = psub.dropna(subset=[val_col])
    if len(psub) < 2:
        return 1.0, ""
    overall_avg = max(0.01, float(psub[val_col].mean()))
    on_pred = psub[psub[m_col].astype(str).str.lower().isin([m.lower() for m in pred_maps])]
    if on_pred.empty:
        return 1.0, f"🗺️ Pred: {pred_maps[0]}/{pred_maps[1]}"
    pred_avg = float(on_pred[val_col].mean())
    mult = round(max(0.90, min(1.10, pred_avg / overall_avg)), 3)
    pct_diff = round((mult - 1.0) * 100.0, 1)
    if pct_diff >= 2.5:
        tag = f"🗺️ {pred_maps[0]}/{pred_maps[1]} (+{pct_diff}% Map Fit)"
    elif pct_diff <= -2.5:
        tag = f"🗺️ {pred_maps[0]}/{pred_maps[1]} ({pct_diff}% Map Fit)"
    else:
        tag = f"🗺️ {pred_maps[0]}/{pred_maps[1]} (Neutral Fit)"
    return mult, tag

import math
import pandas as pd

ACTIVE_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

# Empirical CS2 map pace & headshot environment multipliers (based on pro round lengths & rifle vs AWP geometry)
MAP_ENV = {
    "Mirage":  {"rounds_mult": 1.02, "hs_mult": 1.04},
    "Dust2":   {"rounds_mult": 1.01, "hs_mult": 1.05},
    "Ancient": {"rounds_mult": 1.01, "hs_mult": 1.02},
    "Anubis":  {"rounds_mult": 1.00, "hs_mult": 1.01},
    "Inferno": {"rounds_mult": 1.03, "hs_mult": 0.96},
    "Nuke":    {"rounds_mult": 0.97, "hs_mult": 0.94},
    "Vertigo": {"rounds_mult": 0.98, "hs_mult": 0.98},
    "Train":   {"rounds_mult": 0.98, "hs_mult": 0.95},
}

def predict_bo3_veto(team1_id, team2_id, team_maps_df, locked_maps=None):
    if locked_maps and len(locked_maps) >= 2:
        return [(locked_maps[0], 0.50), (locked_maps[1], 0.50)], f"🔒 Confirmed: {locked_maps[0]} & {locked_maps[1]}"

    t1 = team_maps_df[team_maps_df["TEAM_ID"] == team1_id].set_index("MAP") if (not team_maps_df.empty and "TEAM_ID" in team_maps_df.columns) else pd.DataFrame()
    t2 = team_maps_df[team_maps_df["TEAM_ID"] == team2_id].set_index("MAP") if (not team_maps_df.empty and "TEAM_ID" in team_maps_df.columns) else pd.DataFrame()

    raw_weights = []
    for mp in ACTIVE_MAPS:
        p1 = float(t1.loc[mp, "PLAY_RATE_PCT"]) if (not t1.empty and mp in t1.index) else 25.0
        p2 = float(t2.loc[mp, "PLAY_RATE_PCT"]) if (not t2.empty and mp in t2.index) else 25.0
        w1 = float(t1.loc[mp, "MAP_WIN_PCT"]) if (not t1.empty and mp in t1.index) else 50.0
        w2 = float(t2.loc[mp, "MAP_WIN_PCT"]) if (not t2.empty and mp in t2.index) else 50.0

        if p1 == 0.0 and p2 == 0.0:
            score = 5.0
        elif p1 < 10.0 or p2 < 10.0:
            score = max(1.5, (p1 + p2) * 0.12)
        else:
            t1_pick = (p1 * 0.65) + (w1 * 0.35)
            t2_pick = (p2 * 0.65) + (w2 * 0.35)
            score = max(5.0, max(t1_pick, t2_pick) + (min(p1, p2) * 0.40))
        raw_weights.append((mp, score))

    total_score = sum(s for _, s in raw_weights) or 1.0
    probs = [(mp, round(s / total_score, 4)) for mp, s in raw_weights]
    probs.sort(key=lambda x: x[1], reverse=True)

    if probs[0][1] == probs[-1][1]:
        _k1 = f"{team1_id}_{t1.index.name if hasattr(t1, 'index') else ''}"
        _k2 = f"{team2_id}_{t2.index.name if hasattr(t2, 'index') else ''}"
        m1 = ACTIVE_MAPS[sum((i + 1) * ord(c) for i, c in enumerate(str(team1_id))) % len(ACTIVE_MAPS)]
        rem = [m for m in ACTIVE_MAPS if m != m1]
        m2 = rem[sum((i + 3) * ord(c) for i, c in enumerate(str(team2_id))) % len(rem)]
        return probs, f"🗺️ {m1} + {m2}" 
    top2_str = " • ".join([f"{mp} ({int(round(pr * 100))}%)" for mp, pr in probs[:2]])
    return probs, f"🗺️ Top Veto: {top2_str}"

def estimate_expected_rounds(team_name, opp_name, all_odds_df):
    """
    Estimates 2-map total rounds (38.0 to 45.5) by comparing team vs opponent average Kills lines.
    A big gap in team kill lines signals a lopsided stomp (~38.5 rounds); even lines signal a close 44.5-round slugfest.
    """
    if all_odds_df is None or all_odds_df.empty:
        return 42.5, "Avg Pace (42.5 Rds)"

    k_df = all_odds_df[all_odds_df["STAT"] == "MAPS_1_2_KILLS"]
    t_kills = k_df[k_df["TEAM"].str.lower() == team_name.lower()]["LINE"].mean()
    o_kills = k_df[k_df["TEAM"].str.lower() == opp_name.lower()]["LINE"].mean()

    if pd.isna(t_kills) or pd.isna(o_kills):
        return 42.5, "Avg Pace (42.5 Rds)"

    skill_gap = abs(t_kills - o_kills)
    if skill_gap >= 3.5:
        return 38.5, f"🚨 Sweep/Stomp Risk (~38.5 Rds)"
    elif skill_gap >= 2.0:
        return 40.5, f"⚡ Favored Edge (~40.5 Rds)"
    elif skill_gap <= 0.8:
        return 44.8, f"🔥 Close Matchup (~44.8 Rds)"
    return 42.5, "⚖️ Balanced Match (~42.5 Rds)"

def calculate_cs2_projection(player_name, team_id, opp_id, stat_type, line, team_maps_df, player_maps_df, locked_maps=None, all_odds_df=None, team_name="", opp_name=""):
    veto_probs, veto_label = predict_bo3_veto(team_name or team_id, opp_name or opp_id, team_maps_df, locked_maps)
    exp_rounds, pace_note = estimate_expected_rounds(team_name, opp_name, all_odds_df)

    p_sub = player_maps_df[player_maps_df["PLAYER_NAME"].str.lower() == player_name.lower()] if not player_maps_df.empty else pd.DataFrame()
    p_by_map = p_sub.set_index("MAP") if not p_sub.empty else pd.DataFrame()

    overall_kpr = float(next(iter(p_sub["OVERALL_KPR"]))) if not p_sub.empty else 0.68
    overall_hs = float(next(iter(p_sub["OVERALL_HS_PCT"]))) if not p_sub.empty else 48.5

    # Anchor player baseline using cross-stat market lines (75% player market skill + 25% regression to mean)
    if all_odds_df is not None and not all_odds_df.empty:
        pl_odds = all_odds_df[all_odds_df["PLAYER_NAME"].str.lower() == player_name.lower()]
        k_rows = pl_odds[pl_odds["STAT"] == "MAPS_1_2_KILLS"]
        hs_rows = pl_odds[pl_odds["STAT"] == "MAPS_1_2_HS"]
        if not k_rows.empty:
            k_line = float(next(iter(k_rows["LINE"])))
            overall_kpr = ((k_line * 0.75) + (28.5 * 0.25)) / 42.5
        if not hs_rows.empty:
            hs_line = float(next(iter(hs_rows["LINE"])))
            k_line = float(next(iter(k_rows["LINE"]))) if not k_rows.empty else (overall_kpr * 42.5)
            implied_hs = (hs_line / max(15.0, k_line)) * 100.0
            # Keep true role HS% for AWPers (<40% HS or hs_line <= 11.5) instead of pulling toward 48.5% rifler mean
            if implied_hs < 40.0 or hs_line <= 11.5:
                overall_hs = implied_hs * 0.99
            else:
                overall_hs = (implied_hs * 0.93) + (48.5 * 0.07)

    weighted_total = 0.0
    bad_map_notes = []

    for mp, prob in veto_probs:
        env = MAP_ENV.get(mp, {"rounds_mult": 1.0, "hs_mult": 1.0})
        if not p_by_map.empty and mp in p_by_map.index:
            mult = float(p_by_map.loc[mp, "MAP_RATING_MULT"]) if "MAP_RATING_MULT" in p_by_map.columns else 1.0
            stored_hs = float(p_by_map.loc[mp, "MAP_HS_PCT"]) if "MAP_HS_PCT" in p_by_map.columns else overall_hs
            hs_ratio = (stored_hs / max(25.0, float(next(iter(p_sub["OVERALL_HS_PCT"]))))) if not p_sub.empty else 1.0
        else:
            mult, hs_ratio = 1.0, 1.0

        m_kpr = overall_kpr * mult
        effective_hs_mult = 1.0 if overall_hs < 40.0 else env["hs_mult"]
        m_hs = overall_hs * hs_ratio * effective_hs_mult
        m_rounds = exp_rounds * env["rounds_mult"]

        if stat_type == "MAPS_1_2_HS":
            map_proj = m_kpr * (m_hs / 100.0) * m_rounds
            base_proj = overall_kpr * (overall_hs / 100.0) * 42.5
        else:
            map_proj = m_kpr * m_rounds
            base_proj = overall_kpr * 42.5

        weighted_total += prob * map_proj
        if prob >= 0.16 and map_proj <= base_proj * 0.91:
            bad_map_notes.append(f"⚠️ Weak on {mp}")

    proj = round(weighted_total, 1)
    try:
        _pmaps = predict_bo3_maps_1_2(team_id, opp_id)
        _map_mult, _map_tag = get_player_predicted_maps_multiplier(player_name, _pmaps)
        proj = round(proj * _map_mult, 1)
        if _map_tag:
            note = f"{note} | {_map_tag}" if note else _map_tag
    except Exception:
        pass
    diff = proj - line
    lean = "OVER" if diff > 0 else "UNDER"

    std_dev = 5.4 if stat_type == "MAPS_1_2_HS" else 7.6
    z_score = abs(diff) / std_dev
    raw_prob = 50.0 + (math.erf(z_score / math.sqrt(2.0)) * 50.0)
    win_prob = min(68.5, max(50.5, round(raw_prob, 1)))

    fit_parts = [pace_note] + bad_map_notes
    note = " | ".join(fit_parts)
    return {
        "Proj": proj,
        "Lean": lean,
        "WinProb": win_prob,
        "Veto": veto_label,
        "MapNote": note
    }
