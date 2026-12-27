#!/usr/bin/env python3
"""
Polymarket Football Edge Scanner (Zero-Dependency CLI)
======================================================
Compares live Polymarket soccer 1X2 market prices against AlphaPitch's free
Dixon-Coles Bivariate Poisson fair-odds oracle (86 leagues, 60-day squad weights).

Usage:
    python3 scanner.py
    python3 scanner.py --min-edge 5.0 --min-volume 500 --max-matches 20
    python3 scanner.py --json
"""

import argparse
import datetime
import json
import re
import sys
import time
import unicodedata
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

POLY_EVENTS_URL = (
    "https://gamma-api.polymarket.com/events"
    "?tag_slug=soccer&active=true&closed=false&order=endDate&ascending=true&limit=50"
)
ALPHAPITCH_BASE = "https://alphapitch.win/api/v1/agent"
UA = "Mozilla/5.0 AlphaPitch-Scanner/1.0"
NOISE_TOKENS = {
    "fc", "cf", "sc", "ac", "as", "afc", "sk", "fk", "gd", "scu", "cd",
    "ud", "sd", "rc", "rcd", "sv", "tsv", "vfb", "vfl", "rb", "us", "ss",
    "ssc", "calcio", "club", "de", "la", "el", "los", "las", "the", "of",
}


def fetch_json(url: str, timeout: int = 15) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def norm_tokens(name: str) -> set:
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9\s]", " ", s.lower())
    toks = [t for t in s.split() if len(t) >= 2 and t not in NOISE_TOKENS]
    return set(toks)


def team_sim(a: str, b: str) -> float:
    ta, tb = norm_tokens(a), norm_tokens(b)
    if not ta or not tb:
        return 0.0
    if ta == tb:
        return 1.0
    inter = ta & tb
    if not inter:
        # Substring fallback for compound names (e.g. "inter" vs "internazionale")
        sa, sb = "".join(sorted(ta)), "".join(sorted(tb))
        return 0.75 if (len(sa) >= 5 and (sa in sb or sb in sa)) else 0.0
    return len(inter) / min(len(ta), len(tb))


def parse_poly_1x2_events(min_volume: float) -> List[Dict[str, Any]]:
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    events = fetch_json(f"{POLY_EVENTS_URL}&end_date_min={today}T00:00:00Z")
    parsed: List[Dict[str, Any]] = []
    for ev in events or []:
        title = str(ev.get("title") or "").strip()
        if " - " in title or " vs" not in title.lower():
            continue
        parts = re.split(r"\s+vs\.?\s+", title, maxsplit=1, flags=re.I)
        if len(parts) != 2:
            continue
        home_raw, away_raw = parts[0].strip(), parts[1].strip()
        markets = ev.get("markets") or []
        if len(markets) != 3:
            continue

        sides: Dict[str, Dict[str, float]] = {}
        total_vol = 0.0
        for mk in markets:
            q = str(mk.get("question") or "")
            vol = float(mk.get("volumeNum") or 0.0)
            total_vol += vol
            try:
                prices = json.loads(mk.get("outcomePrices") or "[]")
                yes_p, no_p = float(prices[0]), float(prices[1])
            except Exception:
                continue
            if "draw" in q.lower():
                sides["Draw"] = {"yes": yes_p, "no": no_p, "vol": vol}
            elif team_sim(home_raw, q) >= team_sim(away_raw, q):
                sides["Home"] = {"yes": yes_p, "no": no_p, "vol": vol}
            else:
                sides["Away"] = {"yes": yes_p, "no": no_p, "vol": vol}

        if len(sides) == 3 and total_vol >= min_volume:
            parsed.append({
                "title": title,
                "slug": ev.get("slug") or "",
                "end_date": str(ev.get("endDate") or "")[:16].replace("T", " "),
                "home": home_raw,
                "away": away_raw,
                "volume": total_vol,
                "sides": sides,
            })
    return parsed


def match_fixture(poly: Dict[str, Any], fixtures: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    best, best_score = None, 0.0
    for fx in fixtures:
        hs = team_sim(poly["home"], fx.get("home_team") or "")
        as_ = team_sim(poly["away"], fx.get("away_team") or "")
        if hs >= 0.5 and as_ >= 0.5:
            score = (hs + as_) / 2.0
            if score > best_score:
                best, best_score = fx, score
    return best


def kelly_quarter(fair_p: float, market_p: float) -> float:
    if market_p <= 0.01 or market_p >= 0.99 or fair_p <= market_p:
        return 0.0
    b = (1.0 - market_p) / market_p
    f = (fair_p * b - (1.0 - fair_p)) / b
    return max(0.0, min(0.05, f * 0.25))  # Quarter-Kelly capped at 5%


def scan(min_edge: float, min_volume: float, max_matches: int, allow_fallback: bool = False) -> List[Dict[str, Any]]:
    poly_events = parse_poly_1x2_events(min_volume=min_volume)
    fx_resp = fetch_json(f"{ALPHAPITCH_BASE}/fixtures?limit=150")
    fixtures = fx_resp.get("fixtures") or []

    matched: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for ev in poly_events:
        fx = match_fixture(ev, fixtures)
        if fx:
            if not allow_fallback and not fx.get("is_core_86"):
                continue
            matched.append((ev, fx))

    results: List[Dict[str, Any]] = []
    for idx, (ev, fx) in enumerate(matched[:max_matches]):
        fid = fx["fixture_id"]
        if idx > 0:
            time.sleep(0.15)  # Respect 60 req/min fair-use rate limit
        try:
            oracle = fetch_json(f"{ALPHAPITCH_BASE}/match/{fid}")
        except Exception:
            continue
        model_src = str(oracle.get("model_source") or "")
        dc = oracle.get("dixon_coles") or {}
        fair = dc.get("fair_1x2") or {}
        if not fair:
            continue
        # Guard against uncalibrated fallback priors (prevent false edges on unmodeled clubs)
        lh, la = float(dc.get("lambda_home") or 0), float(dc.get("lambda_away") or 0)
        if not allow_fallback and ("fallback" in model_src.lower() or "default" in model_src.lower() or (abs(lh - 1.35) < 1e-3 and abs(la - 1.05) < 1e-3) or (abs(lh - 1.4) < 1e-3 and abs(la - 1.1) < 1e-3)):
            continue

        fair_map = {
            "Home": float(fair.get("home_prob_pct", 0.0)) / 100.0,
            "Draw": float(fair.get("draw_prob_pct", 0.0)) / 100.0,
            "Away": float(fair.get("away_prob_pct", 0.0)) / 100.0,
        }
        for outcome, fair_p in fair_map.items():
            mkt = ev["sides"][outcome]
            for action, mkt_p, target_p in (
                (f"BUY YES ({outcome})", mkt["yes"], fair_p),
                (f"BUY NO  ({outcome})", mkt["no"], 1.0 - fair_p),
            ):
                if mkt_p < 0.05 or mkt_p > 0.95:
                    continue
                edge_pp = (target_p - mkt_p) * 100.0
                if edge_pp >= min_edge:
                    results.append({
                        "match": f"{fx['home_team']} vs {fx['away_team']}",
                        "league": fx.get("league") or "",
                        "fixture_id": fid,
                        "action": action,
                        "poly_price": round(mkt_p, 3),
                        "fair_prob": round(target_p, 3),
                        "edge_pp": round(edge_pp, 2),
                        "ev_pct": round((target_p / mkt_p - 1.0) * 100.0, 1),
                        "q_kelly_pct": round(kelly_quarter(target_p, mkt_p) * 100.0, 2),
                        "volume_usd": round(ev["volume"], 0),
                        "model_source": model_src,
                        "lambdas": f"{lh:.2f}:{la:.2f}",
                        "polymarket_url": f"https://polymarket.com/event/{ev['slug']}",
                    })

    results.sort(key=lambda r: (r["edge_pp"], r["volume_usd"]), reverse=True)
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="Scan Polymarket soccer 1X2 vs AlphaPitch Dixon-Coles fair odds.")
    ap.add_argument("--min-edge", type=float, default=5.0, help="Minimum edge in percentage points (default: 5.0)")
    ap.add_argument("--min-volume", type=float, default=500.0, help="Minimum Polymarket event volume in USD (default: 500)")
    ap.add_argument("--max-matches", type=int, default=20, help="Max matched fixtures to query (default: 20)")
    ap.add_argument("--allow-fallback", action="store_true", help="Include non-core leagues / uncalibrated fallback priors")
    ap.add_argument("--json", action="store_true", help="Output raw JSON")
    args = ap.parse_args()

    rows = scan(args.min_edge, args.min_volume, args.max_matches, allow_fallback=args.allow_fallback)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0

    if not rows:
        print(f"No calibrated Polymarket soccer edges >= {args.min_edge:.1f} pp found (min volume ${args.min_volume:.0f}).")
        return 0

    hdr = f"{'MATCH':32s} {'LEAGUE':15s} {'LAMBDAS':>9s} {'ACTION':17s} {'POLY':>6s} {'FAIR':>6s} {'EDGE':>7s} {'1/4K':>6s} {'VOL($)':>8s}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows[:20]:
        print(
            f"{r['match'][:32]:32s} {r['league'][:15]:15s} {r['lambdas']:>9s} {r['action']:17s} "
            f"{r['poly_price']*100:5.1f}% {r['fair_prob']*100:5.1f}% "
            f"{r['edge_pp']:+6.2f}% {r['q_kelly_pct']:5.2f}% {int(r['volume_usd']):8,d}"
        )
    print(f"\nOracle: AlphaPitch Free Dixon-Coles API (https://alphapitch.win/en/api.html) | Found {len(rows)} calibrated edges.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
