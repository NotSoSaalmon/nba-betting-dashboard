import math
import pandas as pd

LOL_STD = {"MAPS_1_2_KILLS": 3.4, "MAPS_1_2_CS": 48.0, "MAPS_1_2_ASSISTS": 5.2}
VAL_STD = {"MAPS_1_2_KILLS": 6.8, "MAPS_1_2_FIRST_BLOODS": 2.1}

def project_lol_prop(player_name, team, opp, stat_code, line_val, team_avg_kill_line=7.5, opp_avg_kill_line=7.5):
    """Projects League of Legends Maps 1-2 Kills, Creeps (CS), and Assists using match pace & carry share."""
    lv = float(line_val)
    if lv <= 0 or stat_code not in LOL_STD:
        return None
    # Close kill-line teams project longer ~34-min late-game series (+4.5% stats); lopsided teams project faster ~28-min stomps (-4.0%)
    gap = abs(float(team_avg_kill_line) - float(opp_avg_kill_line))
    if gap <= 0.8:
        pace_mult, note = 1.045, "🔥 Even Matchup (~34m Late Scaling Pace)"
    elif gap >= 2.2:
        pace_mult, note = 0.960, "⚡ Favored Tempo (~28m Fast Snowball)"
    else:
        pace_mult, note = 1.005, "⚖️ Standard Split Pace (~31m)"

    # Favored team carry bonus on Kills/Assists
    edge_diff = float(team_avg_kill_line) - float(opp_avg_kill_line)
    fav_mult = 1.0 + max(-0.04, min(0.05, edge_diff * 0.02)) if stat_code in ["MAPS_1_2_KILLS", "MAPS_1_2_ASSISTS"] else 1.0

    proj = round(lv * pace_mult * fav_mult, 1)
    diff = proj - lv
    lean = "OVER" if diff >= 0 else "UNDER"
    z = abs(diff) / LOL_STD[stat_code]
    win_prob = min(70.5, max(50.5, round(50.0 + (math.erf(z / math.sqrt(2.0)) * 50.0), 1)))
    return {"Proj": proj, "Lean": lean, "WinProb": win_prob, "Note": note}

def project_valorant_prop(player_name, team, opp, stat_code, line_val, team_avg_kill_line=29.5, opp_avg_kill_line=29.5):
    """Projects Valorant Maps 1-2 Kills and First Bloods using Duelist engagement share & series round length."""
    lv = float(line_val)
    if lv <= 0 or stat_code not in VAL_STD:
        return None
    gap = abs(float(team_avg_kill_line) - float(opp_avg_kill_line))
    if gap <= 1.2:
        pace_mult, note = 1.045, "🔥 Close BO3 (~44 Rds Expected)"
    elif gap >= 3.0:
        pace_mult, note = 0.955, "⚡ Favored Series (~39 Rds)"
    else:
        pace_mult, note = 1.000, "⚖️ Standard BO3 Pace (~41.5 Rds)"

    # High-line players (>= 31.5 Maps 1-2 Kills) are primary Duelists taking 35%+ first engagements
    role_mult = 1.02 if (stat_code == "MAPS_1_2_KILLS" and lv >= 31.5) else 1.0
    if role_mult > 1.0:
        note += " • 🎯 Primary Duelist"

    proj = round(lv * pace_mult * role_mult, 1)
    diff = proj - lv
    lean = "OVER" if diff >= 0 else "UNDER"
    z = abs(diff) / VAL_STD[stat_code]
    win_prob = min(70.5, max(50.5, round(50.0 + (math.erf(z / math.sqrt(2.0)) * 50.0), 1)))
    return {"Proj": proj, "Lean": lean, "WinProb": win_prob, "Note": note}
