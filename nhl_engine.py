import json as _json

def _load_nhl_5yr():
    try:
        if os.path.exists("nhl_5yr_params.json") and os.path.getsize("nhl_5yr_params.json") > 5:
            return _json.load(open("nhl_5yr_params.json"))
    except Exception:
        pass
    return {}

NHL_5YR = _load_nhl_5yr()

import os, math
import pandas as pd

NHL_STD = {"SOG": 1.12, "PTS": 0.48, "GOALS": 0.38, "AST": 0.44, "PPP": 0.36, "SAVES": 5.20}

def load_nhl_context():
    tdf = pd.read_csv("nhl_team_stats.csv") if (os.path.exists("nhl_team_stats.csv") and os.path.getsize("nhl_team_stats.csv") > 5) else pd.DataFrame()
    pdf = pd.read_csv("nhl_player_logs.csv") if (os.path.exists("nhl_player_logs.csv") and os.path.getsize("nhl_player_logs.csv") > 5) else pd.DataFrame()
    t_map = {str(r["TEAM_NAME"]).lower(): r for _, r in tdf.iterrows()} if not tdf.empty else {}
    p_map = {str(r["PLAYER_NAME"]).lower(): r for _, r in pdf.iterrows()} if not pdf.empty else {}
    return t_map, p_map

def project_nhl_prop(player_name, stat_code, line_val, market_line, sharp_over_prob=50.0, game_total=6.0, matchup="", t_map=None, p_map=None):
    lv = float(line_val)
    ml = float(market_line) if market_line is not None else lv
    sh_over = float(sharp_over_prob) if sharp_over_prob is not None else 50.0
    gt = float(game_total) if game_total is not None else 6.0
    if lv <= 0 or stat_code not in NHL_STD:
        return None

    t_map, p_map = (t_map or {}), (p_map or {})
    prow = p_map.get(str(player_name).strip().lower())

    opp_sa_mult, tags = 1.0, []
    away_tm, home_tm = "", ""
    if matchup and "@" in matchup:
        parts = [x.strip().lower() for x in matchup.split("@")]
        away_tm, home_tm = parts[0], parts[1]

    if t_map and away_tm and home_tm:
        p_tm_abbr = str(prow.get("TEAM", "")).strip().lower() if prow is not None else ""
        # Identify strictly the opponent team (never penalize a shooter for their own team's elite defense!)
        opp_key = ""
        for tm in [away_tm, home_tm]:
            if tm in t_map and (not p_tm_abbr or p_tm_abbr not in tm):
                opp_key = tm
                break
        sa_vals = [float(t_map[opp_key]["SA_GP"])] if opp_key else [float(t_map[tm]["SA_GP"]) for tm in [away_tm, home_tm] if tm in t_map]
        if sa_vals:
            opp_sa = sa_vals[0]
            if opp_sa >= 31.8:
                opp_sa_mult = min(1.11, 1.0 + ((opp_sa - 30.0) * 0.024))
                tags.append(f"🎯 Soft Opp Shots ({opp_sa:.1f} SA/G)")
            elif opp_sa <= 27.2:
                opp_sa_mult = max(0.92, 1.0 - ((30.0 - opp_sa) * 0.022))
                tags.append(f"🛡️ Tight Opp Defense ({opp_sa:.1f} SA/G)")

        # Check B2B Fatigue & Weak Penalty Kill (<77.5% PK) across matchup
        b2b_hit = [tm for tm in [away_tm, home_tm] if tm in t_map and int(t_map[tm].get("IS_B2B", 0)) == 1]
        if b2b_hit:
            opp_sa_mult *= 1.035
            tags.append("🚨 B2B / Backup Goalie Spot")
        weak_pk = [float(t_map[tm]["PK_PCT"]) for tm in [away_tm, home_tm] if tm in t_map and float(t_map[tm].get("PK_PCT", 80.0)) <= 77.5]
        if weak_pk:
            opp_sa_mult *= 1.025
            tags.append(f"⚡ Soft PK ({min(weak_pk):.1f}%)")

    stat_proj, hit_rate_str = None, "-"
    pos_code = str(prow.get("POS", "F")).upper() if prow is not None else "F"
    if opp_key and os.path.exists("nhl_positional_dvp.csv") and os.path.getsize("nhl_positional_dvp.csv") > 5:
        try:
            _dvp_df = pd.read_csv("nhl_positional_dvp.csv")
            _drow = _dvp_df[_dvp_df["TEAM_NAME"].str.lower() == opp_key]
            if not _drow.empty:
                _pm = float(_drow.iloc[0]["DEF_DVP_MULT"] if pos_code == "D" else _drow.iloc[0]["FWD_DVP_MULT"])
                _plbl = "Defensemen" if pos_code == "D" else "Forwards"
                if _pm >= 1.03:
                    opp_sa_mult *= _pm
                    tags.append(f"🎯 Soft vs {_plbl} (+{round((_pm-1)*100,1)}%)")
                elif _pm <= 0.96:
                    opp_sa_mult *= _pm
                    tags.append(f"🛡️ Tough vs {_plbl} ({round((_pm-1)*100,1)}%)")
        except Exception:
            pass
    if prow is not None:
        toi = float(prow.get("L10_TOI", 0) or 0)
        ppp10 = float(prow.get("L10_PPP", 0) or 0)
        if toi >= 19.5 and stat_code != "SAVES":
            tags.append(f"⏱️ {toi:.1f}m TOI (Top Line)")
        if ppp10 >= 0.35 and stat_code in ["PTS", "AST", "GOALS", "SOG", "PPP"]:
            opp_sa_mult *= 1.03
            tags.append(f"🔥 PP1 ({ppp10:.2f} PPP/G)")

        if stat_code == "SOG":
            l10_v = float(prow.get("L10_SOG", 0) or 0)
            sea_v = float(prow.get("SEA_SOG", l10_v) or l10_v)
            h_v = float(prow.get("HOME_SOG", sea_v) or sea_v)
            r_v = float(prow.get("ROAD_SOG", sea_v) or sea_v)
            split_v = max(h_v, r_v) if (h_v > r_v * 1.12) else sea_v
            if l10_v > 0:
                _sw = (NHL_5YR.get("SOG") or {}).get("weights", {"l5_pm": 0.212, "l10_pm": 0.248, "l20_pm": 0.260, "sea_pm": 0.280})
                _short_w = float(_sw["l5_pm"]) + float(_sw["l10_pm"])
                _long_w = float(_sw["l20_pm"]) + float(_sw["sea_pm"])
                _wt_tot = max(0.01, _short_w + _long_w)
                stat_proj = ((l10_v * (_short_w / _wt_tot)) + (split_v * (_long_w / _wt_tot))) * opp_sa_mult
        elif stat_code == "SAVES":
            l10_sv = float(prow.get("L10_SAVES", 0) or 0)
            sv_pct = float(prow.get("SV_PCT", 0.908) or 0.908)
            # For Goalie SAVES, scale by OPPONENT Shots For/GP (SF_GP) & goalie own-team B2B fatigue
            goalie_shot_mult = 1.0
            own_tm = away_tm if (opp_key == home_tm) else home_tm
            opp_sf = float(t_map[opp_key].get("SF_GP", 30.0) or 30.0) if (opp_key and opp_key in t_map) else 30.0
            own_sa = float(t_map[own_tm].get("SA_GP", 30.0) or 30.0) if (own_tm and own_tm in t_map) else 30.0
            # Expected Shots Against blends 50% Opponent Shots For/GP + 50% Goalie Own-Team Shots Against/GP
            expected_sa = (opp_sf * 0.50) + (own_sa * 0.50)
            goalie_shot_mult = max(0.86, min(1.16, expected_sa / 30.0))
            if own_sa >= 31.5:
                tags.append(f"🕳️ Porous Own Def ({own_sa:.1f} SA/G)")
            elif own_sa <= 27.5:
                tags.append(f"🧱 Stingy Own Def ({own_sa:.1f} SA/G)")
            if opp_sf >= 31.8:
                tags.append(f"🔫 High-Shot Opp ({opp_sf:.1f} SF/G)")
            elif opp_sf <= 27.5:
                tags.append(f"🧊 Low-Shot Opp ({opp_sf:.1f} SF/G)")
            if own_tm and own_tm in t_map and int(t_map[own_tm].get("IS_B2B", 0)) == 1:
                goalie_shot_mult *= 1.06
                tags.append("🚨 Tired Def Ahead (B2B +6% Shots)")
            sv_skill_mult = max(0.96, min(1.04, sv_pct / 0.905))
            if l10_sv > 0:
                stat_proj = ((l10_sv * 0.55) + ((30.0 * goalie_shot_mult * sv_pct) * 0.45)) * sv_skill_mult
                if sv_pct >= 0.915:
                    tags.append(f"🧤 Elite .9{int(round((sv_pct-0.9)*1000)):02d} SV%")
        elif f"L10_{stat_code}" in prow.index:
            v10 = float(prow.get(f"L10_{stat_code}", 0) or 0)
            if v10 > 0:
                stat_proj = v10 * opp_sa_mult

    _score_tag = f"🏒 Total {gt}"
    _pred_tot = gt
    if t_map and away_tm in t_map and home_tm in t_map:
        _lg = 3.05
        _ag = max(1.2, (float(t_map[away_tm].get("GF_GP", _lg)) * float(t_map[home_tm].get("GA_GP", _lg))) / _lg)
        _hg = max(1.2, (float(t_map[home_tm].get("GF_GP", _lg)) * float(t_map[away_tm].get("GA_GP", _lg))) / _lg + 0.14)
        _pred_tot = _ag + _hg
        _score_tag = f"🏒 Proj {away_tm.split()[-1].title()} {_ag:.1f} - {home_tm.split()[-1].title()} {_hg:.1f}"
    tot_mult = 1.0 + max(-0.06, min(0.07, (_pred_tot - 6.0) * 0.045))
    if t_map and away_tm in t_map and home_tm in t_map:
        _margin = abs(_hg - _ag)
        _is_away = (opp_key == home_tm)
        _own_diff = (_ag - _hg) if _is_away else (_hg - _ag)
        if _margin <= 0.45:
            _mult = 0.98 if stat_code == "GA" else 1.03
            tot_mult *= _mult
            _pct = round((_mult - 1.0) * 100.0, 1)
            tags.append(f"⚖️ Close Game ({_margin:.1f}g • {_pct:+.1f}% {stat_code})")
        elif _own_diff >= 0.55:
            if stat_code in ("PTS", "GOALS", "AST", "PPP"):
                _mult = 1.03
            elif stat_code == "SAVES":
                _mult = 1.02
            elif stat_code == "GA":
                _mult = 0.965
            else:
                _mult = 0.975
            tot_mult *= _mult
            _pct = round((_mult - 1.0) * 100.0, 1)
            tags.append(f"📈 Proj Win (+{_own_diff:.1f}g • {_pct:+.1f}% {stat_code})")
        elif _own_diff <= -0.55:
            if stat_code == "GA":
                _mult = 1.04
            elif stat_code == "SAVES":
                _mult = 1.035
            elif stat_code == "SOG":
                _mult = 1.03
            elif stat_code == "HITS":
                _mult = 1.025
            elif stat_code == "FOW":
                _mult = 1.02
            else:
                _mult = 0.975
            tot_mult *= _mult
            _pct = round((_mult - 1.0) * 100.0, 1)
            tags.append(f"🔥 Trailing Push ({_own_diff:.1f}g • {_pct:+.1f}% {stat_code})")
    mkt_anchor = ((ml * 0.55) + (lv * 0.45)) * tot_mult
    base_proj = ((stat_proj * 0.58) + (mkt_anchor * 0.42)) if (stat_proj is not None and stat_proj > 0) else mkt_anchor
    proj = round(max(0.1, base_proj + (((sh_over - 50.0) / 50.0) * (NHL_STD[stat_code] * 0.42))), 2)

    diff = proj - lv
    stat_prob = 50.0 + (math.erf((abs(diff) / NHL_STD[stat_code]) / math.sqrt(2.0)) * 50.0)
    stat_over = stat_prob if diff >= 0 else (100.0 - stat_prob)

    emp_over = stat_over
    if prow is not None and f"L10_{stat_code}_LIST" in prow.index:
        vals = [int(x) for x in str(prow.get(f"L10_{stat_code}_LIST", "")).split(",") if x.strip().isdigit()]
        if vals:
            emp_over = (sum(1 for x in vals if x > lv) / len(vals)) * 100.0
            hit_rate_str = f"{sum(1 for x in vals if x > lv) if emp_over >= 50.0 else sum(1 for x in vals if x < lv)}/{len(vals)}"

    model_over = (stat_over * 0.60) + (emp_over * 0.40)
    blended_over = ((sh_over * 0.52) + (model_over * 0.48)) if sh_over != 50.0 else model_over
    lean = "OVER" if proj >= lv else "UNDER"
    raw_side_prob = blended_over if lean == "OVER" else (100.0 - blended_over)
    # Prioritize weak defenses on SOG Overs (+2.5% boost when facing Soft Opp Shots or Soft Positional DvP)
    is_soft_def = 1 if ("Soft Opp Shots" in " ".join(tags) or "Soft vs" in " ".join(tags)) else 0
    is_tight_def = 1 if ("Tight Opp Defense" in " ".join(tags) or "Tough vs" in " ".join(tags)) else 0
    if lean == "OVER" and is_soft_def:
        raw_side_prob += 3.0
    elif lean == "OVER" and is_tight_def:
        raw_side_prob -= 4.0
    elif lean == "UNDER" and is_tight_def:
        raw_side_prob += 2.5
    win_prob = min(73.5, max(50.5, round(raw_side_prob, 1)))

    s_side = sh_over if lean == "OVER" else (100.0 - sh_over)
    has_book = 1 if (((ml - lv) if lean == "OVER" else (lv - ml)) >= 0.40 or s_side >= 55.5) else 0
    badge = f"🔥 Book Edge ({ml} | {s_side:.0f}%)" if has_book else "📊 Model Edge"
    env = " • ".join([_score_tag, f"{stat_code} • Bounce ±{NHL_STD[stat_code]:.1f}"] + tags)
    return {"Proj": proj, "Lean": lean, "WinProb": win_prob, "Badge": badge, "Env": env, "HasBook": has_book, "HitRate": hit_rate_str, "SoftDef": is_soft_def, "TightDef": is_tight_def}
