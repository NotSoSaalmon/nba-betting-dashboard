import math, requests, pandas as pd
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

B2B_GOAL_PEN = 0.28
BENCHMARK_TOTAL = 6.0

def goal_margin_to_prob(diff, sigma=1.95):
    return (0.5 * (1.0 + math.erf(diff / (sigma * math.sqrt(2.0))))) * 100.0

def fetch_completed_games(start_str="2025-10-01"):
    tz = ZoneInfo("America/Chicago")
    end_dt = datetime.now(tz).date()
    cur = datetime.strptime(start_str, "%Y-%m-%d").date()
    s = chr(47)
    base = "https:" + s + s + ".".join(["api-web", "nhle", "com"]) + s + "v1" + s + "schedule"
    seen, games = set(), []
    while cur <= end_dt:
        d_str = cur.strftime("%Y-%m-%d")
        try:
            r = requests.get(f"{base}/{d_str}", timeout=12)
            if r.status_code == 200:
                for day in r.json().get("gameWeek", []):
                    gdate = day.get("date", "")
                    if not gdate or gdate < start_str or gdate > end_dt.strftime("%Y-%m-%d"):
                        continue
                    for g in day.get("games", []):
                        gid = g.get("id")
                        if gid in seen or g.get("gameType") != 2 or g.get("gameState") not in ("OFF", "FINAL"):
                            continue
                        ht, at = g.get("homeTeam") or {}, g.get("awayTeam") or {}
                        hs, aws = ht.get("score"), at.get("score")
                        ha, aa = str(ht.get("abbrev", "")).strip(), str(at.get("abbrev", "")).strip()
                        if not (ha and aa and hs is not None and aws is not None):
                            continue
                        seen.add(gid)
                        games.append((gdate, ha, aa, int(hs), int(aws)))
        except Exception:
            pass
        cur += timedelta(days=7)
    games.sort(key=lambda x: x[0])
    return games

def fmt_wl(label, wins, losses):
    tot = wins + losses
    pct = (wins / tot * 100.0) if tot else 0.0
    print(f"  {label:<44s}: {wins:4d}W - {losses:4d}L ({pct:5.1f}% | {tot} games)")

def run():
    print("Pulling completed NHL regular-season games (2025-10-01 -> today)...")
    games = fetch_completed_games("2025-10-01")
    print(f"Loaded {len(games)} completed games. Running leak-free walk-forward model...")

    # Point-in-time stats per team (reset each season on Oct 1)
    def empty_tm():
        return {"gp": 0, "gf": 0.0, "ga": 0.0, "h_gp": 0, "h_gf": 0.0, "h_ga": 0.0, "h_pts": 0.0, "r_gp": 0, "r_gf": 0.0, "r_ga": 0.0, "r_pts": 0.0, "last": None}

    stats, cur_season = {}, None
    res = {k: [0, 0] for k in ("ou", "home_pick", "away_pick", "vs_b2b", "ev_15")}

    for gdate, home, away, hs, aws in games:
        season = "2026" if gdate >= "2026-09-01" else "2025"
        if season != cur_season:
            stats, cur_season = {}, season
        th = stats.setdefault(home, empty_tm())
        ta = stats.setdefault(away, empty_tm())

        if th["gp"] >= 8 and ta["gp"] >= 8 and th["h_gp"] >= 3 and ta["r_gp"] >= 3:
            dt = datetime.strptime(gdate, "%Y-%m-%d").date()
            h_b2b = th["last"] == (dt - timedelta(days=1))
            a_b2b = ta["last"] == (dt - timedelta(days=1))

            h_gf_u = (th["h_gf"] / th["h_gp"]) * 0.60 + (th["gf"] / th["gp"]) * 0.40
            h_ga_u = (th["h_ga"] / th["h_gp"]) * 0.60 + (th["ga"] / th["gp"]) * 0.40
            a_gf_u = (ta["r_gf"] / ta["r_gp"]) * 0.60 + (ta["gf"] / ta["gp"]) * 0.40
            a_ga_u = (ta["r_ga"] / ta["r_gp"]) * 0.60 + (ta["ga"] / ta["gp"]) * 0.40
            rec_edge = ((th["h_pts"] / (th["h_gp"] * 2.0)) - (ta["r_pts"] / (ta["r_gp"] * 2.0))) * 0.45

            exp_h = max(1.2, (h_gf_u + a_ga_u - 3.05) + (rec_edge * 0.5) - (B2B_GOAL_PEN if h_b2b else 0.0))
            exp_a = max(1.2, (a_gf_u + h_ga_u - 3.05) - (rec_edge * 0.5) - (B2B_GOAL_PEN if a_b2b else 0.0))
            proj_diff = exp_h - exp_a
            raw_tot = exp_h + exp_a + (0.18 if (h_b2b or a_b2b) else 0.0)

            actual_tot = hs + aws
            if actual_tot != BENCHMARK_TOTAL and abs(raw_tot - BENCHMARK_TOTAL) >= 0.25:
                won_ou = (actual_tot > BENCHMARK_TOTAL) if raw_tot > BENCHMARK_TOTAL else (actual_tot < BENCHMARK_TOTAL)
                res["ou"][0 if won_ou else 1] += 1

            home_won = hs > aws
            pick_home = proj_diff >= 0.0
            won_side = home_won if pick_home else (not home_won)
            res["home_pick" if pick_home else "away_pick"][0 if won_side else 1] += 1

            if (pick_home and a_b2b and not h_b2b) or ((not pick_home) and h_b2b and not a_b2b):
                res["vs_b2b"][0 if won_side else 1] += 1

            mod_h = goal_margin_to_prob(proj_diff)
            ev = (mod_h - 53.5) if pick_home else ((100.0 - mod_h) - 46.5)
            if ev >= 1.5:
                res["ev_15"][0 if won_side else 1] += 1

        # Update point-in-time records after grading
        dt = datetime.strptime(gdate, "%Y-%m-%d").date()
        th["gp"] += 1; th["gf"] += hs; th["ga"] += aws; th["h_gp"] += 1; th["h_gf"] += hs; th["h_ga"] += aws
        th["h_pts"] += 2.0 if hs > aws else (1.0 if abs(hs - aws) == 1 else 0.0)
        th["last"] = dt
        ta["gp"] += 1; ta["gf"] += aws; ta["ga"] += hs; ta["r_gp"] += 1; ta["r_gf"] += aws; ta["r_ga"] += hs
        ta["r_pts"] += 2.0 if aws > hs else (1.0 if abs(hs - aws) == 1 else 0.0)
        ta["last"] = dt

    print("\n=== NHL Walk-Forward Backtest (2025-26 Opener -> 2026-12-22) ===")
    fmt_wl("Total O/U (vs 6.0, >=0.25g edge)", *res["ou"])
    fmt_wl("Home Team Projected to Win", *res["home_pick"])
    fmt_wl("Away Team Projected to Win", *res["away_pick"])
    fmt_wl("Projected Winner vs Opponent on B2B", *res["vs_b2b"])
    fmt_wl("Projected Winner with EV >= 1.5%", *res["ev_15"])

if __name__ == "__main__":
    run()
