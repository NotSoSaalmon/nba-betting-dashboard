from datetime import timedelta
from nhl_engine import project_nhl_prop, load_nhl_context
from esports_engine import project_lol_prop, project_valorant_prop
from cs2_engine import predict_bo3_maps_1_2, get_player_predicted_maps_multiplier, calculate_cs2_projection, predict_bo3_veto, ACTIVE_MAPS
import os
import json
import streamlit as st
st.markdown("""
<style>
/* DASHBOARD_CLEAN_THEME */
.stApp {
    background: radial-gradient(circle at top right, #132038 0%, #0B1120 55%, #080D18 100%);
    color: #E5E7EB;
}
.block-container {
    max-width: 1280px;
    padding-top: 1.4rem;
    padding-bottom: 2.5rem;
}
h1, h2, h3 {
    letter-spacing: -0.02em;
    font-weight: 700;
}
div[data-baseweb="tab-list"] {
    gap: 0.45rem;
    background: rgba(15, 23, 42, 0.72);
    padding: 0.4rem;
    border-radius: 12px;
    border: 1px solid rgba(148, 163, 184, 0.16);
}
button[data-baseweb="tab"] {
    border-radius: 8px;
    padding: 0.45rem 0.9rem;
    font-weight: 600;
}
button[data-baseweb="tab"][aria-selected="true"] {
    background: linear-gradient(135deg, #2563EB, #1D4ED8);
    color: #FFFFFF;
}
div[data-testid="stExpander"] {
    background: rgba(15, 23, 42, 0.65);
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 12px;
}
div[data-testid="stDataFrame"] {
    border: 1px solid rgba(148, 163, 184, 0.16);
    border-radius: 10px;
    overflow: hidden;
    font-variant-numeric: tabular-nums;
}
div.stButton > button {
    border-radius: 10px;
    font-weight: 600;
    border: 1px solid rgba(96, 165, 250, 0.45);
    background: linear-gradient(135deg, #1E3A8A, #1D4ED8);
    color: #F8FAFC;
}
div.stButton > button:hover {
    border-color: #93C5FD;
    filter: brightness(1.08);
}
</style>
""", unsafe_allow_html=True)
import pandas as pd
from model_engine import load_all_data, calculate_projection, team_abbr_map
from nfl_engine import load_nfl_data, calculate_nfl_projection, nfl_abbr_map, build_active_nfl_depth_chart, build_nfl_dvp_multipliers, project_nfl_player_stat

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




def is_unstarted_cst(val):
    s_v = str(val or "").strip()
    if not s_v or s_v.lower() in ["nan", "none", ""]:
        return True
    try:
        tz_c = ZoneInfo("America/Chicago")
        dt = datetime.fromisoformat(s_v.replace("Z", "+00:00")).astimezone(tz_c) if "T" in s_v else datetime.strptime(s_v[:16], "%Y-%m-%d %H:%M").replace(tzinfo=tz_c)
        return dt > datetime.now(tz_c)
    except Exception:
        return True

def calc_slip_hit_summary(probs_list, slip_size):
    ps = [float(x) / 100.0 for x in probs_list[:slip_size]]
    if not ps:
        return ""
    p_sweep = 1.0
    for pr in ps:
        p_sweep *= pr
    if slip_size in (2, 3, 4):
        return f"🎯 **Likelihood of Hitting ({slip_size}/{slip_size} Sweep):** `{p_sweep * 100.0:.1f}%`"
    # For 6-Man Flex: compute P(6/6) and P(5/6) via exact Poisson-Binomial DP
    dp = [1.0] + [0.0] * len(ps)
    for pr in ps:
        for k in range(len(ps), 0, -1):
            dp[k] = dp[k] * (1.0 - pr) + dp[k - 1] * pr
        dp[0] *= (1.0 - pr)
    p_profit = (dp[6] + dp[5]) * 100.0 if len(ps) >= 6 else p_sweep * 100.0
    return f"🎯 **Likelihood of Profiting (5/6+ for 2x–25x):** `{p_profit:.1f}%` • **6/6 Sweep (25x):** `{p_sweep * 100.0:.1f}%`"

def render_sport_wl_banner(sport_code, icon_title):
    if not os.path.exists("pick_history.csv") or os.path.getsize("pick_history.csv") <= 5:
        return
    _ph = pd.read_csv("pick_history.csv")
    if "SPORT" not in _ph.columns:
        _ph["SPORT"] = "NBA"
    _sub = _ph[(_ph["SPORT"] == sport_code) & (_ph["Result"].astype(str).str.upper().isin(["WIN", "LOSS"]))] if "Result" in _ph.columns else pd.DataFrame()
    if not _sub.empty and "Win Prob %" in _sub.columns:
        _sub_60 = _sub[pd.to_numeric(_sub["Win Prob %"], errors="coerce").fillna(60.0) >= 60.0]
        if not _sub_60.empty:
            _sub = _sub_60
    if _sub.empty:
        st.caption(f"{icon_title} **Track Record:** 0W - 0L (Tracking starts with next graded slate)")
        return
    w = int((_sub["Result"].astype(str).str.upper() == "WIN").sum())
    l = int((_sub["Result"].astype(str).str.upper() == "LOSS").sum())
    wr = round((w / max(1, w + l)) * 100.0, 1)
    st.markdown(f"### {icon_title} Track Record: **{w}W - {l}L ({wr}%)** • `{w + l}` Graded Legs")
    with st.expander(f"📊 View {sport_code} W/L Breakdown by Stat Category & Over/Under"):
        st_rows = []
        has_pick = "Pick" in _sub.columns
        grp_cols = ["Stat", "Pick"] if has_pick else ["Stat"]
        for keys, grp in _sub.groupby(grp_cols):
            st_nm = keys[0] if has_pick else keys
            pk_dir = str(keys[1]).upper() if has_pick else "ALL"
            cw = int((grp["Result"].astype(str).str.upper() == "WIN").sum())
            cl = int((grp["Result"].astype(str).str.upper() == "LOSS").sum())
            cwr = round((cw / max(1, cw + cl)) * 100.0, 1)
            st_rows.append({
                "Stat": st_nm,
                "Pick (Over/Under)": pk_dir,
                "Wins": cw,
                "Losses": cl,
                "Win %": f"{cwr:.1f}%",
                "Total": cw + cl,
                "_wr": cwr
            })
        if st_rows:
            st_df = pd.DataFrame(st_rows).sort_values(by=["_wr", "Total"], ascending=[False, False]).drop(columns=["_wr"])
            st.dataframe(st_df, use_container_width=True, hide_index=True)

col_ref1, col_ref2 = st.columns([1.4, 3.6])
with col_ref1:
    if st.button("🔄 Refresh All Models & Odds", use_container_width=True):
        import sys, subprocess
        with st.spinner("Pulling fresh NBA, NFL & Esports odds and recalculating projections..."):
            for script_nm in ["fetch_odds.py", "fetch_nba_game_lines.py", "fetch_nfl_odds.py", "fetch_nhl_odds.py", "fetch_nhl_home_road.py", "fetch_nhl_h2h.py", "fetch_nhl_game_lines.py", "fetch_nhl_stats.py", "fetch_pandascore_vetoes.py"]:
                if os.path.exists(script_nm):
                    subprocess.run([sys.executable, script_nm], timeout=60)
            if sys.platform == "darwin":
                for esp_script in ["fetch_cs2_chrome.py", "fetch_esports_chrome.py"]:
                    if os.path.exists(esp_script):
                        subprocess.run([sys.executable, esp_script], timeout=45)
        st.cache_data.clear()
        st.success("✅ All models & live odds refreshed!")
        st.rerun()
with col_ref2:
    st.caption("One-click sync for NBA, NFL, and Esports • Auto-filters started games in CST")

shared_nba_cands, shared_nhl_cands = [], []
top_combo_slot = st.container()
tab_nba, tab_nfl, tab_nhl, tab_cs2, tab_lol, tab_val = st.tabs(["🏀 NBA", "🏈 NFL", "🏒 NHL", "🎮 CS2", "🏆 LoL", "🎯 Valorant"])

with tab_nba:
    with st.expander("💰 NBA Moneylines, Spreads & Totals (No-Vig Fair Probabilities)", expanded=True):
        _gl = pd.read_csv("nba_game_lines.csv") if (os.path.exists("nba_game_lines.csv") and os.path.getsize("nba_game_lines.csv") > 5) else pd.DataFrame()
        if not _gl.empty and "Start (CST)" in _gl.columns:
            _today_s = datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
            _gl = _gl[_gl["Start (CST)"].astype(str).str.startswith(_today_s) & _gl["Start (CST)"].apply(is_unstarted_cst)]
        if _gl.empty:
            st.caption("No unstarted NBA game lines loaded yet — click 🔄 Refresh All Models & Odds above.")
        else:
            st.dataframe(_gl.drop(columns=["_ev"], errors="ignore"), use_container_width=True, hide_index=True)

    render_sport_wl_banner("NBA", "🏀 NBA")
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
            # Preserve morning DraftKings/FanDuel MARKET_LINE & SHARP_OVER_PROB, but overwrite LINE with current live PrizePicks LINE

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

        if "COMMENCE_TIME" in odds_df.columns:
            odds_df = odds_df[odds_df["COMMENCE_TIME"].apply(is_unstarted_cst)]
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

            if "PA" not in p_df.columns and all(c in p_df.columns for c in ["PTS", "REB", "AST"]):
                p_df = p_df.copy()
                p_df["PA"] = p_df["PTS"] + p_df["AST"]
                p_df["PR"] = p_df["PTS"] + p_df["REB"]
                p_df["RA"] = p_df["REB"] + p_df["AST"]
                p_df["PRA"] = p_df["PTS"] + p_df["REB"] + p_df["AST"]
            valid_10 = p_df[p_df["MIN"] >= 15].head(10)
            if len(valid_10) < 5:
                valid_10 = p_df.head(10)
            hits = (valid_10[stat] > line).sum() if (stat in valid_10.columns and lean == "OVER") else ((valid_10[stat] < line).sum() if stat in valid_10.columns else 0)

            m_line = float(row.get("MARKET_LINE", line))
            s_over = float(row.get("SHARP_OVER_PROB", 50.0))
            s_side = s_over if lean == "OVER" else (100.0 - s_over)
            line_diff = (m_line - line) if lean == "OVER" else (line - m_line)
            if line_diff >= 0.5 or s_side >= 60.0:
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
            disp = pd.concat([full_df[full_df["Stat"] == s].head(3) for s in ["PTS", "REB", "AST", "PRA", "PA", "PR", "RA"]]).sort_values(by="_sort", ascending=False)
        elif stat_filter in ["PTS Only", "REB Only", "AST Only", "PRA Only", "RA Only"]:
            disp = full_df[full_df["Stat"] == next(iter(stat_filter.split(" ")))].head(15)
        else:
            disp = full_df.head(15)
        st.dataframe(disp.drop(columns=["_sort"]), use_container_width=True, hide_index=True)

        st.divider()
        st.header("🎯 Top 2 Recommended NBA 2-Man Power Slips ($50 / 2u Each)")
        st.caption("Prioritizes highest-confidence 60.0%+ plays • No Tough DvP • Strictly 1 player per game (preserves full 3x payout) • Zero duplicate players")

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

                if r["_sort"] < 60.0 or (not is_promo_pick and (cat_wr < min_cat_wr or r["_sort"] < min_prob or hit_pct < min_hit_ratio)):
                    continue

                dvp_str = str(r.get("DvP", ""))
                if "Tough" in dvp_str:
                    continue
                dvp_bonus = 4.0 if (r["Pick"] == "OVER" and "Soft" in dvp_str) else 0.0
                hist_bonus = (cat_wr - 54.2) * 1.25
                has_book = 1 if "Book Edge" in str(r.get("Market Edge", "")) else 0
                book_bonus = 3.5 if has_book else 0.0
                slip_score = (r["_sort"] * cat_mult) + hist_bonus + dvp_bonus + book_bonus

                r_copy = dict(r)
                r_copy["_slip_score"] = slip_score
                r_copy["_has_book"] = has_book
                r_copy["Cat Win%"] = f"{cat_wr:.1f}%"
                pool.append(r_copy)
            pool.sort(key=lambda x: (x["_has_book"], x["_slip_score"]), reverse=True)
            return pool

        scored_pool = build_parlay_pool(60.0, 60.0, 0.60)
        tier_used = "🎯 60.0%+ Core Target Mode"
        if len(scored_pool) < 2:
            scored_pool = build_parlay_pool(56.5, 60.0, 0.50)
            tier_used = "🛡️ Protected Light-Slate Mode (58.5%+ Sharp Consensus)"

        shared_nba_cands.extend(scored_pool)
        selected_legs, used_players = [], set()
        for cand in scored_pool:
            p_nm = cand["Player"]
            if p_nm in used_players:
                continue
            tm_a = str(cand.get("Team", "")).strip()
            opp_a = str(cand.get("Opponent", "")).strip()
            game_pair = "-".join(sorted([tm_a, opp_a])) if (tm_a and opp_a) else p_nm
            cand["_game_pair"] = game_pair
            used_players.add(p_nm)
            selected_legs.append(cand)

        slip1, slip2 = [], []
        s1_games, s2_games = set(), set()
        for leg in selected_legs:
            gp = leg["_game_pair"]
            if len(slip1) < 2 and gp not in s1_games:
                slip1.append(leg)
                s1_games.add(gp)
            elif len(slip2) < 2 and gp not in s2_games:
                slip2.append(leg)
                s2_games.add(gp)

        st.caption(f"{tier_used} • **{int(len(slip1)==2) + int(len(slip2)==2)} Active 2-Man Power Slip(s)**")

        if len(slip1) == 2:
            p1_hit = calc_slip_hit_summary([x["_sort"] for x in slip1], 2)
            st.markdown(f"**1️⃣ NBA 2-Man Power #1 (3x • $50 / 2u -> $150)** — {p1_hit}")
            disp1 = pd.DataFrame(slip1).drop(columns=["_sort", "_slip_score", "_has_book", "_game_pair"], errors="ignore")
            st.dataframe(disp1, use_container_width=True, hide_index=True)

        if len(slip2) == 2:
            p2_hit = calc_slip_hit_summary([x["_sort"] for x in slip2], 2)
            st.markdown(f"**2️⃣ NBA 2-Man Power #2 (3x • $50 / 2u -> $150)** — {p2_hit}")
            disp2 = pd.DataFrame(slip2).drop(columns=["_sort", "_slip_score", "_has_book", "_game_pair"], errors="ignore")
            st.dataframe(disp2, use_container_width=True, hide_index=True)

        if len(slip1) < 2:
            st.info("🛑 Fewer than 2 separate NBA games met the strict non-Tough DvP threshold today — sitting out ($0 risked) to protect bankroll.")

    st.divider()
    st.header("💵 Multi-Sport Bankroll & W/L Tracker ($25 / Slip)")
    if os.path.exists("pick_history.csv") and os.path.getsize("pick_history.csv") > 5:
        _ph = pd.read_csv("pick_history.csv")
        if "SPORT" not in _ph.columns:
            _ph["SPORT"] = "NBA"
        _graded_ph = _ph[_ph["Result"].astype(str).str.upper().isin(["WIN", "LOSS"])].copy() if "Result" in _ph.columns else pd.DataFrame()
        if not _graded_ph.empty:
            split_rows = []
            for sp_name, grp in _graded_ph.groupby("SPORT"):
                w_cnt = int((grp["Result"].astype(str).str.upper() == "WIN").sum())
                l_cnt = int((grp["Result"].astype(str).str.upper() == "LOSS").sum())
                tot = w_cnt + l_cnt
                wr = round((w_cnt / max(1, tot)) * 100.0, 1)
                split_rows.append({"Sport": f"🏀 {sp_name}" if sp_name=="NBA" else (f"🏈 {sp_name}" if sp_name=="NFL" else f"🎮 {sp_name}"), "Graded Legs": tot, "Wins": w_cnt, "Losses": l_cnt, "Win Rate": f"{wr}%"})
            st.subheader("📊 Individual Prop W/L Split by Sport")
            st.dataframe(pd.DataFrame(split_rows), use_container_width=True, hide_index=True)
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
            for s in ["PTS", "REB", "AST", "PRA", "PA", "PR", "RA"]:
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
    render_sport_wl_banner("NFL", "🏈 NFL")
    st.header("🏈 NFL Player Props & Depth-Chart Matchup Engine")
    st.caption("Tracks active QB1 (auto-promoting QB2 if QB1 is OUT), WR1, WR2, RB1 (+ split-carry RB2), TE1, TE2 & K1 across all 13 categories")

    nfl_logs, nfl_odds = load_nfl_data()
    out_set = set()
    if os.path.exists("injuries_out.csv") and os.path.getsize("injuries_out.csv") > 5:
        _out_df = pd.read_csv("injuries_out.csv")
        if "PLAYER_NAME" in _out_df.columns:
            out_set = set(_out_df["PLAYER_NAME"].dropna().astype(str).str.strip().str.lower())

    if nfl_odds.empty or nfl_logs.empty:
        st.info("No active NFL lines loaded yet. Run `fetch_nfl_odds.py` in Terminal to pull live cross-book NFL props.")
    else:
        roles_map = build_active_nfl_depth_chart(nfl_logs, out_set)
        dvp_map = build_nfl_dvp_multipliers(nfl_logs)
        p_col = "PLAYER_NAME" if "PLAYER_NAME" in nfl_logs.columns else "player_display_name"

        nfl_rows = []
        if "COMMENCE_TIME" in nfl_odds.columns:
            nfl_odds = nfl_odds[nfl_odds["COMMENCE_TIME"].apply(is_unstarted_cst)]
        for _, orow in nfl_odds.iterrows():
            p_name = str(orow["PLAYER_NAME"]).strip()
            r_info = roles_map.get(p_name.lower())
            if not r_info:
                continue  # Strictly filter to active QB1/QB2, WR1-2, RB1/Split RB2, TE1-2, and K1

            st_code = str(orow["STAT"]).strip()
            line_val = float(orow["LINE"])
            mkt_line = float(orow.get("MARKET_LINE", line_val))
            sh_over = float(orow.get("SHARP_OVER_PROB", 50.0))
            g_tot = float(orow.get("GAME_TOTAL", 45.5))
            sprd = float(orow.get("SPREAD", 0.0))
            game_str = str(orow.get("GAME", ""))

            parts_g = game_str.split(" @ ")
            away_abbr = nfl_abbr_map.get(parts_g[0].strip(), "") if len(parts_g) == 2 else ""
            home_abbr = nfl_abbr_map.get(parts_g[1].strip(), "") if len(parts_g) == 2 else ""
            tm_abbr = r_info.get("team", "")
            opp_abbr = away_abbr if tm_abbr == home_abbr else home_abbr
            tm_spread = sprd if tm_abbr == home_abbr else -sprd

            p_sub = nfl_logs[nfl_logs[p_col].astype(str).str.lower() == p_name.lower()]
            res = project_nfl_player_stat(
                p_sub, st_code, line_val, r_info,
                game_total=g_tot, spread=tm_spread, sharp_over_prob=sh_over,
                opp_team=opp_abbr, home_team=home_abbr, dvp_map=dvp_map
            )
            if not res:
                continue

            lean = res["Lean"]
            book_side_prob = sh_over if lean == "OVER" else round(100.0 - sh_over, 1)
            line_gap = abs(line_val - mkt_line)
            has_book_edge = (sh_over != 50.0) and (book_side_prob >= 54.5 or line_gap >= 0.5)
            sig_str = f"🔥 Book Edge ({book_side_prob:.1f}%)" if has_book_edge else "📊 Model Edge"
            edge_rank = (book_side_prob if has_book_edge else 0.0) + (line_gap * 3.0)

            nfl_rows.append({
                "Player": p_name,
                "Role": res["Role"],
                "Team": tm_abbr,
                "Matchup": game_str,
                "Stat": st_code,
                "Pick": lean,
                "PrizePicks Line": line_val,
                "Market Line": mkt_line,
                "Proj": res["Proj"],
                "Win Prob": f"{res['WinProb']:.1f}%", "L10 Hit": res.get("HitRate", "-"),
                "Market Signal": sig_str,
                "Matchup Context": res["Note"],
                "_prob": res["WinProb"],
                "_has_book": 1 if has_book_edge else 0,
                "_edge_rank": edge_rank
            })

        if not nfl_rows:
            st.info("No matching active depth-chart NFL props found on today's board.")
        else:
            ndf = pd.DataFrame(nfl_rows).sort_values(by=["_has_book", "_prob"], ascending=[False, False])

            # 1. Recommended NFL Consistency Slip (2-Man / 3-Man Power, >= 61.5% Win Prob, proven 60%+ core stats or Sharp Book Edge, max 1 per team)
            noisy_stats = {"REC_YDS", "PASS_ATT", "PASS_COMP"}
            verified_ndf = ndf[((~ndf["Stat"].isin(noisy_stats)) | (ndf["_has_book"] == 1)) & (~ndf["Matchup Context"].str.contains("Tough", case=False, na=False))]
            cand_nfl = verified_ndf[verified_ndf["_prob"] >= 61.5].drop_duplicates(subset=["Player"])
            if len(cand_nfl) < 2:
                cand_nfl = verified_ndf[verified_ndf["_prob"] >= 60.0].drop_duplicates(subset=["Player"])
            slip_rows, game_seen = [], set()
            for _, sr in cand_nfl.iterrows():
                gm_key = str(sr["Matchup"]).strip()
                if gm_key in game_seen:
                    continue
                game_seen.add(gm_key)
                slip_rows.append(sr)
            nfl_slip = pd.DataFrame(slip_rows)
            if len(nfl_slip) >= 2:
                st.subheader("🎟️ Recommended NFL 2-Man Power Slips ($50 / 2u Each)")
                _s1 = nfl_slip.iloc[0:2]
                _p2_1 = calc_slip_hit_summary(_s1["_prob"].tolist(), 2)
                st.markdown(f"**1️⃣ NFL 2-Man Power #1 (3x • $50 / 2u -> $150)** — {_p2_1}")
                st.dataframe(_s1.drop(columns=["_prob", "_has_book", "_edge_rank"]), use_container_width=True, hide_index=True)
                if len(nfl_slip) >= 4:
                    _s2 = nfl_slip.iloc[2:4]
                    _p2_2 = calc_slip_hit_summary(_s2["_prob"].tolist(), 2)
                    st.markdown(f"**2️⃣ NFL 2-Man Power #2 (3x • $50 / 2u -> $150)** — {_p2_2}")
                    st.dataframe(_s2.drop(columns=["_prob", "_has_book", "_edge_rank"]), use_container_width=True, hide_index=True)

            # 2. 🔥 Book Edge Discrepancies (Sorted Top-Down by Biggest Discrepancy)
            book_nfl = ndf[ndf["_has_book"] == 1].sort_values(by="_edge_rank", ascending=False)
            if not book_nfl.empty:
                st.subheader(f"🔥 NFL Sharp Book Edge Discrepancies ({len(book_nfl)} Props)")
                st.dataframe(book_nfl.drop(columns=["_prob", "_has_book", "_edge_rank"]), use_container_width=True, hide_index=True)

            # 3. Full Active Depth-Chart NFL Board
            st.subheader(f"📋 Full Active Depth-Chart NFL Projections ({len(ndf)} Props)")
            st.dataframe(ndf.drop(columns=["_prob", "_has_book", "_edge_rank"]), use_container_width=True, hide_index=True)

with tab_cs2:
    render_sport_wl_banner("CS2", "🎮 CS2")
    st.header("🎮 CS2 Player Props & Automatic BO3 Map Veto Engine")
    st.caption("Auto-synced with live PrizePicks CS2 lines & BO3 Map Veto pool weights")

    cs2_matches = pd.read_csv("cs2_matches.csv") if (os.path.exists("cs2_matches.csv") and os.path.getsize("cs2_matches.csv") > 5) else pd.DataFrame()
    cs2_tmaps = pd.read_csv("cs2_team_maps.csv") if (os.path.exists("cs2_team_maps.csv") and os.path.getsize("cs2_team_maps.csv") > 5) else pd.DataFrame()
    cs2_pmaps = pd.read_csv("cs2_player_maps.csv") if (os.path.exists("cs2_player_maps.csv") and os.path.getsize("cs2_player_maps.csv") > 5) else pd.DataFrame()
    cs2_odds = pd.read_csv("cs2_odds.csv") if (os.path.exists("cs2_odds.csv") and os.path.getsize("cs2_odds.csv") > 5) else pd.DataFrame()

    if cs2_odds.empty:
        st.info("No active PrizePicks CS2 lines loaded yet. Run `fetch_cs2_chrome.py` in Terminal to sync live lines.")
    else:
        cs2_rows = []
        for _, orow in cs2_odds.iterrows():
            p_name = str(orow["PLAYER_NAME"]).strip()
            t_name = str(orow.get("TEAM", "")).strip()
            st_code = str(orow["STAT"]).strip()
            line_val = float(orow["LINE"])
            match_lbl = f"{t_name} vs {orow.get('MATCHUP', '')}"

            # Match player & team map profiles if available, otherwise use neutral 8-map baseline
            p_match = cs2_pmaps[cs2_pmaps["PLAYER_NAME"].str.lower() == p_name.lower()] if not cs2_pmaps.empty else pd.DataFrame()
            if p_match.empty:
                p_match = pd.DataFrame([{"PLAYER_ID": 0, "PLAYER_NAME": p_name, "TEAM_ID": 0, "MAP": mp, "MAPS_PLAYED": 5, "MAP_KPR": 0.68, "MAP_HS_PCT": 48.5, "OVERALL_KPR": 0.68, "OVERALL_HS_PCT": 48.5, "MAP_RATING_MULT": 1.0} for mp in ACTIVE_MAPS])
                cs2_pmaps = pd.concat([cs2_pmaps, p_match], ignore_index=True)

            tid = abs(hash(t_name.lower())) % 100000
            opp_clean = str(orow.get("MATCHUP", "")).replace(" MAPS 1-2", "").strip().lower()
            oid = abs(hash(opp_clean)) % 100000 if opp_clean else 0

            opp_clean_name = str(orow.get("MATCHUP", "")).replace(" MAPS 1-2", "").strip()
            res = calculate_cs2_projection(p_name, tid, oid, st_code, line_val, cs2_tmaps, cs2_pmaps, all_odds_df=cs2_odds, team_name=t_name, opp_name=opp_clean_name)
            if res:
                st_cst_str = str(orow.get("START_TIME", "")).strip()
                cs2_rows.append({
                    "Player": p_name,
                    "Team": t_name,
                    "Matchup": match_lbl,
                    "Start (CST)": st_cst_str,
                    "Stat": st_code,
                    "Pick": res["Lean"],
                    "PrizePicks Line": line_val,
                    "Proj": res["Proj"],
                    "Win Prob": f"{res['WinProb']:.1f}%",
                    "Predicted Veto": res["Veto"],
                    "Map Pool Fit": res["MapNote"],
                    "_prob": res["WinProb"],
                    "_start": st_cst_str
                })

        if cs2_rows:
            cs2_df = pd.DataFrame(cs2_rows).sort_values(by="_prob", ascending=False)
            t20_rows, t20_team_cnt = [], {}
            for _, r20 in cs2_df.iterrows():
                tm20 = str(r20["Team"]).strip()
                if t20_team_cnt.get(tm20, 0) >= 2:
                    continue
                t20_team_cnt[tm20] = t20_team_cnt.get(tm20, 0) + 1
                t20_rows.append(r20)
                if len(t20_rows) >= 20:
                    break
            top20_cs2 = pd.DataFrame(t20_rows) if t20_rows else cs2_df.head(20)
            st.subheader(f"🔥 Top 20 CS2 Projections ({len(cs2_df)} Live PrizePicks Lines)")
            st.dataframe(top20_cs2.drop(columns=["_prob", "_start"]), use_container_width=True, hide_index=True)

            # Overnight CS2 Parlay Window: resets daily at 5:00 PM CST and includes matches from 5:00 PM CST through 2:00 PM CST next day
            now_c = datetime.now(ZoneInfo("America/Chicago"))
            if now_c.hour >= 17:
                win_start = now_c.replace(hour=17, minute=0, second=0, microsecond=0)
            else:
                win_start = (now_c - timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0)
            win_end = (win_start + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)

            def in_overnight_window(ts_str):
                if not ts_str or ts_str == "nan":
                    return True
                try:
                    dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/Chicago"))
                    return win_start <= dt <= win_end
                except Exception:
                    return True

            overnight_df = cs2_df[cs2_df["_start"].apply(in_overnight_window)]
            cand_cs2 = overnight_df[overnight_df["_prob"] >= 60.0].drop_duplicates(subset=["Player"])
            filtered_slip, team_cnt = [], {}
            for _, sr in cand_cs2.iterrows():
                tm_k = str(sr["Team"]).strip()
                if team_cnt.get(tm_k, 0) >= 1:
                    continue
                team_cnt[tm_k] = team_cnt.get(tm_k, 0) + 1
                filtered_slip.append(sr)
            elite_cs2 = pd.DataFrame(filtered_slip)
            st.caption(f"🌙 **Overnight CS2 Slip Window:** `{win_start.strftime('%b %d, 5:00 PM')}` ➔ `{win_end.strftime('%b %d, 2:00 PM CST')}` (Resets daily at 5:00 PM CST)")
            if len(elite_cs2) >= 2:
                n_c = 6 if len(elite_cs2) >= 6 else (5 if len(elite_cs2) == 5 else (4 if len(elite_cs2) == 4 else 2))
                fmt_c = {6: "6-Man Flex", 5: "5-Man Flex", 4: "4-Power", 2: "2-Power"}[n_c]
                st.subheader(f"🎟️ Recommended Overnight CS2 Slip ({fmt_c})")
                st.dataframe(elite_cs2.head(n_c).drop(columns=["_prob", "_start"]), use_container_width=True, hide_index=True)
            else:
                st.info("No 60.0%+ CS2 props currently scheduled inside the 5:00 PM ➔ 2:00 PM CST overnight window.")
# redeploy Sun Dec 13 00:38:38 CST 2026

with tab_lol:
    render_sport_wl_banner("LOL", "🏆 League of Legends")
    st.header("🏆 League of Legends Overnight / Morning Edge Engine (LCK • LPL • LEC)")
    st.caption("Strict Maps 1–2 Kills, Creeps (CS) & Assists • 60.0%+ Minimum Win Prob • Max 1 Player Per Team ($50 / 2u 2-Man Power)")
    if os.path.exists("lol_odds.csv") and os.path.getsize("lol_odds.csv") > 5:
        ldf = pd.read_csv("lol_odds.csv")
        if "Start Time" in ldf.columns:
            ldf = ldf[ldf["Start Time"].apply(is_unstarted_cst)]
        if ldf.empty:
            st.info("⏸️ League of Legends is currently in winter off-season (or no unstarted Maps 1–2 lines posted). Automatically activates when LCK/LPL splits start.")
        else:
            tm_kills = ldf[ldf["StatRaw"].str.contains("Kill", case=False, na=False)].groupby("Team")["Line"].mean().to_dict()
            l_rows = []
            for _, r in ldf.iterrows():
                sr = str(r["StatRaw"]).lower()
                scode = "MAPS_1_2_KILLS" if "kill" in sr else ("MAPS_1_2_CS" if ("cs" in sr or "creep" in sr) else ("MAPS_1_2_ASSISTS" if "assist" in sr else ""))
                if not scode:
                    continue
                res = project_lol_prop(r["Player"], r["Team"], r["Opponent"], scode, r["Line"], tm_kills.get(r["Team"], 7.5), tm_kills.get(r["Opponent"], 7.5))
                if res:
                    l_rows.append({"Player": r["Player"], "Team": r["Team"], "Opponent": r["Opponent"], "Start Time": r["Start Time"], "Stat": scode, "Pick": res["Lean"], "Line": r["Line"], "Proj": res["Proj"], "Win Prob": f"{res['WinProb']:.1f}%", "Matchup Note": res["Note"], "_prob": res["WinProb"]})
            if l_rows:
                out_l = pd.DataFrame(l_rows).sort_values(by="_prob", ascending=False)
                elite_l = out_l[out_l["_prob"] >= 60.0].drop_duplicates(subset=["Team"])
                if len(elite_l) >= 2:
                    _sl1 = elite_l.iloc[0:2]
                    st.subheader(f"🎟️ Recommended LoL 2-Man Power ($50 / 2u -> $150) — {calc_slip_hit_summary(_sl1['_prob'].tolist(), 2)}")
                    st.dataframe(_sl1.drop(columns=["_prob"]), use_container_width=True, hide_index=True)
                else:
                    st.info("🛑 Fewer than 2 LoL plays cleared 60.0% Win Prob — sitting out ($0 risked).")
                st.dataframe(out_l.drop(columns=["_prob"]), use_container_width=True, hide_index=True)
    else:
        st.info("⏸️ League of Legends off-season — run `fetch_esports_chrome.py` once LCK/LPL matches go live.")

with tab_val:
    render_sport_wl_banner("VALORANT", "🎯 Valorant")
    st.header("🎯 Valorant VCT Edge Engine (Maps 1–2 Kills & First Bloods)")
    st.caption("Duelist Engagement & BO3 Map-Pool Model • 60.0%+ Minimum Win Prob • Max 1 Player Per Team ($50 / 2u 2-Man Power)")
    if os.path.exists("valorant_odds.csv") and os.path.getsize("valorant_odds.csv") > 5:
        vdf = pd.read_csv("valorant_odds.csv")
        if "Start Time" in vdf.columns:
            vdf = vdf[vdf["Start Time"].apply(is_unstarted_cst)]
        if vdf.empty:
            st.info("⏸️ Valorant VCT is currently in off-season (or no unstarted Maps 1–2 lines posted). Automatically activates when VCT matches start.")
        else:
            tm_vk = vdf[vdf["StatRaw"].str.contains("Kill", case=False, na=False)].groupby("Team")["Line"].mean().to_dict()
            v_rows = []
            for _, r in vdf.iterrows():
                sr = str(r["StatRaw"]).lower()
                scode = "MAPS_1_2_FIRST_BLOODS" if "first" in sr else ("MAPS_1_2_KILLS" if "kill" in sr else "")
                if not scode:
                    continue
                res = project_valorant_prop(r["Player"], r["Team"], r["Opponent"], scode, r["Line"], tm_vk.get(r["Team"], 29.5), tm_vk.get(r["Opponent"], 29.5))
                if res:
                    v_rows.append({"Player": r["Player"], "Team": r["Team"], "Opponent": r["Opponent"], "Start Time": r["Start Time"], "Stat": scode, "Pick": res["Lean"], "Line": r["Line"], "Proj": res["Proj"], "Win Prob": f"{res['WinProb']:.1f}%", "Matchup Note": res["Note"], "_prob": res["WinProb"]})
            if v_rows:
                out_v = pd.DataFrame(v_rows).sort_values(by="_prob", ascending=False)
                elite_v = out_v[out_v["_prob"] >= 60.0].drop_duplicates(subset=["Team"])
                if len(elite_v) >= 2:
                    _sv1 = elite_v.iloc[0:2]
                    st.subheader(f"🎟️ Recommended Valorant 2-Man Power ($50 / 2u -> $150) — {calc_slip_hit_summary(_sv1['_prob'].tolist(), 2)}")
                    st.dataframe(_sv1.drop(columns=["_prob"]), use_container_width=True, hide_index=True)
                else:
                    st.info("🛑 Fewer than 2 Valorant plays cleared 60.0% Win Prob — sitting out ($0 risked).")
                st.dataframe(out_v.drop(columns=["_prob"]), use_container_width=True, hide_index=True)
    else:
        st.info("⏸️ Valorant VCT off-season — run `fetch_esports_chrome.py` once VCT matches go live.")

with tab_nhl:
    with st.expander("💰 NHL Moneylines, Puck Lines & Totals (No-Vig Fair Probabilities)", expanded=True):
        _ngl = pd.read_csv("nhl_game_lines.csv") if (os.path.exists("nhl_game_lines.csv") and os.path.getsize("nhl_game_lines.csv") > 5) else pd.DataFrame()
        if not _ngl.empty and "Start (CST)" in _ngl.columns:
            _today_n = datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
            _ngl = _ngl[_ngl["Start (CST)"].astype(str).str.startswith(_today_n) & _ngl["Start (CST)"].apply(is_unstarted_cst)]
        if _ngl.empty:
            st.caption("No unstarted same-day NHL game lines left today — click 🔄 Refresh All Models & Odds tomorrow.")
        else:
            st.dataframe(_ngl.drop(columns=["_ev"], errors="ignore"), use_container_width=True, hide_index=True)

    render_sport_wl_banner("NHL", "🏒 NHL")
    st.header("🏒 NHL Cross-Book Sharp Edge Engine (SOG • Points • Goals • Assists • Saves)")
    st.caption("PrizePicks vs. DraftKings & FanDuel Sharp Consensus • Strict 60.0%+ Minimum Win Prob • 1 Player Per Game ($50 / 2u 2-Man Power)")
    if os.path.exists("nhl_live_odds.csv") and os.path.getsize("nhl_live_odds.csv") > 5:
        nhl_df = pd.read_csv("nhl_live_odds.csv")
        if "COMMENCE_TIME" in nhl_df.columns:
            nhl_df = nhl_df[nhl_df["COMMENCE_TIME"].apply(is_unstarted_cst)]
        if nhl_df.empty:
            st.info("No unstarted NHL games remaining today — click 🔄 Refresh All Models & Odds tomorrow morning.")
        else:
            nhl_tmap, nhl_pmap = load_nhl_context()
            nhl_rows = []
            for _, nrow in nhl_df.iterrows():
                res = project_nhl_prop(
                    nrow["PLAYER_NAME"], nrow["STAT"], nrow["LINE"],
                    nrow.get("MARKET_LINE", nrow["LINE"]),
                    nrow.get("SHARP_OVER_PROB", 50.0),
                    nrow.get("GAME_TOTAL", 6.0),
                    matchup=str(nrow.get("GAME", "")),
                    t_map=nhl_tmap, p_map=nhl_pmap
                )
                if res:
                    nhl_rows.append({
                        "Player": nrow["PLAYER_NAME"],
                        "Matchup": nrow["GAME"],
                        "Start (CST)": str(nrow.get("COMMENCE_TIME", "")),
                        "Stat": nrow["STAT"],
                        "Market Edge": res["Badge"],
                        "Pick": res["Lean"],
                        "Line": nrow["LINE"],
                        "Proj": res["Proj"],
                        "Win Prob": f"{res['WinProb']:.1f}%",
                        "Environment": res["Env"],
                        "_prob": res["WinProb"],
                        "_has_book": res["HasBook"], "_soft_def": res.get("SoftDef", 0), "_tight_def": res.get("TightDef", 0)
                    })
            if nhl_rows:
                ndf_nhl = pd.DataFrame(nhl_rows).sort_values(by=["_soft_def", "_has_book", "_prob"], ascending=[False, False, False])
                cand_nhl = ndf_nhl[ndf_nhl["_prob"] >= 60.0].drop_duplicates(subset=["Player"])
                shared_nhl_cands.extend(cand_nhl.to_dict("records"))
                slip_nhl, games_nhl = [], set()
                for _, sr in cand_nhl.iterrows():
                    gm = str(sr["Matchup"]).strip()
                    if gm in games_nhl:
                        continue
                    games_nhl.add(gm)
                    slip_nhl.append(sr)
                if len(slip_nhl) >= 2:
                    s_df = pd.DataFrame(slip_nhl)
                    st.subheader("🎟️ Recommended NHL 2-Man Power Slips ($50 / 2u Each • 1 Player Per Game)")
                    _ns1 = s_df.iloc[0:2]
                    st.markdown(f"**1️⃣ NHL 2-Man Power #1 (3x • $50 / 2u -> $150)** — {calc_slip_hit_summary(_ns1['_prob'].tolist(), 2)}")
                    st.dataframe(_ns1.drop(columns=["_prob", "_has_book", "_soft_def", "_tight_def"], errors="ignore"), use_container_width=True, hide_index=True)
                    if len(s_df) >= 4:
                        _ns2 = s_df.iloc[2:4]
                        st.markdown(f"**2️⃣ NHL 2-Man Power #2 (3x • $50 / 2u -> $150)** — {calc_slip_hit_summary(_ns2['_prob'].tolist(), 2)}")
                        st.dataframe(_ns2.drop(columns=["_prob", "_has_book", "_soft_def", "_tight_def"], errors="ignore"), use_container_width=True, hide_index=True)
                else:
                    st.info("🛑 Fewer than 2 separate NHL games cleared 60.0% Win Prob today — sitting out ($0 risked).")
                st.subheader(f"📋 Full NHL Cross-Book Edge Board ({len(ndf_nhl)} Props)")
                st.dataframe(ndf_nhl.drop(columns=["_prob", "_has_book", "_soft_def", "_tight_def"], errors="ignore"), use_container_width=True, hide_index=True)
    else:
        st.info("Click 🔄 Refresh All Models & Odds at the top to load today's cross-book NHL lines.")

st.divider()

if not shared_nba_cands and "edge_rows" in dir():
    shared_nba_cands = [r for r in edge_rows if r.get("_sort", 0) >= 60.0 and "Tough" not in str(r.get("DvP", ""))]
if not shared_nhl_cands and "ndf_nhl" in dir() and not ndf_nhl.empty:
    shared_nhl_cands = ndf_nhl[(ndf_nhl["_prob"] >= 60.0) & ((ndf_nhl["Stat"].isin(["PTS", "SAVES"])) | ((ndf_nhl["Stat"] == "SOG") & ((ndf_nhl["_soft_def"] == 1) | (ndf_nhl["_has_book"] == 1) | (ndf_nhl["Pick"] == "UNDER"))) | (ndf_nhl["_has_book"] == 1))].to_dict("records")

with top_combo_slot:
    st.header("🔥 Cross-Sport NBA + NHL 4-Man Power Builder (10x • $25 / 1u -> $250)")
    st.caption("Combines your highest-conviction 60.0%+ NBA & NHL plays • Strictly 1 player per game (full 10x payout) • Break-even is 10.0%")

    _nba_4, _nhl_4 = [], []
    _seen_g4, _seen_p4 = set(), set()

    for _r in sorted(shared_nba_cands, key=lambda x: (x.get("_has_book", 0), x.get("_sort", 0)), reverse=True):
        _pn = str(_r.get("Player", "")).strip()
        _gp = str(_r.get("_game_pair", f"{_r.get('Team','')}-{_r.get('Opponent','')}")).strip()
        if _pn in _seen_p4 or f"NBA_{_gp}" in _seen_g4:
            continue
        _seen_p4.add(_pn)
        _seen_g4.add(f"NBA_{_gp}")
        _nba_4.append({
            "Sport": "🏀 NBA",
            "Player": _pn,
            "Matchup": f"{_r.get('Team','')} vs {_r.get('Opponent','')}",
            "Stat": _r.get("Stat", ""),
            "Market Edge": _r.get("Market Edge", ""),
            "Pick": _r.get("Pick", ""),
            "Line": _r.get("Line", ""),
            "Proj": _r.get("Proj", ""),
            "Win Prob": _r.get("Win Prob", ""),
            "_p": float(_r.get("_sort", 60.0))
        })

    for _r in sorted(shared_nhl_cands, key=lambda x: (x.get("_has_book", 0), x.get("_prob", 0)), reverse=True):
        _pn = str(_r.get("Player", "")).strip()
        _gm = str(_r.get("Matchup", "")).strip()
        if _pn in _seen_p4 or f"NHL_{_gm}" in _seen_g4:
            continue
        _seen_p4.add(_pn)
        _seen_g4.add(f"NHL_{_gm}")
        _nhl_4.append({
            "Sport": "🏒 NHL",
            "Player": _pn,
            "Matchup": _gm,
            "Stat": _r.get("Stat", ""),
            "Market Edge": _r.get("Market Edge", ""),
            "Pick": _r.get("Pick", ""),
            "Line": _r.get("Line", ""),
            "Proj": _r.get("Proj", ""),
            "Win Prob": _r.get("Win Prob", ""),
            "_p": float(_r.get("_prob", 60.0))
        })

    # Prioritize balanced 2 NBA + 2 NHL legs, then fill any remaining slot from top available 60.0%+ plays
    def assemble_cross_4man(nba_pool, nhl_pool, used_p_global):
        slip = []
        used_g = set()
        combined = sorted(
            nba_pool + nhl_pool,
            key=lambda x: (1 if "Book Edge" in str(x.get("Market Edge", "")) else 0, x["_p"]),
            reverse=True
        )
        for item in combined:
            if len(slip) == 4:
                break
            g_key = f"{item['Sport']}_{item['Matchup']}"
            if item["Player"] in used_p_global or g_key in used_g:
                continue
            slip.append(item)
            used_p_global.add(item["Player"])
            used_g.add(g_key)
        return slip

    _used_players_4 = set()
    _slip4_1 = assemble_cross_4man(_nba_4, _nhl_4, _used_players_4)
    _slip4_2 = assemble_cross_4man(_nba_4, _nhl_4, _used_players_4)

    if len(_slip4_1) == 4:
        _p4_1_hit = calc_slip_hit_summary([x["_p"] for x in _slip4_1], 4)
        st.subheader(f"1️⃣ Cross-Sport NBA + NHL 4-Man Power #1 (10x • $25 / 1u -> $250) — {_p4_1_hit}")
        st.dataframe(pd.DataFrame(_slip4_1).drop(columns=["_p"]), use_container_width=True, hide_index=True)

    if len(_slip4_2) == 4:
        _p4_2_hit = calc_slip_hit_summary([x["_p"] for x in _slip4_2], 4)
        st.subheader(f"2️⃣ Cross-Sport NBA + NHL 4-Man Power #2 (10x • $25 / 1u -> $250) — {_p4_2_hit}")
        st.dataframe(pd.DataFrame(_slip4_2).drop(columns=["_p"]), use_container_width=True, hide_index=True)

    if len(_slip4_1) < 4:
        st.info(f"🛑 Only {len(_slip4_1)}/4 separate NBA + NHL games cleared the strict 60.0% bar today — sitting out the 4-Man Power ($0 risked).")
