import os
import json
import pandas as pd
from datetime import datetime
from model_engine import load_all_data, calculate_projection, team_abbr_map

BASE = "/Users/rasheedwhiters/nba_project/"
SLIP_FILE = f"{BASE}slip_history.csv"
STAKE = 25.0

def calc_flex_payout(hits, total_active, stake=25.0):
    if total_active == 6:
        mult = {6: 25.0, 5: 2.0, 4: 0.4}.get(hits, 0.0)
    elif total_active == 5:
        mult = {5: 10.0, 4: 2.0, 3: 0.4}.get(hits, 0.0)
    elif total_active == 4:
        mult = {4: 5.0, 3: 1.5}.get(hits, 0.0)
    elif total_active == 3:
        mult = {3: 2.25, 2: 1.25}.get(hits, 0.0)
    elif total_active == 2:
        mult = {2: 3.0}.get(hits, 0.0)
    else:
        mult = 1.0 if hits == 1 else 0.0
    payout = round(stake * mult, 2)
    return payout, round(payout - stake, 2)

all_players_df, teams_df, shot_df, track_df, dvp_table, inj_df = load_all_data(BASE)
out_players_set = set(inj_df["PLAYER_NAME"].tolist())

if os.path.exists(SLIP_FILE):
    slips_df = pd.read_csv(SLIP_FILE)
else:
    slips_df = pd.DataFrame(columns=[
        "Date", "Slip #", "Stake", "Picks Summary", "Legs JSON",
        "Record", "Payout", "Net Profit", "Status"
    ])

# 1. Grade any PENDING slips against completed box scores
if not slips_df.empty:
    for idx, row in slips_df[slips_df["Status"] == "PENDING"].iterrows():
        legs = json.loads(row["Legs JSON"])
        wins, losses, pushes, unplayed = 0, 0, 0, 0
        for leg in legs:
            p_logs = all_players_df[
                (all_players_df["PLAYER_NAME"] == leg["Player"]) &
                (all_players_df["GAME_DATE"].dt.strftime("%Y-%m-%d") >= row["Date"])
            ]
            if p_logs.empty:
                unplayed += 1
                continue
            g_row = p_logs.sort_values(by="GAME_DATE", ascending=True).head(1).squeeze()
            actual = float(g_row[leg["Stat"]])
            line = float(leg["Line"])
            if actual == line:
                pushes += 1
            elif (leg["Pick"] == "OVER" and actual > line) or (leg["Pick"] == "UNDER" and actual < line):
                wins += 1
            else:
                losses += 1

        if unplayed == 0:
            active_legs = wins + losses
            payout, net = calc_flex_payout(wins, active_legs, float(row["Stake"]))
            slips_df.at[idx, "Record"] = f"{wins}W-{losses}L" + (f"-{pushes}P" if pushes else "")
            slips_df.at[idx, "Payout"] = payout
            slips_df.at[idx, "Net Profit"] = net
            slips_df.at[idx, "Status"] = "GRADED"

# 2. Generate & log today's 3x $25 6-Man Flex slips (if not already logged for today's slate)
if os.path.exists(f"{BASE}live_odds.csv"):
    odds_df = pd.read_csv(f"{BASE}live_odds.csv")
    if not odds_df.empty:
        slate_date = next(iter(odds_df["FETCH_DATE"])) if "FETCH_DATE" in odds_df.columns else datetime.now().strftime("%Y-%m-%d")
        if slate_date not in slips_df["Date"].values:
            if "RA" not in odds_df["STAT"].values:
                r_df = odds_df[odds_df["STAT"] == "REB"]
                a_df = odds_df[odds_df["STAT"] == "AST"]
                m_ra = pd.merge(r_df, a_df, on=["PLAYER_NAME", "HOME_TEAM", "AWAY_TEAM"], suffixes=("_r", "_a"))
                syn = [{"FETCH_DATE": slate_date, "PLAYER_NAME": r["PLAYER_NAME"], "STAT": "RA", "LINE": r["LINE_r"] + r["LINE_a"], "BOOK": r["BOOK_r"], "HOME_TEAM": r["HOME_TEAM"], "AWAY_TEAM": r["AWAY_TEAM"], "GAME_TOTAL": r.get("GAME_TOTAL_r", 226.0), "SPREAD": r.get("SPREAD_r", 0.0), "MARKET_LINE": r.get("MARKET_LINE_r", r["LINE_r"]) + r.get("MARKET_LINE_a", r["LINE_a"])} for _, r in m_ra.iterrows()]
                if syn:
                    odds_df = pd.concat([odds_df, pd.DataFrame(syn)], ignore_index=True)

            w_map, wr_map = {}, {}
            if os.path.exists(f"{BASE}model_weights.json"):
                with open(f"{BASE}model_weights.json", "r") as wf:
                    wd = json.load(wf)
                    w_map, wr_map = wd, wd.get("win_rates", {})

            raw_candidates = []
            for _, row in odds_df.iterrows():
                p_name = row["PLAYER_NAME"]
                if p_name in out_players_set:
                    continue
                stat, line = row["STAT"], row["LINE"]
                p_df = all_players_df[all_players_df["PLAYER_NAME"] == p_name]
                if len(p_df) < 5:
                    continue
                t_abbr = next(iter(p_df["TEAM_ABBREVIATION"]))
                t_full = team_abbr_map.get(t_abbr, "")
                is_home = (t_full == row["HOME_TEAM"])
                opp = row["AWAY_TEAM"] if is_home else row["HOME_TEAM"]

                proj, lean, win_prob, pct_edge, is_b2b, proj_min, p_pos, dvp_label, fit_label, usage_note = calculate_projection(
                    p_df, all_players_df, p_name, stat, opp, line, teams_df, shot_df, track_df, dvp_table,
                    out_players_set=out_players_set, is_home=is_home,
                    game_total=row.get("GAME_TOTAL", 226.0), spread=row.get("SPREAD", 0.0),
                    market_line=row.get("MARKET_LINE", None)
                )
                if all(c in p_df.columns for c in ["PTS", "REB", "AST"]):
                    p_df = p_df.copy()
                    p_df["PA"] = p_df["PTS"] + p_df["AST"]
                    p_df["PR"] = p_df["PTS"] + p_df["REB"]
                    p_df["RA"] = p_df["REB"] + p_df["AST"]
                    p_df["PRA"] = p_df["PTS"] + p_df["REB"] + p_df["AST"]
                raw_candidates.append({
                    "Player": p_name, "Team": t_abbr, "Stat": stat, "Pick": lean, "Line": line,
                    "WinProb": win_prob, "DvP": dvp_label, "Usage": usage_note, "HitPct": ((p_df[p_df['MIN'] >= 15].head(10)[stat] > line).mean() if lean == 'OVER' else (p_df[p_df['MIN'] >= 15].head(10)[stat] < line).mean())
                })

            def build_st_pool(min_cat_wr, min_prob, min_hit_ratio):
                pool = []
                for rc in raw_candidates:
                    cat_key = f"{rc['Stat']}_{rc['Pick']}"
                    cat_wr = wr_map.get(cat_key, 56.0)
                    cat_mult = w_map.get(cat_key, 1.0)
                    is_promo = "PROMO" in str(rc["Usage"])
                    if not is_promo and (cat_wr < min_cat_wr or rc["WinProb"] < min_prob or rc["HitPct"] < min_hit_ratio):
                        continue
                    dvp_str = str(rc["DvP"])
                    if (rc["Pick"] == "OVER" and "Soft" in dvp_str) or (rc["Pick"] == "UNDER" and "Tough" in dvp_str):
                        dvp_bonus = 4.0
                    elif "Neutral" in dvp_str:
                        dvp_bonus = 0.0
                    else:
                        dvp_bonus = -3.0
                    hist_bonus = (cat_wr - 54.2) * 1.25
                    slip_score = (rc["WinProb"] * cat_mult) + hist_bonus + dvp_bonus
                    pool.append({
                        "Player": rc["Player"], "Team": rc.get("Team", ""), "Stat": rc["Stat"], "Pick": rc["Pick"], "Line": rc["Line"], "_score": slip_score
                    })
                pool.sort(key=lambda x: x["_score"], reverse=True)
                return pool

            scored_pool = build_st_pool(62.0, 59.0, 0.70)
            used_fallback = False
            if len(scored_pool) < 6:
                scored_pool = build_st_pool(60.0, 58.0, 0.60)
                used_fallback = True

            if len(scored_pool) >= 16 and not used_fallback:
                target_slips = 3
            elif len(scored_pool) >= 11 and not used_fallback:
                target_slips = 2
            elif len(scored_pool) >= 6:
                target_slips = 1
            else:
                target_slips = 0

            new_slips = []
            if target_slips >= 1:
                prop_uses = {}
                player_uses = {}
                for s_num in range(1, target_slips + 1):
                    cur, p_set, teams_over = [], set(), set()
                    for rank_idx, cand in enumerate(scored_pool):
                        if len(cur) == 6:
                            break
                        p_name = cand["Player"]
                        t_code = cand.get("Team", "")
                        pid = f"{p_name}_{cand['Stat']}_{cand['Pick']}"
                        if p_name in p_set:
                            continue
                        if cand["Pick"] == "OVER" and t_code and t_code in teams_over:
                            continue
                        max_u = 2 if (target_slips >= 2 and rank_idx < 2) else 1
                        if prop_uses.get(pid, 0) >= max_u:
                            continue
                        if max_u == 1 and player_uses.get(p_name, 0) >= 1:
                            continue
                        cur.append({"Player": p_name, "Stat": cand["Stat"], "Pick": cand["Pick"], "Line": cand["Line"]})
                        p_set.add(p_name)
                        if cand["Pick"] == "OVER" and t_code:
                            teams_over.add(t_code)
                        prop_uses[pid] = prop_uses.get(pid, 0) + 1
                        player_uses[p_name] = player_uses.get(p_name, 0) + 1
                    if len(cur) == 6:
                        summary = " | ".join([f"{x['Player']} {x['Pick'][0]} {x['Line']} {x['Stat']}" for x in cur])
                        new_slips.append({
                            "Date": slate_date, "Slip #": f"Slip #{s_num} (6-Flex)", "Stake": STAKE,
                            "Picks Summary": summary, "Legs JSON": json.dumps(cur),
                            "Record": "PENDING", "Payout": 0.0, "Net Profit": 0.0, "Status": "PENDING"
                        })
            elif len(scored_pool) >= 2:
                if len(scored_pool) == 5:
                    n_legs, fmt_tag = 5, "5-Flex"
                elif len(scored_pool) == 4:
                    n_legs, fmt_tag = 4, "4-Power"
                else:
                    n_legs, fmt_tag = 2, "2-Power"
                cur = [{"Player": x["Player"], "Stat": x["Stat"], "Pick": x["Pick"], "Line": x["Line"]} for x in scored_pool[:n_legs]]
                summary = " | ".join([f"{x['Player']} {x['Pick'][0]} {x['Line']} {x['Stat']}" for x in cur])
                new_slips.append({
                    "Date": slate_date, "Slip #": f"Slip #1 ({fmt_tag})", "Stake": STAKE,
                    "Picks Summary": summary, "Legs JSON": json.dumps(cur),
                    "Record": "PENDING", "Payout": 0.0, "Net Profit": 0.0, "Status": "PENDING"
                })

            if new_slips:
                slips_df = pd.concat([pd.DataFrame(new_slips), slips_df], ignore_index=True)

slips_df.to_csv(SLIP_FILE, index=False)
print(f"Saved slip_history.csv ({len(slips_df)} total $25 6-Man Flex slips tracked)!")
