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
2. Enter the three Mon Petit Prono quotes for the match: points for a
   **team A win**, a **draw**, and a **team B win** (saved in your browser).
3. Click **Maximize ⚡** — you get the recommended score, its expected points,
   the top alternative predictions, and a full score-probability heatmap.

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
