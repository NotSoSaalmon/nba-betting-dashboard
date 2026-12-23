import math
from datetime import datetime, timedelta
from backtest_nhl_games import fetch_completed_games, goal_margin_to_prob, fmt_wl

PRIOR_GP = 8.0
LG_G = 3.05
B2B_PEN = 0.32
HCA = 0.14
SIDE_MIN_EDGE = 0.35
TOT_MIN_EDGE = 0.45

def reg(total, gp):
    return (total + PRIOR_GP * LG_G) / (gp + PRIOR_GP)

def run():
    games = fetch_completed_games("2025-10-01")
    def empty():
        return {"gp": 0, "gf": 0.0, "ga": 0.0, "h_gp": 0, "h_gf": 0.0, "h_ga": 0.0, "r_gp": 0, "r_gf": 0.0, "r_ga": 0.0, "last": None}

    stats, cur_season = {}, None
    res = {k: [0, 0] for k in ("ou", "home_pick", "away_pick", "vs_b2b", "ev_15")}

    for gdate, home, away, hs, aws in games:
        season = "2026" if gdate >= "2026-09-01" else "2025"
        if season != cur_season:
            stats, cur_season = {}, season
        th, ta = stats.setdefault(home, empty()), stats.setdefault(away, empty())
        dt = datetime.strptime(gdate, "%Y-%m-%d").date()

        if th["gp"] >= 10 and ta["gp"] >= 10 and th["h_gp"] >= 4 and ta["r_gp"] >= 4:
            h_b2b = th["last"] == (dt - timedelta(days=1))
            a_b2b = ta["last"] == (dt - timedelta(days=1))

            h_gf = 0.55 * reg(th["h_gf"], th["h_gp"]) + 0.45 * reg(th["gf"], th["gp"])
            h_ga = 0.55 * reg(th["h_ga"], th["h_gp"]) + 0.45 * reg(th["ga"], th["gp"])
            a_gf = 0.55 * reg(ta["r_gf"], ta["r_gp"]) + 0.45 * reg(ta["gf"], ta["gp"])
            a_ga = 0.55 * reg(ta["r_ga"], ta["r_gp"]) + 0.45 * reg(ta["ga"], ta["gp"])

            exp_h = ((h_gf * a_ga) / LG_G) + (HCA * 0.5) - (B2B_PEN if h_b2b else 0.0)
            exp_a = ((a_gf * h_ga) / LG_G) - (HCA * 0.5) - (B2B_PEN if a_b2b else 0.0)
            proj_diff = exp_h - exp_a
            raw_tot = exp_h + exp_a

            actual_tot = hs + aws
            if actual_tot != 6 and abs(raw_tot - 6.0) >= TOT_MIN_EDGE:
                won_ou = (actual_tot > 6) if raw_tot > 6.0 else (actual_tot < 6)
                res["ou"][0 if won_ou else 1] += 1

            if abs(proj_diff) >= SIDE_MIN_EDGE:
                home_won = hs > aws
                pick_home = proj_diff > 0
                won_side = home_won if pick_home else (not home_won)
                res["home_pick" if pick_home else "away_pick"][0 if won_side else 1] += 1
                if (pick_home and a_b2b and not h_b2b) or ((not pick_home) and h_b2b and not a_b2b):
                    res["vs_b2b"][0 if won_side else 1] += 1
                mod_h = goal_margin_to_prob(proj_diff)
                ev = (mod_h - 55.0) if pick_home else ((100.0 - mod_h) - 50.0)
                if ev >= 1.5:
                    res["ev_15"][0 if won_side else 1] += 1

        th["gp"] += 1; th["gf"] += hs; th["ga"] += aws; th["h_gp"] += 1; th["h_gf"] += hs; th["h_ga"] += aws; th["last"] = dt
        ta["gp"] += 1; ta["gf"] += aws; ta["ga"] += hs; ta["r_gp"] += 1; ta["r_gf"] += aws; ta["r_ga"] += hs; ta["last"] = dt

    print("\n=== Tuned NHL Walk-Forward Backtest (Regressed Multiplicative Model) ===")
    fmt_wl("Total O/U (vs 6.0, >=0.45g edge)", *res["ou"])
    fmt_wl("Home Team Projected (>=0.35g edge)", *res["home_pick"])
    fmt_wl("Away Team Projected (>=0.35g edge)", *res["away_pick"])
    fmt_wl("Projected Winner vs Opponent on B2B", *res["vs_b2b"])
    fmt_wl("Projected Winner with EV >= 1.5%", *res["ev_15"])

if __name__ == "__main__":
    run()
