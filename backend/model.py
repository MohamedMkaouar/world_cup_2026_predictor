"""Probability model and Mon Petit Prono expected-points optimizer.

Pipeline for one match:
1. De-vig the three 1X2 moneyline markets into P(home), P(draw), P(away).
2. Fit an independent-Poisson score model (lambda_home, lambda_away) against every
   informative market available: 1X2, over/under totals, both-teams-to-score, spreads.
3. If Polymarket trades exact-score markets for the match, use those (de-vigged)
   probabilities directly for the listed scorelines and spread the "Any Other Score"
   mass over the remaining grid cells proportionally to the Poisson model.
4. Expected Mon Petit Prono points for predicting score (h, a) with outcome o:
       EV = pts[o] * (P(outcome o) + P(exact score (h, a)))
   (correct outcome pays pts[o]; an exact hit doubles it, i.e. adds pts[o] more).
"""

from __future__ import annotations

import math
import re

from polymarket import parse_prices

GRID = 11          # model scores 0..10 goals per team
CANDIDATES = 7     # consider predictions 0..6 goals per team


# ---------------------------------------------------------------------------
# Market parsing
# ---------------------------------------------------------------------------

def devig(probs: list[float]) -> list[float]:
    total = sum(probs)
    if total <= 0:
        return probs
    return [p / total for p in probs]


def yes_prob(market: dict) -> float | None:
    prices = parse_prices(market)
    if "Yes" in prices and "No" in prices:
        s = prices["Yes"] + prices["No"]
        if s > 0:
            return prices["Yes"] / s
    if "Over" in prices and "Under" in prices:
        s = prices["Over"] + prices["Under"]
        if s > 0:
            return prices["Over"] / s
    return None


def _name_matches(team: str, question: str) -> bool:
    """Tolerant team-name match (event titles and questions sometimes differ,
    e.g. 'Bosnia-Herzegovina' vs 'Bosnia and Herzegovina')."""
    team_l, question_l = team.lower(), question.lower()
    if team_l in question_l:
        return True
    first = re.split(r"[\s\-]+", team_l)[0]
    return len(first) >= 4 and first in question_l


def parse_moneyline(event: dict, home: str, away: str) -> dict | None:
    """Extract raw P(home win), P(draw), P(away win) from the 3 moneyline markets."""
    p_home = p_draw = p_away = None
    leftovers = []
    for market in event.get("markets", []):
        question = market.get("question") or ""
        p = yes_prob(market)
        if p is None:
            continue
        if "draw" in question.lower():
            p_draw = p
        elif _name_matches(home, question):
            p_home = p
        elif _name_matches(away, question):
            p_away = p
        else:
            leftovers.append(p)
    # If exactly one win market could not be matched by name, it must be the
    # remaining team's market.
    if len(leftovers) == 1:
        if p_home is None and p_away is not None:
            p_home = leftovers[0]
        elif p_away is None and p_home is not None:
            p_away = leftovers[0]
    if p_home is None or p_draw is None or p_away is None:
        return None
    return {"home": p_home, "draw": p_draw, "away": p_away}


EXACT_RE = re.compile(r"(\d+)\s*-\s*(\d+)")


def parse_exact_scores(event: dict | None) -> tuple[dict[tuple[int, int], float], float] | None:
    """Return ({(home_goals, away_goals): de-vigged prob}, prob_any_other) or None."""
    if not event:
        return None
    entries: list[tuple[tuple[int, int] | None, float]] = []
    for market in event.get("markets", []):
        question = market.get("question") or ""
        if "exact score" not in question.lower():
            continue
        p = yes_prob(market)
        if p is None:
            continue
        if "any other" in question.lower():
            entries.append((None, p))
        else:
            m = EXACT_RE.search(question)
            if m:
                entries.append(((int(m.group(1)), int(m.group(2))), p))
    if len(entries) < 5:  # too sparse to trust
        return None
    total = sum(p for _, p in entries)
    if total <= 0:
        return None
    scores = {key: p / total for key, p in entries if key is not None}
    other = sum(p / total for key, p in entries if key is None)
    return scores, other


def parse_constraints(more_markets: dict | None, home: str, away: str) -> list[dict]:
    """Extract fit constraints (totals, BTTS, spreads) from the 'More Markets' event."""
    constraints: list[dict] = []
    if not more_markets:
        return constraints
    for market in more_markets.get("markets", []):
        mtype = market.get("sportsMarketType")
        p = yes_prob(market)
        if p is None:
            continue
        # Untradeded placeholders sit at exactly 0.50/0.50 - not informative.
        if abs(p - 0.5) < 1e-9:
            continue
        line = market.get("line")
        question = market.get("question") or ""
        if mtype == "totals" and line is not None:
            constraints.append({"kind": "total_over", "line": float(line), "p": p, "weight": 2.0,
                                "label": f"O/U {line}"})
        elif mtype == "both_teams_to_score":
            constraints.append({"kind": "btts", "p": p, "weight": 1.5, "label": "BTTS"})
        elif mtype == "spreads" and line is not None:
            # Spread questions name only one team, e.g. "Spread: United States (-1.5)".
            team_part = question.split(":", 1)[-1]
            if _name_matches(home, team_part):
                side = "home"
            elif _name_matches(away, team_part):
                side = "away"
            else:
                continue
            constraints.append({"kind": "spread", "side": side, "line": float(line), "p": p,
                                "weight": 1.0, "label": f"Spread {side} {line}"})
    return constraints


# ---------------------------------------------------------------------------
# Poisson model
# ---------------------------------------------------------------------------

def poisson_pmf(lam: float, kmax: int) -> list[float]:
    pmf = [math.exp(-lam)]
    for k in range(1, kmax + 1):
        pmf.append(pmf[-1] * lam / k)
    return pmf


def score_grid(lam_home: float, lam_away: float) -> list[list[float]]:
    ph = poisson_pmf(lam_home, GRID - 1)
    pa = poisson_pmf(lam_away, GRID - 1)
    return [[ph[h] * pa[a] for a in range(GRID)] for h in range(GRID)]


def grid_stats(grid: list[list[float]]) -> dict:
    home = draw = away = 0.0
    for h in range(GRID):
        for a in range(GRID):
            p = grid[h][a]
            if h > a:
                home += p
            elif h == a:
                draw += p
            else:
                away += p
    return {"home": home, "draw": draw, "away": away}


def constraint_value(grid: list[list[float]], c: dict) -> float:
    if c["kind"] == "total_over":
        return sum(grid[h][a] for h in range(GRID) for a in range(GRID) if h + a > c["line"])
    if c["kind"] == "btts":
        return sum(grid[h][a] for h in range(1, GRID) for a in range(1, GRID))
    if c["kind"] == "spread":
        # "Team (-1.5)" wins if the team's margin beats the line.
        if c["side"] == "home":
            return sum(grid[h][a] for h in range(GRID) for a in range(GRID) if h - a > -c["line"])
        return sum(grid[h][a] for h in range(GRID) for a in range(GRID) if a - h > -c["line"])
    raise ValueError(c["kind"])


def nelder_mead(f, x0: list[float], step: float = 0.4, tol: float = 1e-10, max_iter: int = 400):
    n = len(x0)
    simplex = [list(x0)]
    for i in range(n):
        p = list(x0)
        p[i] += step
        simplex.append(p)
    fv = [f(p) for p in simplex]
    for _ in range(max_iter):
        order = sorted(range(n + 1), key=lambda i: fv[i])
        simplex = [simplex[i] for i in order]
        fv = [fv[i] for i in order]
        if fv[-1] - fv[0] < tol:
            break
        centroid = [sum(simplex[i][j] for i in range(n)) / n for j in range(n)]
        xr = [centroid[j] + (centroid[j] - simplex[-1][j]) for j in range(n)]
        fr = f(xr)
        if fv[0] <= fr < fv[-2]:
            simplex[-1], fv[-1] = xr, fr
        elif fr < fv[0]:
            xe = [centroid[j] + 2.0 * (centroid[j] - simplex[-1][j]) for j in range(n)]
            fe = f(xe)
            if fe < fr:
                simplex[-1], fv[-1] = xe, fe
            else:
                simplex[-1], fv[-1] = xr, fr
        else:
            xc = [centroid[j] + 0.5 * (simplex[-1][j] - centroid[j]) for j in range(n)]
            fc = f(xc)
            if fc < fv[-1]:
                simplex[-1], fv[-1] = xc, fc
            else:
                for i in range(1, n + 1):
                    simplex[i] = [simplex[0][j] + 0.5 * (simplex[i][j] - simplex[0][j])
                                  for j in range(n)]
                    fv[i] = f(simplex[i])
    best = min(range(n + 1), key=lambda i: fv[i])
    return simplex[best], fv[best]


def fit_poisson(probs_1x2: dict, constraints: list[dict]) -> tuple[float, float]:
    """Fit (lambda_home, lambda_away) to the de-vigged 1X2 plus extra market constraints."""

    def objective(x: list[float]) -> float:
        lam_h = math.exp(min(max(x[0], -3.0), 2.0))
        lam_a = math.exp(min(max(x[1], -3.0), 2.0))
        grid = score_grid(lam_h, lam_a)
        stats = grid_stats(grid)
        err = 4.0 * ((stats["home"] - probs_1x2["home"]) ** 2
                     + (stats["draw"] - probs_1x2["draw"]) ** 2
                     + (stats["away"] - probs_1x2["away"]) ** 2)
        for c in constraints:
            err += c["weight"] * (constraint_value(grid, c) - c["p"]) ** 2
        return err

    best_x, best_f = None, math.inf
    for start in ([0.3, 0.1], [0.0, 0.0], [0.7, -0.3], [-0.3, 0.5]):
        x, fval = nelder_mead(objective, start)
        if fval < best_f:
            best_x, best_f = x, fval
    return math.exp(min(max(best_x[0], -3.0), 2.0)), math.exp(min(max(best_x[1], -3.0), 2.0))


# ---------------------------------------------------------------------------
# Blending and optimization
# ---------------------------------------------------------------------------

def build_final_grid(poisson: list[list[float]],
                     exact: tuple[dict[tuple[int, int], float], float] | None) -> tuple[list[list[float]], str]:
    """Blend the Poisson grid with traded exact-score probabilities when available."""
    if exact is None:
        return poisson, "poisson"
    scores, other_mass = exact
    listed = set(scores)
    tail = sum(poisson[h][a] for h in range(GRID) for a in range(GRID) if (h, a) not in listed)
    grid = [[0.0] * GRID for _ in range(GRID)]
    for (h, a), p in scores.items():
        if h < GRID and a < GRID:
            grid[h][a] = p
    if tail > 0 and other_mass > 0:
        for h in range(GRID):
            for a in range(GRID):
                if (h, a) not in listed:
                    grid[h][a] = other_mass * poisson[h][a] / tail
    return grid, "exact_score_markets+poisson_tail"


def region_of(h: int, a: int) -> str:
    return "home" if h > a else ("draw" if h == a else "away")


def anchor_to_moneyline(grid: list[list[float]], poisson: list[list[float]],
                        probs_1x2: dict) -> list[list[float]]:
    """Rescale the home-win / draw / away-win regions of the score grid so each region's
    total probability equals the liquid moneyline (1X2) market, while preserving the
    relative shape of scorelines within the region.

    Rationale: the moneyline is the liquid, sharp market for *which outcome* occurs, so it
    must own the outcome marginals. The per-score markets (and the Poisson tail) are only
    trustworthy for the conditional shape *within* an outcome — for a lopsided game their
    thin, floor-priced underdog scorelines otherwise sum to a wildly inflated upset
    probability. If a region somehow carries no grid mass, fall back to the Poisson shape.
    """
    grid_sum = {"home": 0.0, "draw": 0.0, "away": 0.0}
    pois_sum = {"home": 0.0, "draw": 0.0, "away": 0.0}
    for h in range(GRID):
        for a in range(GRID):
            r = region_of(h, a)
            grid_sum[r] += grid[h][a]
            pois_sum[r] += poisson[h][a]

    out = [[0.0] * GRID for _ in range(GRID)]
    for h in range(GRID):
        for a in range(GRID):
            r = region_of(h, a)
            target = probs_1x2[r]
            if grid_sum[r] > 1e-12:
                out[h][a] = grid[h][a] * target / grid_sum[r]
            elif pois_sum[r] > 1e-12:
                out[h][a] = poisson[h][a] * target / pois_sum[r]
    return out


def optimize_prediction(probs_1x2: dict, constraints: list[dict],
                        exact: tuple[dict[tuple[int, int], float], float] | None,
                        pts_win: float, pts_draw: float, pts_loss: float) -> dict:
    lam_h, lam_a = fit_poisson(probs_1x2, constraints)
    poisson = score_grid(lam_h, lam_a)
    # Polymarket's individual scoreline markets are largely untraded and noisy — a single
    # mispriced cell (e.g. "Spain 3-2" sitting at 0.23 YES with zero volume) would dominate
    # its outcome region and produce absurd picks. So we take the scoreline *shape* from the
    # Poisson model, which is fit to the liquid moneyline + totals + both-teams-to-score
    # markets, and then anchor its outcome marginals to the de-vigged moneyline. The `exact`
    # markets are intentionally not trusted cell-by-cell (see build_final_grid).
    grid = anchor_to_moneyline(poisson, poisson, probs_1x2)
    source = "poisson-fit (moneyline+totals+BTTS), outcome-anchored"
    outcome_probs = grid_stats(grid)

    pts = {"home": pts_win, "draw": pts_draw, "away": pts_loss}

    candidates = []
    for h in range(CANDIDATES):
        for a in range(CANDIDATES):
            o = region_of(h, a)
            ev = pts[o] * (outcome_probs[o] + grid[h][a])
            candidates.append({
                "score": [h, a],
                "outcome": o,
                "prob_exact": grid[h][a],
                "ev": ev,
            })
    candidates.sort(key=lambda c: c["ev"], reverse=True)

    best_by_outcome = {}
    for c in candidates:
        if c["outcome"] not in best_by_outcome:
            best_by_outcome[c["outcome"]] = c

    matrix = [[grid[h][a] for a in range(6)] for h in range(6)]

    return {
        "best": candidates[0],
        "alternatives": candidates[:8],
        "best_by_outcome": best_by_outcome,
        "outcome_probs": outcome_probs,
        "matrix": matrix,
        "model": {
            "lambda_home": round(lam_h, 3),
            "lambda_away": round(lam_a, 3),
            "grid_source": source,
            "outcome_anchor": "moneyline",
            "n_constraints": len(constraints),
        },
        "points": {"win": pts_win, "draw": pts_draw, "loss": pts_loss},
    }
