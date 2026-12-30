import os, glob, math, requests, pandas as pd, tomllib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

tz = ZoneInfo("America/Chicago")
now_utc = datetime.now(timezone.utc)
now_cst = now_utc.astimezone(tz)
today_cst = now_cst.strftime("%Y-%m-%d")

secrets_path = (
    ".streamlit/secrets.toml"
    if os.path.exists(".streamlit/secrets.toml")
    else "/Users/rasheedwhiters/nba_project/.streamlit/secrets.toml"
)
ODDS_KEY = ""
if os.path.exists(secrets_path):
    ODDS_KEY = tomllib.load(open(secrets_path, "rb")).get("ODDS_API_KEY", "").strip()

BOOK_WEIGHTS = {
    "pinnacle": 3.0,
    "circa": 2.5,
    "fanduel": 1.2,
    "draftkings": 1.1,
    "betmgm": 1.0,
    "caesars": 1.0,
    "espnbet": 1.0,
}
RETAIL_BOOKS = {"draftkings", "fanduel", "betmgm", "caesars", "espnbet"}
HCA_POINTS = 2.3
B2B_PENALTY = 1.8

def american_to_prob(odds):
    o = float(odds)
    return (100.0 / (o + 100.0)) if o > 0 else (abs(o) / (abs(o) + 100.0))

def power_devig(p1, p2):
    p1 = min(0.999, max(0.001, float(p1)))
    p2 = min(0.999, max(0.001, float(p2)))
    if p1 + p2 <= 1.0:
        tot = p1 + p2
        return (p1 / tot) * 100.0, (p2 / tot) * 100.0
    lo, hi = 1.0, 5.0
    for _ in range(36):
        mid = (lo + hi) * 0.5
        if (p1 ** mid) + (p2 ** mid) > 1.0:
            lo = mid
        else:
            hi = mid
    k = (lo + hi) * 0.5
    return (p1 ** k) * 100.0, (p2 ** k) * 100.0

def margin_to_win_prob(home_margin, sigma=11.5):
    return (0.5 * (1.0 + math.erf(home_margin / (sigma * math.sqrt(2.0))))) * 100.0

def load_team_ratings():
    for path in sorted(glob.glob("*team*.csv")):
        if "nhl" in path.lower() or "cs2" in path.lower() or os.path.getsize(path) <= 5:
            continue
        try:
            df = pd.read_csv(path)
            cols = {c.upper(): c for c in df.columns}
            name_col = cols.get("TEAM_NAME") or cols.get("TEAM")
            net_col = cols.get("NET_RATING") or cols.get("NETRTG")
            off_col = cols.get("OFF_RATING") or cols.get("ORTG")
            def_col = cols.get("DEF_RATING") or cols.get("DRTG")
            pace_col = cols.get("PACE")
            if name_col and (net_col or (off_col and def_col)):
                out = {}
                for _, r in df.iterrows():
                    tname = str(r[name_col]).strip().lower()
                    if not tname:
                        continue
                    net = float(r[net_col]) if (net_col and pd.notna(r[net_col])) else (float(r[off_col]) - float(r[def_col]))
                    pace = float(r[pace_col]) if (pace_col and pd.notna(r[pace_col])) else 99.5
                    ortg = float(r[off_col]) if (off_col and pd.notna(r[off_col])) else (114.0 + net * 0.5)
                    drtg = float(r[def_col]) if (def_col and pd.notna(r[def_col])) else (114.0 - net * 0.5)
                    out[tname] = (net, pace, ortg, drtg)
                if out:
                    return out
        except Exception:
            continue
    return {}

def match_rating(team_name, ratings):
    key = " ".join(str(team_name).strip().lower().replace("la clippers", "los angeles clippers").split())
    if key in ratings:
        return ratings[key]
    mascot = key.split()[-1] if key.split() else ""
    for k, v in ratings.items():
        k_norm = " ".join(k.strip().lower().replace("la clippers", "los angeles clippers").split())
        k_mascot = k_norm.split()[-1] if k_norm.split() else ""
        if mascot and k_mascot and mascot == k_mascot and len(mascot) >= 4:
            return v
    return None

def get_yesterday_nba_teams(api_key):
    yest = (now_cst - timedelta(days=1)).strftime("%Y-%m-%d")
    b2b = set()
    try:
        s = chr(47)
        scores_url = "https:" + s + s + ".".join(["api", "the-odds-api", "com"]) + s + "v4" + s + "sports" + s + "basketball_nba" + s + "scores"
        r = requests.get(scores_url, params={"apiKey": api_key, "daysFrom": 2}, timeout=10)
        if r.status_code == 200:
            for g in r.json():
                ct = str(g.get("commence_time", ""))
                if not ct:
                    continue
                g_date = datetime.fromisoformat(ct.replace("Z", "+00:00")).astimezone(tz).strftime("%Y-%m-%d")
                if g_date == yest:
                    b2b.add(str(g.get("home_team", "")).strip().lower())
                    b2b.add(str(g.get("away_team", "")).strip().lower())
    except Exception:
        pass
    return b2b


NBA_ABBR_TO_FULL = {
    "ATL": "atlanta hawks", "BOS": "boston celtics", "BKN": "brooklyn nets",
    "CHA": "charlotte hornets", "CHI": "chicago bulls", "CLE": "cleveland cavaliers",
    "DAL": "dallas mavericks", "DEN": "denver nuggets", "DET": "detroit pistons",
    "GSW": "golden state warriors", "HOU": "houston rockets", "IND": "indiana pacers",
    "LAC": "los angeles clippers", "LAL": "los angeles lakers", "MEM": "memphis grizzlies",
    "MIA": "miami heat", "MIL": "milwaukee bucks", "MIN": "minnesota timberwolves",
    "NOP": "new orleans pelicans", "NYK": "new york knicks", "OKC": "oklahoma city thunder",
    "ORL": "orlando magic", "PHI": "philadelphia 76ers", "PHX": "phoenix suns",
    "POR": "portland trail blazers", "SAC": "sacramento kings", "SAS": "san antonio spurs",
    "TOR": "toronto raptors", "UTA": "utah jazz", "WAS": "washington wizards",
}

def _player_meta_from_logs():
    meta = {}
    for path in sorted(glob.glob("*.csv")):
        low = path.lower()
        if "nhl" in low or "nfl" in low or "injur" in low or "odds" in low or os.path.getsize(path) <= 5:
            continue
        try:
            head = pd.read_csv(path, nrows=5)
            cols = {c.upper(): c for c in head.columns}
            if "PLAYER_NAME" in cols and "TEAM_ABBREVIATION" in cols and "MIN" in cols:
                df = pd.read_csv(path, usecols=[cols["PLAYER_NAME"], cols["TEAM_ABBREVIATION"], cols["MIN"]])
                df[cols["MIN"]] = pd.to_numeric(df[cols["MIN"]], errors="coerce").fillna(0.0)
                for pname, grp in df.groupby(cols["PLAYER_NAME"]):
                    ab = str(grp[cols["TEAM_ABBREVIATION"]].iloc[0]).strip().upper()
                    meta[str(pname).strip().lower()] = (NBA_ABBR_TO_FULL.get(ab, ab.lower()), float(grp[cols["MIN"]].head(15).mean()))
                if meta:
                    return meta
        except Exception:
            continue
    return meta

def load_nba_injuries():
    meta = _player_meta_from_logs()
    out = {}
    for path in sorted(glob.glob("*injur*.csv")):
        if os.path.getsize(path) <= 5:
            continue
        try:
            df = pd.read_csv(path)
            cols = {c.upper(): c for c in df.columns}
            p_col = cols.get("PLAYER_NAME") or cols.get("PLAYER")
            t_col = cols.get("TEAM") or cols.get("TEAM_NAME") or cols.get("TEAM_ABBR") or cols.get("TEAM_ABBREVIATION")
            s_col = cols.get("STATUS") or cols.get("INJURY_STATUS")
            if not p_col:
                continue
            default_st = "GTD" if "gtd" in path.lower() else "OUT"
            for _, r in df.iterrows():
                pname = str(r[p_col]).strip()
                if not pname or pname.lower() == "nan":
                    continue
                st_txt = str(r[s_col]).strip().upper() if (s_col and pd.notna(r[s_col])) else default_st
                tag = "OUT" if "OUT" in st_txt else ("GTD" if any(k in st_txt for k in ("GTD", "QUESTIONABLE", "DOUBTFUL")) else default_st)
                looked_team, looked_mpg = meta.get(pname.lower(), ("", 24.0))
                raw_tm = str(r[t_col]).strip().upper() if (t_col and pd.notna(r[t_col])) else ""
                tkey = NBA_ABBR_TO_FULL.get(raw_tm, raw_tm.lower()) if raw_tm else looked_team
                if not tkey:
                    continue
                imp = round(min(4.2, max(0.3, (looked_mpg - 12.0) * 0.14)), 2) if tag == "OUT" else 0.0
                out.setdefault(tkey, []).append((pname, tag, imp))
        except Exception:
            continue
    return out

def team_injury_impact(team_name, inj_map):
    full = str(team_name).strip().lower()
    hits = inj_map.get(full, [])
    out_pen = min(6.5, sum(v[2] for v in hits if v[1] == "OUT"))
    out_names = [v[0].split()[-1] for v in hits if v[1] == "OUT"]
    gtd_names = [v[0].split()[-1] for v in hits if v[1] == "GTD"]
    return round(out_pen, 2), out_names, gtd_names

def run():
    if not ODDS_KEY:
        print("ODDS_API_KEY missing in secrets.toml")
        return
    ratings = load_team_ratings()
    b2b_teams = get_yesterday_nba_teams(ODDS_KEY)
    inj_map = load_nba_injuries()
    s = chr(47)
    url = "https:" + s + s + ".".join(["api", "the-odds-api", "com"]) + s + "v4" + s + "sports" + s + "basketball_nba" + s + "odds"
    params = {
        "apiKey": ODDS_KEY,
        "regions": "us,eu",
        "markets": "h2h,spreads,totals",
        "bookmakers": ",".join(BOOK_WEIGHTS.keys()),
        "oddsFormat": "american",
    }
    r = requests.get(url, params=params, timeout=15)
    if r.status_code != 200:
        print(f"Odds API status {r.status_code}: {r.text[:160]}")
        return
    rows, clv_rows = [], []
    snap_ts = now_cst.strftime("%Y-%m-%d %H:%M")
    for g in r.json():
        ct_raw = str(g.get("commence_time", ""))
        if not ct_raw or ct_raw <= now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"):
            continue
        dt_cst = datetime.fromisoformat(ct_raw.replace("Z", "+00:00")).astimezone(tz)
        if dt_cst.strftime("%Y-%m-%d") != today_cst:
            continue
        ct_cst = dt_cst.strftime("%Y-%m-%d %H:%M")
        home, away = g.get("home_team", ""), g.get("away_team", "")
        matchup = f"{away} @ {home}"
        w_h_sum = w_a_sum = w_ml_tot = w_sp_sum = w_sp_tot = w_tot_sum = w_tot_n = 0.0
        best_home_ml = best_away_ml = best_home_spread = None
        sharp_tags = []
        for bm in g.get("bookmakers", []):
            bkey = str(bm.get("key", "")).lower()
            bname = bm.get("title", bkey)
            wt = BOOK_WEIGHTS.get(bkey, 1.0)
            if bkey in ("pinnacle", "circa") and bname not in sharp_tags:
                sharp_tags.append(bname)
            for mkt in bm.get("markets", []):
                mk = mkt.get("key")
                outs = {o.get("name"): o for o in mkt.get("outcomes", [])}
                if mk == "h2h" and home in outs and away in outs:
                    hp, ap = float(outs[home]["price"]), float(outs[away]["price"])
                    fh, fa = power_devig(american_to_prob(hp), american_to_prob(ap))
                    w_h_sum += fh * wt
                    w_a_sum += fa * wt
                    w_ml_tot += wt
                    if bkey in RETAIL_BOOKS or bkey in BOOK_WEIGHTS:
                        if best_home_ml is None or hp > best_home_ml[0]:
                            best_home_ml = (hp, bname)
                        if best_away_ml is None or ap > best_away_ml[0]:
                            best_away_ml = (ap, bname)
                elif mk == "spreads" and home in outs and away in outs:
                    pt, hp = float(outs[home].get("point", 0.0)), float(outs[home]["price"])
                    w_sp_sum += pt * wt
                    w_sp_tot += wt
                    if bkey in RETAIL_BOOKS or bkey in BOOK_WEIGHTS:
                        if best_home_spread is None or pt > best_home_spread[0] or (pt == best_home_spread[0] and hp > best_home_spread[1]):
                            best_home_spread = (pt, hp, bname)
                elif mk == "totals" and "Over" in outs:
                    w_tot_sum += float(outs["Over"].get("point", 0.0)) * wt
                    w_tot_n += wt
        if w_ml_tot == 0.0 or best_home_ml is None or best_away_ml is None:
            continue
        mkt_fair_h, mkt_fair_a = w_h_sum / w_ml_tot, w_a_sum / w_ml_tot
        cons_spread = round((w_sp_sum / w_sp_tot) * 2.0) / 2.0 if w_sp_tot > 0 else 0.0
        cons_total = round((w_tot_sum / w_tot_n) * 2.0) / 2.0 if w_tot_n > 0 else 0.0
        hr, ar = match_rating(home, ratings), match_rating(away, ratings)
        home_b2b, away_b2b = home.lower() in b2b_teams, away.lower() in b2b_teams
        h_pen, h_out, h_gtd = team_injury_impact(home, inj_map)
        a_pen, a_out, a_gtd = team_injury_impact(away, inj_map)
        mkt_wt = 0.88 if (h_gtd or a_gtd) else 0.70
        rest_adj = (-B2B_PENALTY if home_b2b else 0.0) + (B2B_PENALTY if away_b2b else 0.0) + (a_pen - h_pen)
        if hr and ar:
            proj_m = ((hr[0] - ar[0]) * (((hr[1] + ar[1]) * 0.5) / 100.0)) + HCA_POINTS + rest_adj
            model_sp = round((-proj_m) * 2.0) / 2.0
            sp_edge = round(cons_spread - model_sp, 1)
            fair_h = round((mkt_fair_h * 0.70) + (margin_to_win_prob(proj_m) * 0.30), 1)
            fair_a = round(100.0 - fair_h, 1)
            sp_pick = f"{home} {cons_spread:+g}" if sp_edge > 0 else f"{away} {-cons_spread:+g}"
            model_sp_str = f"{home} {model_sp:+g} ({sp_pick}, {abs(sp_edge):.1f} pt edge)" if abs(sp_edge) >= 0.5 else f"{home} {model_sp:+g} (In line)"
        else:
            fair_h, fair_a = round(mkt_fair_h, 1), round(mkt_fair_a, 1)
            model_sp_str = "Ratings CSV N/A"
        h_edge = round(fair_h - (american_to_prob(best_home_ml[0]) * 100.0), 1)
        a_edge = round(fair_a - (american_to_prob(best_away_ml[0]) * 100.0), 1)
        if h_edge >= a_edge:
            ml_lean, ml_edge_str, sort_ev = f"{home} ({int(best_home_ml[0]):+d} @ {best_home_ml[1]})", f"{h_edge:+.1f}% EV", h_edge
        else:
            ml_lean, ml_edge_str, sort_ev = f"{away} ({int(best_away_ml[0]):+d} @ {best_away_ml[1]})", f"{a_edge:+.1f}% EV", a_edge
        rest_flags = ([f"{away.split()[-1]} B2B"] if away_b2b else []) + ([f"{home.split()[-1]} B2B"] if home_b2b else [])
        sharp_note = "/".join(sharp_tags) if sharp_tags else "Retail"
        if rest_flags:
            sharp_note = f"{sharp_note} • {', '.join(rest_flags)}"
        best_sp_str = f"{home} {best_home_spread[0]:+g} ({int(best_home_spread[1]):+d} @ {best_home_spread[2]})" if best_home_spread else f"{home} {cons_spread:+g}"
        rows.append({
            "Start (CST)": ct_cst,
            "Matchup": matchup,
            "Fair ML (Away / Home)": f"{fair_a:.1f}% / {fair_h:.1f}%",
            "Take": (f"TAKE: {ml_lean}" if sort_ev >= 1.5 else f"PASS ({sort_ev:+.1f}% EV)"),
            "Best ML Edge": ml_lean,
            "ML EV": ml_edge_str,
            "Consensus Spread": f"{away} {-cons_spread:+g} | {home} {cons_spread:+g}",
            "Model Spread": model_sp_str,
            "Best Home Spread": best_sp_str,
            "O/U Total": cons_total,
            "Model Total": (
                (lambda raw_t: (
                    (lambda blend_t: (
                        f"{blend_t:.1f} ({'OVER' if blend_t > cons_total else 'UNDER'} {cons_total:g}, {abs(blend_t - cons_total):.1f} pt edge)"
                        if abs(blend_t - cons_total) >= 0.3
                        else f"{blend_t:.1f} (In line)"
                    ))(round(raw_t, 1))
                ))(
                    (((hr[2] + ar[3] - 114.0) + (ar[2] + hr[3] - 114.0)) * (((hr[1] + ar[1]) * 0.5) / 100.0))
                    - (1.2 if home_b2b else 0.0)
                    - (1.2 if away_b2b else 0.0)
                    - (0.65 * (locals().get("h_pen", 0.0) + locals().get("a_pen", 0.0)))
                )
                if (hr and ar and cons_total > 0)
                else "Ratings CSV N/A"
            ),
            "Pricing / Rest": sharp_note,
            "_ev": sort_ev,
        })
        clv_rows.append({"Snapshot (CST)": snap_ts, "Start (CST)": ct_cst, "Matchup": matchup, "Home Spread": cons_spread, "Fair Home ML %": fair_h, "Total": cons_total})
    out = pd.DataFrame(rows).sort_values(by="_ev", ascending=False) if rows else pd.DataFrame()
    if not out.empty:
        out.to_csv("nba_game_lines.csv", index=False)
    if clv_rows:
        clv_path = "nba_game_lines_clv.csv"
        new_clv = pd.DataFrame(clv_rows)
        if os.path.exists(clv_path) and os.path.getsize(clv_path) > 5:
            new_clv = pd.concat([pd.read_csv(clv_path), new_clv], ignore_index=True)
        new_clv.to_csv(clv_path, index=False)
    print(f"Saved {len(out)} games (ratings: {len(ratings)} teams) | Credits: {r.headers.get('x-requests-remaining')}")

if __name__ == "__main__":
    run()
