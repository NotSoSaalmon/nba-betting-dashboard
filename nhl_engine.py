import math
import pandas as pd

NHL_STD = {
    "SOG": 1.45,
    "PTS": 0.72,
    "GOALS": 0.52,
    "AST": 0.62,
    "PPP": 0.45,
    "SAVES": 6.40,
}

def project_nhl_prop(player_name, stat_code, line_val, market_line, sharp_over_prob=50.0, game_total=6.0):
    """Projects NHL player props blending sharp sportsbook no-vig consensus, line discrepancy, and game total."""
    lv = float(line_val)
    ml = float(market_line) if market_line is not None else lv
    sh_over = float(sharp_over_prob) if sharp_over_prob is not None else 50.0
    gt = float(game_total) if game_total is not None else 6.0
    if lv <= 0 or stat_code not in NHL_STD:
        return None

    # Game-total pace adjustment (6.5+ high-event games boost SOG/PTS/SAVES; 5.5 tight games trim slightly)
    tot_mult = 1.0 + max(-0.04, min(0.05, (gt - 6.0) * 0.035))
    # Anchor 55% to sharp Market Line + 45% to PrizePicks Line, scaled by game total
    base_proj = ((ml * 0.55) + (lv * 0.45)) * tot_mult

    # Incorporate sharp sportsbook juice tilt into projection
    juice_shift = ((sh_over - 50.0) / 50.0) * (NHL_STD[stat_code] * 0.48)
    proj = round(max(0.1, base_proj + juice_shift), 2)

    diff = proj - lv
    stat_z = abs(diff) / NHL_STD[stat_code]
    stat_prob = 50.0 + (math.erf(stat_z / math.sqrt(2.0)) * 50.0)
    stat_over = stat_prob if diff >= 0 else (100.0 - stat_prob)

    # Blend 55% Sharp Book No-Vig + 45% Statistical Line/Total Projection
    if sh_over != 50.0:
        blended_over = (sh_over * 0.55) + (stat_over * 0.45)
    else:
        blended_over = stat_over

    lean = "OVER" if blended_over >= 50.0 else "UNDER"
    win_prob = min(71.5, max(50.5, round(blended_over if lean == "OVER" else (100.0 - blended_over), 1)))

    s_side = sh_over if lean == "OVER" else (100.0 - sh_over)
    line_gap = (ml - lv) if lean == "OVER" else (lv - ml)
    has_book = 1 if (line_gap >= 0.45 or s_side >= 55.5) else 0
    badge = f"🔥 Book Edge ({ml} | {s_side:.0f}%)" if has_book else "📊 Model Edge"
    env_tag = f"🏒 Total {gt}" + (" • ⚡ High-Event Pace" if gt >= 6.5 else "")
    return {
        "Proj": proj, "Lean": lean, "WinProb": win_prob,
        "Badge": badge, "Env": env_tag, "HasBook": has_book
    }
