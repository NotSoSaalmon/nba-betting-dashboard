import os
import math
import pandas as pd

ACTIVE_MAPS = ["Mirage", "Inferno", "Nuke", "Ancient", "Anubis", "Dust2", "Vertigo", "Train"]

def predict_bo3_veto(team1_id, team2_id, team_maps_df, locked_maps=None):
    """
    Simulates the 7-map BO3 veto from both teams' recent pick/play rates and win rates.
    If locked_maps (e.g., ['Mirage', 'Nuke']) is passed 15 mins before Map 1, assigns 100% weight to those maps!
    """
    if locked_maps and len(locked_maps) >= 2:
        return [(locked_maps[0], 0.50), (locked_maps[1], 0.50)], f"🔒 Confirmed Maps: {locked_maps[0]} & {locked_maps[1]}"

    if team_maps_df.empty:
        return [("Mirage", 0.50), ("Nuke", 0.50)], "Default Pool (Mirage / Nuke)"

    t1 = team_maps_df[team_maps_df["TEAM_ID"] == team1_id].set_index("MAP")
    t2 = team_maps_df[team_maps_df["TEAM_ID"] == team2_id].set_index("MAP")

    map_scores = []
    for mp in ACTIVE_MAPS:
        p1 = float(t1.loc[mp, "PLAY_RATE_PCT"]) if mp in t1.index else 25.0
        p2 = float(t2.loc[mp, "PLAY_RATE_PCT"]) if mp in t2.index else 25.0
        w1 = float(t1.loc[mp, "MAP_WIN_PCT"]) if mp in t1.index else 50.0
        w2 = float(t2.loc[mp, "MAP_WIN_PCT"]) if mp in t2.index else 50.0

        # Identify perma-bans (very low play rate < 12%) vs strong home picks (high play + win rate)
        if p1 < 12.0 or p2 < 12.0:
            veto_score = (p1 + p2) * 0.15
        else:
            t1_pick_strength = (p1 * 0.65) + (w1 * 0.35)
            t2_pick_strength = (p2 * 0.65) + (w2 * 0.35)
            veto_score = max(t1_pick_strength, t2_pick_strength) + (min(p1, p2) * 0.4)

        map_scores.append((mp, veto_score))

    map_scores.sort(key=lambda x: x[1], reverse=True)
    top3 = map_scores[:3]
    total_s = sum(x[1] for x in top3) or 1.0
    # Weight Top 2 most likely maps heavily (Map 1 & Map 2) plus slight decider spillover
    probs = [(mp, round(sc / total_s, 3)) for mp, sc in top3]
    label = " • ".join([f"{mp} ({int(pr * 100)}%)" for mp, pr in probs[:2]])
    return probs, f"🗺️ Likely Veto: {label}"

def calculate_cs2_projection(player_name, team_id, opp_id, stat_type, line, team_maps_df, player_maps_df, locked_maps=None):
    """
    Projects Maps 1-2 Kills or Headshots weighted across the most likely veto maps.
    stat_type: 'MAPS_1_2_KILLS' or 'MAPS_1_2_HS'
    """
    veto_probs, veto_label = predict_bo3_veto(team_id, opp_id, team_maps_df, locked_maps)

    p_sub = player_maps_df[player_maps_df["PLAYER_NAME"].str.lower() == player_name.lower()]
    if p_sub.empty:
        return None

    p_by_map = p_sub.set_index("MAP")
    overall_kpr = float(next(iter(p_sub["OVERALL_KPR"])))
    overall_hs = float(next(iter(p_sub["OVERALL_HS_PCT"])))

    # Average CS2 map length is ~21.5 rounds (43 rounds across Maps 1-2)
    expected_rounds_2maps = 43.0
    weighted_rate = 0.0
    bad_map_notes = []

    for mp, prob in veto_probs:
        if mp in p_by_map.index:
            m_kpr = float(p_by_map.loc[mp, "MAP_KPR"])
            m_hs = float(p_by_map.loc[mp, "MAP_HS_PCT"])
            m_mult = float(p_by_map.loc[mp, "MAP_RATING_MULT"])
        else:
            m_kpr, m_hs, m_mult = overall_kpr, overall_hs, 1.0

        if stat_type == "MAPS_1_2_HS":
            # Headshots per round = KPR * (HS% / 100)
            map_per_round = m_kpr * (m_hs / 100.0)
            base_per_round = overall_kpr * (overall_hs / 100.0)
        else:
            map_per_round = m_kpr
            base_per_round = overall_kpr

        weighted_rate += prob * map_per_round
        if prob >= 0.30 and map_per_round <= base_per_round * 0.88:
            bad_map_notes.append(f"⚠️ Weak on {mp}")

    proj = weighted_rate * expected_rounds_2maps
    diff = proj - line
    lean = "OVER" if diff > 0 else "UNDER"

    # Standard deviation across 2 CS2 maps (~5.8 kills, ~4.2 headshots)
    std_dev = 4.2 if stat_type == "MAPS_1_2_HS" else 5.8
    z_score = abs(diff) / std_dev
    raw_prob = 50.0 + (math.erf(z_score / math.sqrt(2.0)) * 50.0)
    win_prob = min(74.0, max(50.5, round(raw_prob, 1)))

    note = " | ".join(bad_map_notes) if bad_map_notes else "✅ Neutral/Strong Map Pool"
    return {
        "Proj": round(proj, 1),
        "Lean": lean,
        "WinProb": win_prob,
        "Veto": veto_label,
        "MapNote": note
    }
