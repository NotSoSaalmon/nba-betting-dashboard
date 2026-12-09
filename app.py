from cs2_engine import calculate_cs2_projection, predict_bo3_veto, ACTIVE_MAPS
import os
import json
import streamlit as st
import pandas as pd
from model_engine import load_all_data, calculate_projection, team_abbr_map
from nfl_engine import load_nfl_data, calculate_nfl_projection, nfl_abbr_map

import requests
from datetime import datetime
from zoneinfo import ZoneInfo

@st.cache_data(ttl=180, show_spinner=False)
def auto_fetch_live_prizepicks(target_date):
    local_tz = ZoneInfo("America/Chicago")
    stat_map = {"Points": "PTS", "Rebounds": "REB", "Assists": "AST", "Pts+Rebs+Asts": "PRA", "Rebs+Asts": "RA"}
    nba_teams = {
        "ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BKN": "Brooklyn Nets",
        "CHA": "Charlotte Hornets", "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers",
        "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets", "DET": "Detroit Pistons",
        "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
        "LAC": "Los Angeles Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies",
        "MIA": "Miami Heat", "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves",
        "NOP": "New Orleans Pelicans", "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder",
        "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers", "PHX": "Phoenix Suns",
        "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs",
        "TOR": "Toronto Raptors", "UTA": "Utah Jazz", "WAS": "Washington Wizards"
    }
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", "Accept": "application/json"}
        resp = requests.get("https://prizepicks.com", params={"league_id": 7, "per_page": 500, "single_stat": "true"}, headers=headers, timeout=12)
        if resp.status_code != 200:
            return False, f"PrizePicks feed returned HTTP {resp.status_code}"
        payload = resp.json()
        included = {item["id"]: item for item in payload.get("included", [])}
        rows = []
        for proj in payload.get("data", []):
            attrs = proj.get("attributes", {})
            if attrs.get("odds_type", "standard") != "standard":
                continue
            stat_code = stat_map.get(attrs.get("stat_type", ""))
            if not stat_code:
                continue
            start_str = attrs.get("start_time", "")
            if start_str and datetime.fromisoformat(start_str).astimezone(local_tz).strftime("%Y-%m-%d") != target_date:
                continue
            p_id = proj.get("relationships", {}).get("new_player", {}).get("data", {}).get("id")
            p_info = included.get(p_id, {}).get("attributes", {})
            p_name = p_info.get("display_name") or p_info.get("name")
            t_abbr = p_info.get("team", "")
            desc = attrs.get("description", "")
            opp_abbr = desc.replace("@ ", "").replace("vs ", "").strip()
            h_team = nba_teams.get(t_abbr, t_abbr)
            a_team = nba_teams.get(opp_abbr, opp_abbr)
            if "@" in desc:
                h_team, a_team = a_team, h_team
            if p_name:
                rows.append({
                    "FETCH_DATE": target_date, "PLAYER_NAME": p_name, "STAT": stat_code,
                    "LINE": float(attrs["line_score"]), "BOOK": "PrizePicks",
                    "MARKET_LINE": float(attrs["line_score"]), "SHARP_OVER_PROB": 50.0,
                    "HOME_TEAM": h_team, "AWAY_TEAM": a_team, "GAME_TOTAL": 226.0, "SPREAD": 0.0
                })
        if rows:
            return pd.DataFrame(rows).drop_duplicates(subset=["PLAYER_NAME", "STAT"]), datetime.now(local_tz).strftime("%I:%M %p CST")
        return pd.DataFrame(), ""
    except Exception:
        return pd.DataFrame(), ""

st.set_page_config(page_title="Pro Betting Dashboard", layout="wide")
st.title("🏆 NBA & NFL Pro Betting Dashboard")

tab_nba, tab_nfl, tab_cs2 = st.tabs(["🏀 NBA Projections & Track Record", "🏈 NFL Props (Thu/Sun/Mon)", "🎮 CS2 Props (Map Veto)"])

with tab_nba:
    all_players_df, teams_df, shot_df, track_df, dvp_table, inj_df = load_all_data()
    all_names = sorted(all_players_df["PLAYER_NAME"].unique())
    default_out = [p for p in inj_df["PLAYER_NAME"].tolist() if p in all_names]

    st.caption("🟢 **The Odds API Cross-Book Mode Active:** Syncs PrizePicks + DraftKings/FanDuel daily at **5:00 AM** & **5:30 PM CST**")

    with st.expander("🚨 Breaking Injury News (Tap to Add Late Scratches & Recalculate Usage)", expanded=False):
        selected_out = st.multiselect("Players Ruled OUT Tonight:", options=all_names, default=default_out)
    out_players_set = set(selected_out)
    gtd_df = pd.read_csv("injuries_gtd.csv") if os.path.exists("injuries_gtd.csv") else pd.DataFrame(columns=["PLAYER_NAME", "STATUS"])
    gtd_map = dict(zip(gtd_df["PLAYER_NAME"], gtd_df["STATUS"]))

    st.header("🔥 NBA Top 15 Picks (3 PTS • 3 REB • 3 AST • 3 PRA • 3 RA)")
    stat_filter = st.radio(
        "Filter NBA Leaderboard:",
        ["Balanced Top 15 (3 Each)", "All Combined", "PTS Only", "REB Only", "AST Only", "PRA Only", "RA Only"],
        horizontal=True
    )

    odds_df = pd.read_csv("live_odds.csv") if os.path.exists("live_odds.csv") else pd.DataFrame()
    today_cst = datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    if not odds_df.empty and "FETCH_DATE" in odds_df.columns and next(iter(odds_df["FETCH_DATE"])) == today_cst:
            # Preserve morning DraftKings/FanDuel MARKET_LINE & SHARP_OVER_PROB, but overwrite LINE with current live PrizePicks LINE
            sb_cols = odds_df[["PLAYER_NAME", "STAT", "MARKET_LINE", "SHARP_OVER_PROB", "GAME_TOTAL", "SPREAD"]].drop_duplicates(subset=["PLAYER_NAME", "STAT"])
            merged_live = pd.merge(live_pp_df.drop(columns=["MARKET_LINE", "SHARP_OVER_PROB", "GAME_TOTAL", "SPREAD"]), sb_cols, on=["PLAYER_NAME", "STAT"], how="left")
            merged_live["MARKET_LINE"] = merged_live["MARKET_LINE"].fillna(merged_live["LINE"])
            merged_live["SHARP_OVER_PROB"] = merged_live["SHARP_OVER_PROB"].fillna(50.0)
            merged_live["GAME_TOTAL"] = merged_live["GAME_TOTAL"].fillna(226.0)
            merged_live["SPREAD"] = merged_live["SPREAD"].fillna(0.0)
            odds_df = merged_live

    # --- ✏️ ZERO-CREDIT LIVE LINE BUMP OVERRIDE ---
    if not odds_df.empty and "FETCH_DATE" in odds_df.columns and next(iter(odds_df["FETCH_DATE"])) < today_cst:
        odds_df = pd.DataFrame()

    if not odds_df.empty:
        with st.expander("✏️ Adjust Bumped Lines (0 API Credits — Instant Recalculation)", expanded=False):
            st.caption("If PrizePicks bumped a line during the day, select the player & stat below to enter the new line and rebuild your slips instantly.")
            c_p, c_s, c_l = st.columns([2, 1, 1])
            adj_player = c_p.selectbox("Player", sorted(odds_df["PLAYER_NAME"].unique()), key="adj_p")
            avail_stats = sorted(odds_df[odds_df["PLAYER_NAME"] == adj_player]["STAT"].unique())
            adj_stat = c_s.selectbox("Stat", avail_stats, key="adj_s")
            cur_val = float(next(iter(odds_df[(odds_df["PLAYER_NAME"] == adj_player) & (odds_df["STAT"] == adj_stat)]["LINE"])))
            new_val = c_l.number_input("New PrizePicks Line", value=cur_val, step=0.5, key="adj_l")
            if new_val != cur_val:
                odds_df.loc[(odds_df["PLAYER_NAME"] == adj_player) & (odds_df["STAT"] == adj_stat), "LINE"] = new_val
                st.success(f"Updated **{adj_player} {adj_stat}** from {cur_val} → **{new_val}** (0 API credits used)")
    edge_rows = []

    if not odds_df.empty:
        if "FETCH_DATE" in odds_df.columns:
            st.caption(f"📅 **Active Slate Date:** {next(iter(odds_df['FETCH_DATE']))}")

        if "RA" not in odds_df["STAT"].values:
            reb_df = odds_df[odds_df["STAT"] == "REB"]
            ast_df = odds_df[odds_df["STAT"] == "AST"]
            merged_ra = pd.merge(reb_df, ast_df, on=["PLAYER_NAME", "HOME_TEAM", "AWAY_TEAM"], suffixes=("_r", "_a"))
            ra_synthetic = []
            for _, mr in merged_ra.iterrows():
                ra_synthetic.append({
                    "FETCH_DATE": mr.get("FETCH_DATE_r", ""),
                    "PLAYER_NAME": mr["PLAYER_NAME"],
                    "STAT": "RA",
                    "LINE": mr["LINE_r"] + mr["LINE_a"],
                    "BOOK": mr["BOOK_r"],
                    "HOME_TEAM": mr["HOME_TEAM"],
                    "AWAY_TEAM": mr["AWAY_TEAM"],
                    "GAME_TOTAL": mr.get("GAME_TOTAL_r", 226.0),
                    "SPREAD": mr.get("SPREAD_r", 0.0),
                    "MARKET_LINE": mr.get("MARKET_LINE_r", mr["LINE_r"]) + mr.get("MARKET_LINE_a", mr["LINE_a"])
                })
            if ra_synthetic:
                odds_df = pd.concat([odds_df, pd.DataFrame(ra_synthetic)], ignore_index=True)

        for _, row in odds_df.iterrows():
            p_name = row["PLAYER_NAME"]
            if p_name in out_players_set:
                continue
            stat, line = row["STAT"], row["LINE"]
            p_df = all_players_df[all_players_df["PLAYER_NAME"] == p_name]
            if len(p_df) < 5:
                continue

            player_team_abbr = next(iter(p_df["TEAM_ABBREVIATION"]))
            player_team_full = team_abbr_map.get(player_team_abbr, "")
            is_home = (player_team_full == row["HOME_TEAM"])
            opponent = row["AWAY_TEAM"] if is_home else row["HOME_TEAM"]

            proj, lean, win_prob, pct_edge, is_b2b, proj_min, p_pos, dvp_label, fit_label, usage_note = calculate_projection(
                p_df, all_players_df, p_name, stat, opponent, line, teams_df, shot_df, track_df, dvp_table,
                out_players_set=out_players_set, is_home=is_home,
                game_total=row.get("GAME_TOTAL", 226.0), spread=row.get("SPREAD", 0.0),
                market_line=row.get("MARKET_LINE", None), sharp_over_prob=row.get("SHARP_OVER_PROB", 50.0)
            )
            # Keep all plays in candidate pool; DvP alignment acts as a strong bonus & tie-breaker
            pass

            valid_10 = p_df[p_df["MIN"] >= 15].head(10)
            if len(valid_10) < 5:
                valid_10 = p_df.head(10)
            hits = (valid_10[stat] > line).sum() if lean == "OVER" else (valid_10[stat] < line).sum()

            m_line = float(row.get("MARKET_LINE", line))
            s_over = float(row.get("SHARP_OVER_PROB", 50.0))
            s_side = s_over if lean == "OVER" else (100.0 - s_over)
            line_diff = (m_line - line) if lean == "OVER" else (line - m_line)
            if line_diff >= 0.5 or s_side >= 55.5:
                mkt_badge = f"🔥 Book Edge ({m_line} | {s_side:.0f}%)"
            else:
                mkt_badge = "📊 Model Edge"

            edge_rows.append({
                "Player": p_name, "Team": player_team_abbr, "Stat": stat, "Market Edge": mkt_badge, "Pick": lean, "Line": line, "Proj": round(proj, 1),
                "Win Prob": f"{win_prob:.1f}%", "_sort": win_prob,
                "Usage": (f"⚠️ GTD ({gtd_map[p_name]})" if p_name in gtd_map else (usage_note if usage_note else "Normal")),
                "Matchup / Tracking": fit_label, "DvP": dvp_label,
                "Opponent": opponent, "Rest": "B2B ⚠️" if is_b2b else "Rested",
                "Hit Rate": f"{hits}/{len(valid_10)}", "Book": row["BOOK"]
            })
    if edge_rows:
        full_df = pd.DataFrame(edge_rows).sort_values(by="_sort", ascending=False)
        if stat_filter == "Balanced Top 15 (3 Each)":
            disp = pd.concat([full_df[full_df["Stat"] == s].head(3) for s in ["PTS", "REB", "AST", "PRA", "RA"]]).sort_values(by="_sort", ascending=False)
        elif stat_filter in ["PTS Only", "REB Only", "AST Only", "PRA Only", "RA Only"]:
            disp = full_df[full_df["Stat"] == next(iter(stat_filter.split(" ")))].head(15)
        else:
            disp = full_df.head(15)
        st.dataframe(disp.drop(columns=["_sort"]), use_container_width=True, hide_index=True)

        st.divider()
        st.header("🎯 Top 3 Recommended 6-Man Flex Slips (History-Weighted)")
        st.caption("Prioritizes highest-confidence plays weighted by your learned category win rates • Strict quality floor • Max 2 slip appearances per pick")

        w_map, wr_map = {}, {}
        if os.path.exists("model_weights.json"):
            with open("model_weights.json", "r") as wf:
                wd = json.load(wf)
                w_map = wd
                wr_map = wd.get("win_rates", {})

        def build_parlay_pool(min_cat_wr, min_prob, min_hit_ratio):
            pool = []
            for r in edge_rows:
                cat_key = f"{r['Stat']}_{r['Pick']}"
                cat_wr = wr_map.get(cat_key, 56.0)
                cat_mult = w_map.get(cat_key, 1.0)
                is_promo_pick = "PROMO" in str(r.get("Usage", ""))

                hit_parts = str(r["Hit Rate"]).split("/")
                hit_pct = int(next(iter(hit_parts))) / max(1, int(hit_parts.pop()))

                if not is_promo_pick and (cat_wr < min_cat_wr or r["_sort"] < min_prob or hit_pct < min_hit_ratio):
                    continue

                dvp_str = str(r.get("DvP", ""))
                if (r["Pick"] == "OVER" and "Soft" in dvp_str) or (r["Pick"] == "UNDER" and "Tough" in dvp_str):
                    dvp_bonus = 4.0
                elif "Neutral" in dvp_str:
                    dvp_bonus = 0.0
                else:
                    dvp_bonus = -3.0

                hist_bonus = (cat_wr - 54.2) * 1.25
                book_bonus = 2.5 if "Book Edge" in str(r.get("Market Edge", "")) else 0.0
                slip_score = (r["_sort"] * cat_mult) + hist_bonus + dvp_bonus + book_bonus
                r_copy = dict(r)
                r_copy["_slip_score"] = slip_score
                r_copy["Cat Win%"] = f"{cat_wr:.1f}%"
                pool.append(r_copy)
            pool.sort(key=lambda x: x["_slip_score"], reverse=True)
            return pool

        # Tier A: Strict 60%+ Target (Cat Win% >= 62%, Win Prob >= 59%, L10 Hit >= 7/10)
        scored_pool = build_parlay_pool(62.0, 59.0, 0.70)
        tier_used = "🎯 60%+ Target Mode (Cat ≥ 62% • Prob ≥ 59% • L10 ≥ 7/10)"

        # Tier B: Gentle fallback ONLY to complete 1 single slip if <6 elite plays exist
        if len(scored_pool) < 6:
            scored_pool = build_parlay_pool(60.0, 58.0, 0.60)
            tier_used = "🛡️ Protected Fallback (Cat ≥ 60% • Prob ≥ 58% • L10 ≥ 6/10 — Max 1 Slip)"

        # Scale slip count strictly to genuine high-confidence volume (never force extra slips)
        if len(scored_pool) >= 16 and "Protected Fallback" not in tier_used:
            target_slips = 3
        elif len(scored_pool) >= 11 and "Protected Fallback" not in tier_used:
            target_slips = 2
        elif len(scored_pool) >= 6:
            target_slips = 1
        else:
            target_slips = 0

        st.caption(f"{tier_used} → **{target_slips} High-Conviction Slip(s)** (${target_slips * 25} staked)")

        if target_slips >= 1:
            prop_uses = {}
            player_uses = {}
            slips = []
            for _ in range(target_slips):
                current_slip = []
                players_in_this_slip = set()
                teams_over_in_slip = set()
                for rank_idx, cand in enumerate(scored_pool):
                    if len(current_slip) == 6:
                        break
                    p_name = cand["Player"]
                    t_code = cand.get("Team", "")
                    prop_id = f"{p_name}_{cand['Stat']}_{cand['Pick']}"
                    if p_name in players_in_this_slip:
                        continue
                    # Block stacking two teammates on the OVER inside the same slip
                    if cand["Pick"] == "OVER" and t_code and t_code in teams_over_in_slip:
                        continue
                    max_u = 2 if (target_slips >= 2 and rank_idx < 2) else 1
                    if prop_uses.get(prop_id, 0) >= max_u:
                        continue
                    if max_u == 1 and player_uses.get(p_name, 0) >= 1:
                        continue
                    current_slip.append(cand)
                    players_in_this_slip.add(p_name)
                    if cand["Pick"] == "OVER" and t_code:
                        teams_over_in_slip.add(t_code)
                    prop_uses[prop_id] = prop_uses.get(prop_id, 0) + 1
                    player_uses[p_name] = player_uses.get(p_name, 0) + 1
                if len(current_slip) == 6:
                    slips.append(current_slip)

            if slips:
                cols = st.columns(len(slips))
                for idx, slip_picks in enumerate(slips):
                    with cols[idx]:
                        avg_prob = sum(x["_sort"] for x in slip_picks) / 6.0
                        # Compute exact Expected Value (+EV $) for $25 6-Man Flex based on average leg probability
                        p_leg = avg_prob / 100.0
                        from math import comb
                        ev_return = 25.0 * (comb(6,6)*(p_leg**6)*25.0 + comb(6,5)*(p_leg**5)*(1-p_leg)*2.0 + comb(6,4)*(p_leg**4)*((1-p_leg)**2)*0.4)
                        ev_profit = ev_return - 25.0
                        ev_roi = (ev_profit / 25.0) * 100.0
                        st.subheader(f"🎟️ Slip #{idx + 1} • +EV: ${ev_profit:+.2f} ({ev_roi:+.1f}% ROI)")
                        slip_df = pd.DataFrame(slip_picks)[["Player", "Stat", "Pick", "Line", "Win Prob", "Usage"]]
                        st.dataframe(slip_df, use_container_width=True, hide_index=True)
        else:
            if len(scored_pool) >= 2:
                if len(scored_pool) == 5:
                    n_legs, fmt_name = 5, "5-Man Flex (54.3% BE)"
                elif len(scored_pool) == 4:
                    n_legs, fmt_name = 4, "4-Man Power (56.2% BE)"
                else:
                    n_legs, fmt_name = 2, "2-Man Power (57.7% BE)"
                sub_picks = scored_pool[:n_legs]
                avg_prob = sum(x["_sort"] for x in sub_picks) / n_legs
                st.subheader(f"🎟️ Quiet-Slate Play: {fmt_name} — Avg: {avg_prob:.1f}%")
                st.dataframe(pd.DataFrame(sub_picks)[["Player", "Stat", "Pick", "Line", "Win Prob", "Cat Win%"]], use_container_width=True, hide_index=True)
            else:
                st.info(f"🛑 Only {len(scored_pool)} plays met the 60%+ long-run profit standard today — sitting out ($0 risked) to protect bankroll.")
    elif os.path.exists("slate_games.csv"):
        slate_df = pd.read_csv("slate_games.csv")
        if not slate_df.empty:
            s_date = next(iter(slate_df["SLATE_DATE"]))
            st.info(f"📅 **Upcoming Slate ({s_date}):** Waiting for PrizePicks to open player props — showing scheduled games & L10 model baselines below:")
            st.dataframe(slate_df, use_container_width=True, hide_index=True)
        else:
            st.info("No NBA games scheduled for this date.")
    else:
        st.info("No NBA games scheduled for this date.")

    st.divider()
    # --- ⚡ LIVE +EV PLAYERS BOARD & 5:00 AM SAFE EARLY PARLAY ---
    if edge_rows:
        st.divider()
        st.header("⚡ Live +EV Players Board & 🌅 5:00 AM Early +EV Parlay")
        st.caption("Every standard PrizePicks prop beating the 54.2% 6-Man Flex break-even threshold • Healthy starters separated from GTD risks")

        w_ev, wr_ev = {}, {}
        if os.path.exists("model_weights.json"):
            with open("model_weights.json", "r") as wf:
                wd_ev = json.load(wf)
                w_ev, wr_ev = wd_ev, wd_ev.get("win_rates", {})

        ev_list = []
        for r in edge_rows:
            ev_edge = round(r["_sort"] - 54.2, 1)
            if ev_edge <= 0:
                continue
            cat_k = f"{r['Stat']}_{r['Pick']}"
            c_wr = wr_ev.get(cat_k, 56.0)
            is_gtd = "GTD" in str(r.get("Usage", ""))
            ev_list.append({
                "Player": r["Player"],
                "Stat": r["Stat"],
                "Pick": r["Pick"],
                "Line": r["Line"],
                "Proj": r["Proj"],
                "Win Prob": f"{r['_sort']:.1f}%",
                "+EV Edge": f"+{ev_edge:.1f}%",
                "Market Edge": r.get("Market Edge", "📊 Model Edge"),
                "Cat Win%": f"{c_wr:.1f}%",
                "Status": r.get("Usage", "Normal"),
                "DvP": r.get("DvP", ""),
                "Hit Rate": r.get("Hit Rate", ""),
                "_ev_num": ev_edge,
                "_prob": r["_sort"],
                "_cat_wr": c_wr,
                "_is_gtd": is_gtd
            })

        ev_df = pd.DataFrame(ev_list).sort_values(by="_ev_num", ascending=False) if ev_list else pd.DataFrame()

        if not ev_df.empty:
            # Build 5:00 AM Safe Early +EV Slip (strictly non-GTD healthy players)
            safe_pool = ev_df[(~ev_df["_is_gtd"]) & (ev_df["_cat_wr"] >= 58.0)].drop_duplicates(subset=["Player"])
            if len(safe_pool) >= 2:
                n_early = 6 if len(safe_pool) >= 6 else (5 if len(safe_pool) == 5 else (4 if len(safe_pool) == 4 else 2))
                lbl_early = {6: "6-Man Flex", 5: "5-Man Flex", 4: "4-Power", 2: "2-Power"}[n_early]
                early_slip = safe_pool.head(n_early)
                avg_early = early_slip["_prob"].mean()
                st.subheader(f"🌅 5:00 AM Safe Early +EV Parlay ({lbl_early} • No GTD Players • Avg: {avg_early:.1f}%)")
                st.dataframe(early_slip[["Player", "Stat", "Pick", "Line", "Proj", "Win Prob", "+EV Edge", "Cat Win%", "Status"]], use_container_width=True, hide_index=True)

            st.subheader(f"📋 All Live +EV Players ({len(ev_df)} Plays Beating 54.2% Break-Even)")
            st.dataframe(ev_df.drop(columns=["_ev_num", "_prob", "_cat_wr", "_is_gtd"]), use_container_width=True, hide_index=True)
        else:
            st.info("No positive +EV props currently on the board.")

    st.divider()
    st.header("💵 6-Man Flex Bankroll Tracker ($25 / Slip)")
    if os.path.exists("slip_history.csv"):
        sdf = pd.read_csv("slip_history.csv")
        graded_s = sdf[sdf["Status"] == "GRADED"]
        total_staked = graded_s["Stake"].sum()
        total_payout = graded_s["Payout"].sum()
        net_profit = graded_s["Net Profit"].sum()
        roi = (net_profit / total_staked * 100) if total_staked > 0 else 0.0

        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Net Profit / Loss", f"${net_profit:+,.2f}", f"{roi:+.1f}% ROI")
        b2.metric("Total Returned", f"${total_payout:,.2f}", f"On ${total_staked:,.2f} Staked")
        b3.metric("Graded Slips", f"{len(graded_s)} Slips")
        b4.metric("Pending Tonight", f"{(sdf['Status'] == 'PENDING').sum()} Slips (${(sdf['Status'] == 'PENDING').sum() * 25})")

        disp_slips = sdf[["Date", "Slip #", "Stake", "Record", "Payout", "Net Profit", "Picks Summary"]].head(30)
        st.dataframe(disp_slips, use_container_width=True, hide_index=True)
    else:
        st.info("Your $25 6-Man Flex bankroll tracker will appear automatically once slips are logged.")

    st.divider()
    st.header("📈 NBA Track Record & Self-Calibration")
    if os.path.exists("pick_history.csv"):
        hist_df = pd.read_csv("pick_history.csv")
        graded = hist_df[hist_df["Result"].isin(["WIN", "LOSS"])]
        wins, losses = (graded["Result"] == "WIN").sum(), (graded["Result"] == "LOSS").sum()
        win_pct = (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0.0

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Overall Record", f"{wins}W - {losses}L")
        m2.metric("Win Rate (54.2% 6-Flex BE)", f"{win_pct:.1f}%")
        m3.metric("Pending Today", f"{(hist_df['Result'] == 'PENDING').sum()}")
        m4.metric("Total Tracked", f"{len(hist_df)}")

        if os.path.exists("model_weights.json") and len(graded) > 0:
            with open("model_weights.json", "r") as wf:
                w_data = json.load(wf)
            cat_rows = []
            for s in ["PTS", "REB", "AST", "PRA", "RA"]:
                for side in ["OVER", "UNDER"]:
                    sub = graded[(graded["Stat"] == s) & (graded["Pick"] == side)]
                    cw, cl = (sub["Result"] == "WIN").sum(), (sub["Result"] == "LOSS").sum()
                    cp = (cw / (cw + cl) * 100) if (cw + cl) > 0 else 0.0
                    mult = w_data.get(f"{s}_{side}", 1.0)
                    cat_rows.append({
                        "Category": f"{s} {side}", "Record": f"{cw}W - {cl}L",
                        "Win %": f"{cp:.1f}%" if (cw + cl) > 0 else "N/A",
                        "Model Weight": f"{mult:.2f}x"
                    })
            st.dataframe(pd.DataFrame(cat_rows), use_container_width=True, hide_index=True)
        st.dataframe(hist_df.head(75), use_container_width=True, hide_index=True)

with tab_nfl:
    st.header("🏈 NFL Top PrizePicks Edges (Thu / Sun / Mon)")
    st.caption("Automatically updates on NFL game days (Thu, Sun, Mon) • Weighs L3/L6 Form, Carries/Targets, DvP & Vegas Totals")

    if os.path.exists("nfl_player_logs.csv") and os.path.exists("nfl_live_odds.csv"):
        nfl_df, nfl_dvp = load_nfl_data()
        nfl_odds = pd.read_csv("nfl_live_odds.csv")
        nfl_rows = []

        for _, row in nfl_odds.iterrows():
            p_name, stat, line = row["PLAYER_NAME"], row["STAT"], row["LINE"]
            p_df = nfl_df[nfl_df["player_display_name"] == p_name]
            if len(p_df) < 3:
                continue

            team_abbr = next(iter(p_df["recent_team"]))
            team_full = nfl_abbr_map.get(team_abbr, "")
            opp_full = row["AWAY_TEAM"] if team_full == row["HOME_TEAM"] else row["HOME_TEAM"]

            proj, lean, win_prob, vol_note, dvp_label, hit_str = calculate_nfl_projection(
                p_df, stat, opp_full, line, nfl_dvp, game_total=row.get("GAME_TOTAL", 44.5)
            )
            nfl_rows.append({
                "Player": p_name, "Team": next(iter(p_df["recent_team"])), "Stat": stat, "Pick": lean, "Line": line, "Proj": round(proj, 1),
                "Win Prob": f"{win_prob:.1f}%", "_sort": win_prob,
                "Volume": vol_note, "DvP": dvp_label, "Opponent": opp_full,
                "L6 Hit Rate": hit_str, "Book": row["BOOK"]
            })

        if nfl_rows:
            nfl_top = pd.DataFrame(nfl_rows).sort_values(by="_sort", ascending=False).head(15).drop(columns=["_sort"])
            st.dataframe(nfl_top, use_container_width=True, hide_index=True)
        else:
            st.info("No matching NFL props found for the current slate.")
    else:
        st.info("NFL PrizePicks lines automatically load on **Thursdays, Sundays, and Mondays** at 5:00 AM.")


with tab_cs2:
    st.header("🎮 CS2 Player Props & BO3 Map Veto Engine")
    st.caption("Predicts BO3 Map Vetoes from team pick/ban logs & weights player KPR and Headshot % across likely maps")

    cs2_matches = pd.read_csv("cs2_matches.csv") if (os.path.exists("cs2_matches.csv") and os.path.getsize("cs2_matches.csv") > 5) else pd.DataFrame()
    cs2_tmaps = pd.read_csv("cs2_team_maps.csv") if (os.path.exists("cs2_team_maps.csv") and os.path.getsize("cs2_team_maps.csv") > 5) else pd.DataFrame()
    cs2_pmaps = pd.read_csv("cs2_player_maps.csv") if (os.path.exists("cs2_player_maps.csv") and os.path.getsize("cs2_player_maps.csv") > 5) else pd.DataFrame()

    if not cs2_matches.empty and not cs2_pmaps.empty:
        valid_tids = set(cs2_pmaps["TEAM_ID"].unique())
        cs2_matches = cs2_matches[cs2_matches["TEAM_1_ID"].isin(valid_tids) | cs2_matches["TEAM_2_ID"].isin(valid_tids)].reset_index(drop=True)

    if cs2_matches.empty or cs2_pmaps.empty:
        st.info("No upcoming CS2 matches with active roster data loaded yet. Run `fetch_cs2_data.py` in Terminal to refresh.")
    else:
        # Match selector & Live Pre-Match Veto Lock-In
        match_labels = [f"{r['TEAM_1']} vs {r['TEAM_2']} ({r['TOURNAMENT']})" for _, r in cs2_matches.iterrows()]
        sel_match_lbl = st.selectbox("Select CS2 Match to Inspect Map Veto & Lock Official Maps:", match_labels)
        m_idx = match_labels.index(sel_match_lbl)
        m_row = cs2_matches.iloc[m_idx]

        _, auto_veto_str = predict_bo3_veto(m_row["TEAM_1_ID"], m_row["TEAM_2_ID"], cs2_tmaps)
        st.markdown(f"**Model Veto Prediction:** {auto_veto_str}")

        locked_sel = st.multiselect(
            "🔒 Live Veto Override (Optional — select the 2 official maps 15 mins before Map 1):",
            ACTIVE_MAPS,
            max_selections=2,
            key=f"veto_lock_{m_row['MATCH_ID']}"
        )

        # Evaluate CS2 lines if cs2_odds.csv exists, or simulate standard PrizePicks baselines from player map stats
        cs2_odds = pd.read_csv("cs2_odds.csv") if os.path.exists("cs2_odds.csv") else pd.DataFrame()
        cs2_rows = []

        if not cs2_odds.empty:
            for _, orow in cs2_odds.iterrows():
                p_name = orow["PLAYER_NAME"]
                st_code = orow["STAT"]
                line_val = float(orow["LINE"])
                p_match = cs2_pmaps[cs2_pmaps["PLAYER_NAME"].str.lower() == p_name.lower()]
                if p_match.empty:
                    continue
                tid = next(iter(p_match["TEAM_ID"]))
                m_sub = cs2_matches[(cs2_matches["TEAM_1_ID"] == tid) | (cs2_matches["TEAM_2_ID"] == tid)]
                if m_sub.empty:
                    continue
                mr = m_sub.iloc[0]
                oid = mr["TEAM_2_ID"] if mr["TEAM_1_ID"] == tid else mr["TEAM_1_ID"]
                use_lock = locked_sel if (mr["MATCH_ID"] == m_row["MATCH_ID"] and len(locked_sel) == 2) else None
                res = calculate_cs2_projection(p_name, tid, oid, st_code, line_val, cs2_tmaps, cs2_pmaps, locked_maps=use_lock)
                if res:
                    cs2_rows.append({
                        "Player": p_name, "Match": f"{mr['TEAM_1']} vs {mr['TEAM_2']}",
                        "Stat": st_code, "Pick": res["Lean"], "Line": line_val, "Proj": res["Proj"],
                        "Win Prob": f"{res['WinProb']:.1f}%", "Veto": res["Veto"], "Map Fit": res["MapNote"],
                        "_prob": res["WinProb"]
                    })
        else:
            # Show projected Maps 1-2 Kills & Headshots for all players in the selected match
            for tid, oid in [(m_row["TEAM_1_ID"], m_row["TEAM_2_ID"]), (m_row["TEAM_2_ID"], m_row["TEAM_1_ID"])]:
                t_players = cs2_pmaps[cs2_pmaps["TEAM_ID"] == tid]["PLAYER_NAME"].unique()
                use_lock = locked_sel if len(locked_sel) == 2 else None
                for p_name in t_players:
                    p_sub = cs2_pmaps[cs2_pmaps["PLAYER_NAME"] == p_name]
                    base_k = round(float(next(iter(p_sub["OVERALL_KPR"]))) * 43.0, 0) - 0.5
                    base_hs = round(float(next(iter(p_sub["OVERALL_KPR"]))) * (float(next(iter(p_sub["OVERALL_HS_PCT"]))) / 100.0) * 43.0, 0) - 0.5
                    for st_code, l_val in [("MAPS_1_2_KILLS", base_k), ("MAPS_1_2_HS", base_hs)]:
                        res = calculate_cs2_projection(p_name, tid, oid, st_code, l_val, cs2_tmaps, cs2_pmaps, locked_maps=use_lock)
                        if res:
                            cs2_rows.append({
                                "Player": p_name, "Match": f"{m_row['TEAM_1']} vs {m_row['TEAM_2']}",
                                "Stat": st_code, "Pick": res["Lean"], "Line": l_val, "Proj": res["Proj"],
                                "Win Prob": f"{res['WinProb']:.1f}%", "Veto": res["Veto"], "Map Fit": res["MapNote"],
                                "_prob": res["WinProb"]
                            })

        if cs2_rows:
            cs2_df = pd.DataFrame(cs2_rows).sort_values(by="_prob", ascending=False)
            st.subheader("🔥 Top CS2 Map-Weighted Projections")
            st.dataframe(cs2_df.drop(columns=["_prob"]), use_container_width=True, hide_index=True)

            elite_cs2 = cs2_df[cs2_df["_prob"] >= 58.0].drop_duplicates(subset=["Player"])
            if len(elite_cs2) >= 2:
                n_c = 6 if len(elite_cs2) >= 6 else (5 if len(elite_cs2) == 5 else (4 if len(elite_cs2) == 4 else 2))
                fmt_c = {6: "6-Man Flex", 5: "5-Man Flex", 4: "4-Power", 2: "2-Power"}[n_c]
                st.subheader(f"🎟️ Recommended CS2 Slip ({fmt_c})")
                st.dataframe(elite_cs2.head(n_c).drop(columns=["_prob"]), use_container_width=True, hide_index=True)
