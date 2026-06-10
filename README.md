# WC26 Prono Optimizer ⚽

AI-powered World Cup 2026 prediction assistant that maximizes your **Mon Petit Prono**
expected points, using **Polymarket** prediction-market prices as the probability source.

![stack](https://img.shields.io/badge/stack-FastAPI%20%2B%20vanilla%20JS-2d9bf0)

## What it does

For every World Cup 2026 match listed on Polymarket, the app:

1. Fetches the live markets from the Polymarket Gamma API:
   - **1X2 moneyline** (home win / draw / away win)
   - **Exact score** markets (0-0 … 3-3 + "Any Other Score")
   - **Over/Under totals** (0.5 → 5.5), **Both Teams To Score**, **spreads**
2. Converts prices into implied probabilities and **removes the vig**
   (multiplicative normalization).
3. Fits an **independent-Poisson score model** (λ_home, λ_away, Nelder-Mead) against
   all informative markets, then **blends** it with the traded exact-score
   probabilities (the Poisson grid shapes the "Any Other Score" tail).
4. Computes, for every candidate scoreline (0-6 × 0-6), the expected
   Mon Petit Prono points:

   ```
   EV(pred) = pts[outcome(pred)] × ( P(outcome) + P(exact score) )
   ```

   which encodes the MPP rule: correct outcome → base points, exact score →
   doubled, wrong outcome → 0.
5. Recommends the prediction with the **maximum expected points** — which is often
   *not* the most likely score (e.g. when the underdog outcome pays much more).

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn main:app --app-dir backend --port 8026
# open http://127.0.0.1:8026
```

## Use it

1. Each match card shows the market-implied 1/N/2 probabilities, flags, kickoff
   time (your local timezone) and traded volume.
2. The three Mon Petit Prono quotes (points for a **team A win**, a **draw**, a
   **team B win**) are **pre-filled automatically** from your MPP account — a
   purple `MPP …` badge shows the official values. Tweak any field to override
   (your edits are saved in your browser).
3. Click **Maximize ⚡** — you get the recommended score, its expected points,
   the top alternative predictions, and a full score-probability heatmap.

## Mon Petit Prono integration

MPP (`mpp.football`) authenticates via Auth0 and has no public API, so quotes are
harvested from the authenticated web app and cached locally:

- Log into [mpp.football](https://mpp.football) in your browser.
- The harvested quotations (`{home, draw, away}` points per match, in hundredths)
  are stored in `backend/mpp_quotes.json` (git-ignored — personal data).
- `backend/mpp.py` normalizes team names (e.g. *South Korea* → *Korea Republic*,
  *Bosnia* → *Bosnia-Herzegovina*) and matches them to the Polymarket events,
  re-orienting home/away so the points line up with each card.
- `POST /api/mpp/ingest` accepts a refreshed export `{entries:[…]}` to update the
  cache. Quotations are fixed once MPP sets them, so a periodic refresh is enough.

## Project layout

```
backend/
  main.py        # FastAPI app: /api/matches, /api/optimize, serves frontend
  polymarket.py  # Gamma API client + 5-min cache
  model.py       # de-vig, Poisson fit, exact-score blending, EV optimizer
  teams.py       # team name -> flag code mapping (flagcdn.com)
frontend/
  index.html / style.css / app.js   # dark Polymarket-inspired single page UI
```

## Notes

- Data refreshes automatically every 5 minutes (or use the Refresh button).
- Matches without exact-score markets fall back to the pure Poisson grid.
- Untraded placeholder markets (price pinned at 0.50/0.50) are ignored.
