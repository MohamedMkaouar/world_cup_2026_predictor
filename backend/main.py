"""FastAPI app: World Cup 2026 - Mon Petit Prono optimizer backed by Polymarket."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import model
import polymarket
from teams import flag_code

app = FastAPI(title="WC2026 Prono Optimizer")

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


class OptimizeRequest(BaseModel):
    match_id: str
    win_points: float = Field(gt=0, description="Points for correctly predicting a home/team-A win")
    draw_points: float = Field(gt=0, description="Points for correctly predicting a draw")
    loss_points: float = Field(gt=0, description="Points for correctly predicting an away/team-B win")


def split_title(title: str) -> tuple[str, str] | None:
    if " vs. " in title:
        home, away = title.split(" vs. ", 1)
        return home.strip(), away.strip()
    if " vs " in title:
        home, away = title.split(" vs ", 1)
        return home.strip(), away.strip()
    return None


@app.get("/api/matches")
def list_matches(refresh: bool = False):
    try:
        data = polymarket.get_world_cup_data(force=refresh)
    except Exception as exc:  # network / API failure
        raise HTTPException(status_code=502, detail=f"Polymarket API error: {exc}") from exc

    matches = []
    for slug, event in data["matches"].items():
        teams = split_title(event.get("title") or "")
        if not teams:
            continue
        home, away = teams
        raw = model.parse_moneyline(event, home, away)
        if raw is None:
            continue
        probs = model.devig([raw["home"], raw["draw"], raw["away"]])
        companions = data["companions"].get(slug, {})
        matches.append({
            "id": slug,
            "home": home,
            "away": away,
            "home_flag": flag_code(home),
            "away_flag": flag_code(away),
            "kickoff": polymarket.game_start_time(event),
            "volume": event.get("volume"),
            "probs": {"home": probs[0], "draw": probs[1], "away": probs[2]},
            "raw_prices": raw,
            "has_exact_score": "exact-score" in companions,
            "has_more_markets": "more-markets" in companions,
        })
    matches.sort(key=lambda m: (m["kickoff"] or "9999", m["id"]))
    return {"matches": matches, "fetched_at": data["fetched_at"], "source": "polymarket"}


@app.post("/api/optimize")
def optimize(req: OptimizeRequest):
    try:
        data = polymarket.get_world_cup_data()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Polymarket API error: {exc}") from exc

    event = data["matches"].get(req.match_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"Unknown match: {req.match_id}")
    teams = split_title(event.get("title") or "")
    if not teams:
        raise HTTPException(status_code=422, detail="Could not parse team names")
    home, away = teams

    raw = model.parse_moneyline(event, home, away)
    if raw is None:
        raise HTTPException(status_code=422, detail="Moneyline markets unavailable for this match")
    p = model.devig([raw["home"], raw["draw"], raw["away"]])
    probs_1x2 = {"home": p[0], "draw": p[1], "away": p[2]}

    companions = data["companions"].get(req.match_id, {})
    constraints = model.parse_constraints(companions.get("more-markets"), home, away)
    exact = model.parse_exact_scores(companions.get("exact-score"))

    result = model.optimize_prediction(
        probs_1x2, constraints, exact,
        req.win_points, req.draw_points, req.loss_points,
    )
    result["match"] = {"id": req.match_id, "home": home, "away": away}
    return result


@app.get("/")
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
