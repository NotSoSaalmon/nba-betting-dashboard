import os, math, requests, pandas as pd, tomllib
from datetime import datetime, timezone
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
HCA_GOALS = 0.14
B2B_GOAL_PEN = 0.32
PRIOR_GP = 8.0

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

def goal_margin_to_prob(home_goal_diff, sigma=1.95):
    return (0.5 * (1.0 + math.erf(home_goal_diff / (sigma * math.sqrt(2.0))))) * 100.0

def load_nhl_team_ratings():
    path = "nhl_team_stats.csv"
    if not os.path.exists(path) or os.path.getsize(path) <= 5:
        return {}
    df = pd.read_csv(path)
    out = {}
    for _, r in df.iterrows():
        tname = " ".join(str(r.get("TEAM_NAME", "")).strip().lower().split())
        if not tname:
            continue
        gf = float(r.get("GF_GP", 3.0) or 3.0)
        ga = float(r.get("GA_GP", 3.0) or 3.0)
        pk = float(r.get("PK_PCT", 80.0) or 80.0)
        b2b = int(r.get("IS_B2B", 0) or 0)
        out[tname] = (gf, ga, pk, b2b)
    return out

def match_nhl_team(team_name, ratings):
    key = " ".join(str(team_name).strip().lower().split())
    if key in ratings:
        return ratings[key]
    mascot = key.split()[-1] if key.split() else ""
    for k, v in ratings.items():
        k_mascot = k.split()[-1] if k.split() else ""
        if mascot and k_mascot and mascot == k_mascot and len(mascot) >= 4:
            return v
    return None


def load_nhl_splits():
    path = "nhl_home_road_splits.csv"
    if not os.path.exists(path) or os.path.getsize(path) <= 5:
        return {}
    df = pd.read_csv(path)
    return {" ".join(str(r["TEAM_NAME"]).strip().lower().split()): r for _, r in df.iterrows()}


NHL_NAME_TO_ABBR = {
    "ducks": "ANA", "bruins": "BOS", "sabres": "BUF", "flames": "CGY",
    "hurricanes": "CAR", "blackhawks": "CHI", "avalanche": "COL", "blue jackets": "CBJ",
    "stars": "DAL", "red wings": "DET", "oilers": "EDM", "panthers": "FLA",
    "kings": "LAK", "wild": "MIN", "canadiens": "MTL", "predators": "NSH",
    "devils": "NJD", "islanders": "NYI", "rangers": "NYR", "senators": "OTT",
    "flyers": "PHI", "penguins": "PIT", "sharks": "SJS", "kraken": "SEA",
    "blues": "STL", "lightning": "TBL", "maple leafs": "TOR", "mammoth": "UTA",
    "utah": "UTA", "canucks": "VAN", "golden knights": "VGK", "capitals": "WSH", "jets": "WPG",
}

def _nhl_abbr(team_name):
    low = " ".join(str(team_name).strip().lower().split())
    for k, ab in NHL_NAME_TO_ABBR.items():
        if low.endswith(k):
            return ab
    return low[:3].upper()

def load_nhl_h2h():
    path = "nhl_h2h_records.csv"
    if not os.path.exists(path) or os.path.getsize(path) <= 5:
        return {}
    df = pd.read_csv(path)
    out = {}
    for _, r in df.iterrows():
        a, b = str(r["TEAM_A"]).strip().upper(), str(r["TEAM_B"]).strip().upper()
        out[(a, b)] = (int(r["A_WINS"]), int(r["B_WINS"]), float(r["A_GOAL_DIFF"]), int(r["GP"]))
    return out

def h2h_adjustment(home_name, away_name, h2h_map, prior_gp=4.0):
    ha, aa = _nhl_abbr(home_name), _nhl_abbr(away_name)
    a, b = sorted([ha, aa])
    rec = h2h_map.get((a, b))
    if not rec:
        return 0.0, ""
    aw, bw, agd, gp = rec
    hw, lw, hgd = (aw, bw, agd) if ha == a else (bw, aw, -agd)
    reg_gd = hgd / (gp + prior_gp)
    adj = max(-0.18, min(0.18, reg_gd * 0.25))
    return round(adj, 3), f"H2H {hw}-{lw} ({adj:+.2f}g)"

def run():
    if not ODDS_KEY:
        print("ODDS_API_KEY missing in secrets.toml")
        return
    ratings = load_nhl_team_ratings()
    splits = load_nhl_splits()
    h2h_map = load_nhl_h2h()
    lg_goals = (sum(v[0] for v in ratings.values()) / len(ratings)) if ratings else 3.05
    s = chr(47)
    url = "https:" + s + s + ".".join(["api", "the-odds-api", "com"]) + s + "v4" + s + "sports" + s + "icehockey_nhl" + s + "odds"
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

        w_h = w_a = w_ml = w_sp = w_sp_n = w_tot = w_tot_n = 0.0
        best_h_ml = best_a_ml = best_h_sp = None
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
                    w_h += fh * wt
                    w_a += fa * wt
                    w_ml += wt
                    if best_h_ml is None or hp > best_h_ml[0]:
                        best_h_ml = (hp, bname)
                    if best_a_ml is None or ap > best_a_ml[0]:
                        best_a_ml = (ap, bname)
                elif mk == "spreads" and home in outs and away in outs:
                    pt, hp = float(outs[home].get("point", 0.0)), float(outs[home]["price"])
                    w_sp += pt * wt
                    w_sp_n += wt
                    if best_h_sp is None or pt > best_h_sp[0] or (pt == best_h_sp[0] and hp > best_h_sp[1]):
                        best_h_sp = (pt, hp, bname)
                elif mk == "totals" and "Over" in outs:
                    w_tot += float(outs["Over"].get("point", 0.0)) * wt
                    w_tot_n += wt

        if w_ml == 0.0 or best_h_ml is None or best_a_ml is None:
            continue

        mkt_h, mkt_a = w_h / w_ml, w_a / w_ml
        cons_sp = round((w_sp / w_sp_n) * 2.0) / 2.0 if w_sp_n > 0 else -1.5
        cons_tot = round((w_tot / w_tot_n) * 2.0) / 2.0 if w_tot_n > 0 else 6.0

        hr, ar = match_nhl_team(home, ratings), match_nhl_team(away, ratings)
        flags = list(sharp_tags) if sharp_tags else ["Retail"]
        if hr and ar:
            h_gf, h_ga, h_pk, h_b2b = hr
            a_gf, a_ga, a_pk, a_b2b = ar
            if a_b2b:
                flags.append(f"{away.split()[-1]} B2B")
                if not h_b2b and proj_diff > 0:
                    flags.insert(0, "🔥 B2B Spot (65.5% BT)")
            if h_b2b:
                flags.append(f"{home.split()[-1]} B2B")
                if not a_b2b and proj_diff < 0:
                    flags.insert(0, "🔥 B2B Spot (65.5% BT)")
            hs = match_nhl_team(home, splits)
            as_ = match_nhl_team(away, splits)
            def _reg_rate(rate, gp_est=24.0):
                return ((rate * gp_est) + (PRIOR_GP * lg_goals)) / (gp_est + PRIOR_GP)
            if hs is not None and as_ is not None:
                h_gf_u = 0.55 * _reg_rate(float(hs["HOME_GF_GP"]), 14.0) + 0.45 * _reg_rate(h_gf, 28.0)
                h_ga_u = 0.55 * _reg_rate(float(hs["HOME_GA_GP"]), 14.0) + 0.45 * _reg_rate(h_ga, 28.0)
                a_gf_u = 0.55 * _reg_rate(float(as_["ROAD_GF_GP"]), 14.0) + 0.45 * _reg_rate(a_gf, 28.0)
                a_ga_u = 0.55 * _reg_rate(float(as_["ROAD_GA_GP"]), 14.0) + 0.45 * _reg_rate(a_ga, 28.0)
                flags.append(f"Home {hs['HOME_REC']} vs Road {as_['ROAD_REC']}")
            else:
                h_gf_u, h_ga_u = _reg_rate(h_gf, 28.0), _reg_rate(h_ga, 28.0)
                a_gf_u, a_ga_u = _reg_rate(a_gf, 28.0), _reg_rate(a_ga, 28.0)
            exp_home_g = max(1.2, ((h_gf_u * a_ga_u) / lg_goals) + (HCA_GOALS * 0.5) - (B2B_GOAL_PEN if h_b2b else 0.0) + (0.14 if a_pk < 77.5 else 0.0))
            exp_away_g = max(1.2, ((a_gf_u * h_ga_u) / lg_goals) - (HCA_GOALS * 0.5) - (B2B_GOAL_PEN if a_b2b else 0.0) + (0.14 if h_pk < 77.5 else 0.0))
            h2h_adj, h2h_tag = h2h_adjustment(home, away, h2h_map)
            exp_home_g = max(1.2, exp_home_g + (h2h_adj * 0.5))
            exp_away_g = max(1.2, exp_away_g - (h2h_adj * 0.5))
            if h2h_tag:
                flags.append(h2h_tag)
            proj_diff = round(exp_home_g - exp_away_g, 2)
            raw_tot = round(exp_home_g + exp_away_g, 2)
            mod_h = goal_margin_to_prob(proj_diff)
            fair_h = round((mkt_h * 0.70) + (mod_h * 0.30), 1)
            fair_a = round(100.0 - fair_h, 1)
            sp_side = f"{home} {cons_sp:+g}" if (-proj_diff) < cons_sp else f"{away} {-cons_sp:+g}"
            model_sp_str = f"{home} {-proj_diff:+.2f} ({sp_side})" if abs(proj_diff) >= 0.35 else f"{home} {-proj_diff:+.2f} (Pass <0.35g)"
            tot_diff = round(raw_tot - cons_tot, 2)
            model_tot_str = (
                f"{raw_tot:.2f} ({'OVER' if tot_diff > 0 else 'UNDER'} {cons_tot:g}, {abs(tot_diff):.2f}g edge)"
                if abs(tot_diff) >= 0.45
                else f"{raw_tot:.2f} (In line)"
            )
        else:
            fair_h, fair_a = round(mkt_h, 1), round(mkt_a, 1)
            model_sp_str = "nhl_team_stats.csv N/A"
            model_tot_str = "nhl_team_stats.csv N/A"

        h_ev = round(fair_h - (american_to_prob(best_h_ml[0]) * 100.0), 1)
        a_ev = round(fair_a - (american_to_prob(best_a_ml[0]) * 100.0), 1)
        if h_ev >= a_ev:
            ml_lean, ml_ev_str, sort_ev = f"{home} ({int(best_h_ml[0]):+d} @ {best_h_ml[1]})", f"{h_ev:+.1f}% EV", h_ev
        else:
            ml_lean, ml_ev_str, sort_ev = f"{away} ({int(best_a_ml[0]):+d} @ {best_a_ml[1]})", f"{a_ev:+.1f}% EV", a_ev

        best_sp_str = f"{home} {best_h_sp[0]:+g} ({int(best_h_sp[1]):+d} @ {best_h_sp[2]})" if best_h_sp else f"{home} {cons_sp:+g}"
        rows.append({
            "Start (CST)": ct_cst,
            "Matchup": matchup,
            "Fair ML (Away / Home)": f"{fair_a:.1f}% / {fair_h:.1f}%",
            "Take": (f"TAKE: {ml_lean}" if (sort_ev >= 1.5 and ("Pass <0.35g" not in model_sp_str)) else f"PASS ({sort_ev:+.1f}% EV)"),
            "Best ML Edge": ml_lean,
            "ML EV": ml_ev_str,
            "Consensus Puck Line": f"{away} {-cons_sp:+g} | {home} {cons_sp:+g}",
            "Model Goal Line": model_sp_str,
            "Best Home Puck Line": best_sp_str,
            "Predicted Score": (f"{away.split()[-1]} {exp_away_g:.1f} - {home.split()[-1]} {exp_home_g:.1f}" if (hr and ar) else "N/A"),
            "Model Total": model_tot_str,
            "Pricing / Rest": " • ".join(flags),
            "_ev": sort_ev,
        })
        clv_rows.append({"Snapshot (CST)": snap_ts, "Start (CST)": ct_cst, "Matchup": matchup, "Home Puck Line": cons_sp, "Fair Home ML %": fair_h, "Total": cons_tot})

    out = pd.DataFrame(rows).sort_values(by="_ev", ascending=False) if rows else pd.DataFrame()
    if not out.empty:
        out.to_csv("nhl_game_lines.csv", index=False)
    if clv_rows:
        clv_p = "nhl_game_lines_clv.csv"
        cdf = pd.DataFrame(clv_rows)
        if os.path.exists(clv_p) and os.path.getsize(clv_p) > 5:
            cdf = pd.concat([pd.read_csv(clv_p), cdf], ignore_index=True)
        cdf.to_csv(clv_p, index=False)
    print(f"Saved {len(out)} same-day NHL games (ratings: {len(ratings)} teams) | Credits: {r.headers.get('x-requests-remaining')}")

if __name__ == "__main__":
    run()
