import math
import pandas as pd

ACTIVE_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

def predict_bo3_veto(team1_id, team2_id, team_maps_df, locked_maps=None):
    if locked_maps and len(locked_maps) >= 2:
        return [(locked_maps[0], 0.50), (locked_maps[1], 0.50)], f"🔒 Confirmed Maps: {locked_maps[0]} & {locked_maps[1]}"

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
        return probs, "⚖️ Even 8-Map Pool"
    top2_str = " • ".join([f"{mp} ({int(round(pr * 100))}%)" for mp, pr in probs[:2]])
    return probs, f"🗺️ Top Veto: {top2_str}"

def calculate_cs2_projection(player_name, team_id, opp_id, stat_type, line, team_maps_df, player_maps_df, locked_maps=None, all_odds_df=None):
    veto_probs, veto_label = predict_bo3_veto(team_id, opp_id, team_maps_df, locked_maps)

    p_sub = player_maps_df[player_maps_df["PLAYER_NAME"].str.lower() == player_name.lower()] if not player_maps_df.empty else pd.DataFrame()
    p_by_map = p_sub.set_index("MAP") if not p_sub.empty else pd.DataFrame()

    # Anchor player's baseline KPR & HS% using their cross-stat PrizePicks lines if available (differentiates AWPers vs Riflers & stars vs support)
    overall_kpr = float(next(iter(p_sub["OVERALL_KPR"]))) if not p_sub.empty else 0.68
    overall_hs = float(next(iter(p_sub["OVERALL_HS_PCT"]))) if not p_sub.empty else 48.5

    if all_odds_df is not None and not all_odds_df.empty:
        pl_odds = all_odds_df[all_odds_df["PLAYER_NAME"].str.lower() == player_name.lower()]
        k_rows = pl_odds[pl_odds["STAT"] == "MAPS_1_2_KILLS"]
        hs_rows = pl_odds[pl_odds["STAT"] == "MAPS_1_2_HS"]
        if not k_rows.empty:
            k_line = float(next(iter(k_rows["LINE"])))
            # Regress slightly toward 28.5 mean (85% player skill + 15% regression)
            overall_kpr = ((k_line * 0.85) + (28.5 * 0.15)) / 43.0
        if not hs_rows.empty and not k_rows.empty:
            hs_line = float(next(iter(hs_rows["LINE"])))
            k_line = float(next(iter(k_rows["LINE"])))
            implied_hs = (hs_line / max(15.0, k_line)) * 100.0
            overall_hs = (implied_hs * 0.85) + (48.0 * 0.15)

    expected_rounds_2maps = 43.0
    weighted_rate = 0.0
    bad_map_notes = []

    for mp, prob in veto_probs:
        if not p_by_map.empty and mp in p_by_map.index:
            mult = float(p_by_map.loc[mp, "MAP_RATING_MULT"]) if "MAP_RATING_MULT" in p_by_map.columns else 1.0
        else:
            mult = 1.0

        m_kpr = overall_kpr * mult
        m_hs = overall_hs

        if stat_type == "MAPS_1_2_HS":
            map_per_round = m_kpr * (m_hs / 100.0)
            base_per_round = overall_kpr * (overall_hs / 100.0)
        else:
            map_per_round = m_kpr
            base_per_round = overall_kpr

        weighted_rate += prob * map_per_round
        if prob >= 0.16 and map_per_round <= base_per_round * 0.92:
            bad_map_notes.append(f"⚠️ Weak on {mp}")

    proj = round(weighted_rate * expected_rounds_2maps, 1)
    diff = proj - line
    lean = "OVER" if diff > 0 else "UNDER"

    # Realistic 2-map CS2 standard deviation (prevents artificial 74% ceiling)
    std_dev = 5.4 if stat_type == "MAPS_1_2_HS" else 7.6
    z_score = abs(diff) / std_dev
    raw_prob = 50.0 + (math.erf(z_score / math.sqrt(2.0)) * 50.0)
    win_prob = min(68.5, max(50.5, round(raw_prob, 1)))

    note = " | ".join(bad_map_notes) if bad_map_notes else "✅ Neutral/Strong Map Pool"
    return {
        "Proj": proj,
        "Lean": lean,
        "WinProb": win_prob,
        "Veto": veto_label,
        "MapNote": note
    }
