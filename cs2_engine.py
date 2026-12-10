import math
import pandas as pd

ACTIVE_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

def predict_bo3_veto(team1_id, team2_id, team_maps_df, locked_maps=None):
    """
    Evaluates ALL 8 Active Duty CS2 maps using both teams' historical play rates and win rates
    to compute a full probability distribution across the entire map pool.
    """
    if locked_maps and len(locked_maps) >= 2:
        return [(locked_maps[0], 0.50), (locked_maps[1], 0.50)], f"🔒 Confirmed Maps: {locked_maps[0]} & {locked_maps[1]}"

    t1 = team_maps_df[team_maps_df["TEAM_ID"] == team1_id].set_index("MAP") if not team_maps_df.empty else pd.DataFrame()
    t2 = team_maps_df[team_maps_df["TEAM_ID"] == team2_id].set_index("MAP") if not team_maps_df.empty else pd.DataFrame()

    raw_weights = []
    for mp in ACTIVE_MAPS:
        p1 = float(t1.loc[mp, "PLAY_RATE_PCT"]) if (not t1.empty and mp in t1.index) else 25.0
        p2 = float(t2.loc[mp, "PLAY_RATE_PCT"]) if (not t2.empty and mp in t2.index) else 25.0
        w1 = float(t1.loc[mp, "MAP_WIN_PCT"]) if (not t1.empty and mp in t1.index) else 50.0
        w2 = float(t2.loc[mp, "MAP_WIN_PCT"]) if (not t2.empty and mp in t2.index) else 50.0

        # Heavily discount likely perma-bans (<10% play rate), boost strong home picks across all 8 maps
        if p1 == 0.0 and p2 == 0.0:
            score = 5.0
        else:
            t1_pick = (p1 * 0.65) + (w1 * 0.35)
            t2_pick = (p2 * 0.65) + (w2 * 0.35)
            score = max(5.0, max(t1_pick, t2_pick) + (min(p1, p2) * 0.40))
        raw_weights.append((mp, score))

    total_score = sum(s for _, s in raw_weights)
    if total_score <= 0:
        probs = [(mp, 1.0 / len(ACTIVE_MAPS)) for mp in ACTIVE_MAPS]
    else:
        probs = [(mp, round(s / total_score, 4)) for mp, s in raw_weights]

    probs.sort(key=lambda x: x[1], reverse=True)
    if probs[0][1] == probs[-1][1]:
        return probs, "⚖️ Even Pool (No Veto History)"
    top2_str = " • ".join([f"{mp} ({int(round(pr * 100))}%)" for mp, pr in probs[:2]])
    return probs, f"🗺️ Top Veto: {top2_str}" 

def calculate_cs2_projection(player_name, team_id, opp_id, stat_type, line, team_maps_df, player_maps_df, locked_maps=None):
    """
    Projects Maps 1-2 Kills or Headshots weighted across ALL 8 Active Duty maps.
    """
    veto_probs, veto_label = predict_bo3_veto(team_id, opp_id, team_maps_df, locked_maps)

    p_sub = player_maps_df[player_maps_df["PLAYER_NAME"].str.lower() == player_name.lower()]
    if p_sub.empty:
        return None

    p_by_map = p_sub.set_index("MAP")
    overall_kpr = float(next(iter(p_sub["OVERALL_KPR"]))) or 0.68
    overall_hs = float(next(iter(p_sub["OVERALL_HS_PCT"]))) or 48.0

    expected_rounds_2maps = 43.0
    weighted_rate = 0.0
    bad_map_notes = []

    for mp, prob in veto_probs:
        if mp in p_by_map.index:
            m_kpr = float(p_by_map.loc[mp, "MAP_KPR"]) or overall_kpr
            m_hs = float(p_by_map.loc[mp, "MAP_HS_PCT"]) or overall_hs
        else:
            m_kpr, m_hs = overall_kpr, overall_hs

        if stat_type == "MAPS_1_2_HS":
            map_per_round = m_kpr * (m_hs / 100.0)
            base_per_round = overall_kpr * (overall_hs / 100.0)
        else:
            map_per_round = m_kpr
            base_per_round = overall_kpr

        weighted_rate += prob * map_per_round
        if prob >= 0.18 and map_per_round <= base_per_round * 0.90:
            bad_map_notes.append(f"⚠️ Weak on {mp}")

    proj = round(weighted_rate * expected_rounds_2maps, 1)
    diff = proj - line
    lean = "OVER" if diff > 0 else "UNDER"

    std_dev = 4.2 if stat_type == "MAPS_1_2_HS" else 5.8
    z_score = abs(diff) / std_dev
    raw_prob = 50.0 + (math.erf(z_score / math.sqrt(2.0)) * 50.0)
    win_prob = min(74.0, max(50.5, round(raw_prob, 1)))

    note = " | ".join(bad_map_notes) if bad_map_notes else "✅ Strong/Neutral Map Pool"
    return {
        "Proj": proj,
        "Lean": lean,
        "WinProb": win_prob,
        "Veto": veto_label,
        "MapNote": note
    }
