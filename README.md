# polymarket-football-edge-scanner

> Zero-dependency Python CLI that scans live **Polymarket** football (soccer) 1X2 markets against a calibrated **Dixon-Coles Bivariate Poisson** fair-odds oracle across 86 global leagues.

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0%20(stdlib%20only)-brightgreen.svg)](#quickstart)
[![License: MIT](https://img.shields.io/badge/license-MIT-gold.svg)](LICENSE)

## Why This Exists

Polymarket soccer order books frequently lag sharp Asian Handicap and Dixon-Coles goal-expectancy models—especially in the hours leading up to kickoff and across non-EPL European / domestic leagues (Serie B, Scottish Premiership, Jupiler Pro League, A-League, Primeira Liga, etc.).

This lightweight script (~200 lines, Python standard library only) does three things:

1. Pulls active soccer 1X2 events and live Yes/No share prices from Polymarket's public **Gamma API**.
2. Fuzzy-matches each fixture against **AlphaPitch's unlimited free fair-odds oracle** (`/api/v1/agent/fixtures` + `/api/v1/agent/match/{fixture_id}`), backed by 86-league adaptive Dixon-Coles priors ($\rho = -0.12$), 60-day squad importance weights, and rolling xG calibration.
3. Filters out uncalibrated fallback priors and illiquid order books, then ranks the largest model-vs-market probability divergences alongside **Quarter-Kelly** stake sizing (capped at 5%).

## Quickstart (Zero `pip install`)

```bash
git clone https://github.com/timlemon028-maker/polymarket-football-edge-scanner.git
cd polymarket-football-edge-scanner
python3 scanner.py
```

### Example Live Output (`2026-12-27`)

```text
MATCH                            LEAGUE            LAMBDAS ACTION              POLY   FAIR    EDGE   1/4K   VOL($)
------------------------------------------------------------------------------------------------------------------
Melbourne City vs Auckland       A-League        0.82:0.78 BUY NO  (Home)     46.5%  68.2% +21.75%  5.00%   17,145
Heart Of Midlothian vs Hibernian Premiership     1.36:0.90 BUY NO  (Home)     37.5%  52.6% +15.08%  5.00%    1,245
Melbourne City vs Auckland       A-League        0.82:0.78 BUY YES (Draw)     26.5%  38.4% +11.90%  4.05%   17,145
Heart Of Midlothian vs Hibernian Premiership     1.36:0.90 BUY YES (Away)     15.5%  25.0%  +9.52%  2.82%    1,245
Anderlecht vs St. Truiden        Jupiler Pro Lea 1.43:1.10 BUY NO  (Home)     46.5%  55.8%  +9.34%  4.36%   23,905
Melbourne City vs Auckland       A-League        0.82:0.78 BUY YES (Away)     21.5%  29.8%  +8.35%  2.66%   17,145
Modena vs Palermo                Serie B         1.19:1.24 BUY YES (Away)     29.5%  36.2%  +6.74%  2.39%    1,756
Modena vs Palermo                Serie B         1.19:1.24 BUY NO  (Home)     59.5%  66.2%  +6.73%  4.15%    1,756
Heart Of Midlothian vs Hibernian Premiership     1.36:0.90 BUY YES (Draw)     21.5%  27.6%  +6.06%  1.93%    1,245
Anderlecht vs St. Truiden        Jupiler Pro Lea 1.43:1.10 BUY YES (Away)     22.5%  28.5%  +5.96%  1.92%   23,905
```

### CLI Options

```bash
# Stricter liquidity & edge filter
python3 scanner.py --min-edge 6.0 --min-volume 2000 --max-matches 25

# Machine-readable JSON (pipe into jq or your own execution bot)
python3 scanner.py --json | jq '.[0:3]'

# Include non-core leagues / uncalibrated fallback priors (off by default)
python3 scanner.py --allow-fallback
```

## Using the Same Oracle Inside Claude / Cursor (MCP)

AlphaPitch also exposes a zero-install remote Streamable HTTP MCP server (`8` tools, `6` unlimited free):

```json
{
  "mcpServers": {
    "alphapitch": {
      "url": "https://alphapitch.win/mcp"
    }
  }
}
```

## Related Free Tools & Public Verification

- **Interactive Poisson & Dixon-Coles Score Matrix**: https://alphapitch.win/en/tools/poisson-calculator.html
- **Public Timestamped Audit Ledger (983+ settled matches, 77.1% CLV beat rate)**: https://alphapitch.win/en/results.html
- **REST API & OpenAPI 3.1 Docs**: https://alphapitch.win/en/api.html
- **Free Daily Big-5 & UCL Fair-Odds Desk (Telegram, max 3 posts/day)**: https://t.me/AlphaPitchFree

## Important Quant Caveats

- **Mid-price vs. executable book**: Polymarket Gamma API reports mid/last prices (`outcomePrices`). Always check CLOB order-book depth and bid/ask spread before placing limit orders.
- **Lineup news & late scratches**: Pre-match Dixon-Coles priors reflect 60-day squad weights and recent xG, not breaking injury tweets 10 minutes before kickoff. Always cross-check confirmed starting XIs.
- **Research & educational use only**: This repository is an open-source statistical comparison tool and does not execute trades or constitute financial/betting advice.

## License

MIT
