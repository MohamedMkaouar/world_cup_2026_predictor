"""Mon Petit Prono quotations: storage, team-name normalization, and matching
to Polymarket match events.

MPP exposes, per match, `quotations: {home, draw, away}` — the points awarded for a
correct home win / draw / away win prediction, stored as integers in hundredths
(49 -> 0.49 points). These are harvested from the authenticated MPP web API via the
browser and POSTed to /api/mpp/ingest; we persist them to mpp_quotes.json so the
backend keeps working without re-auth.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

STORE = Path(__file__).resolve().parent / "mpp_quotes.json"
_lock = threading.Lock()

# MPP English club names -> the canonical name Polymarket uses in its event titles.
# Only the spellings that actually differ need an entry.
NAME_ALIASES = {
    "South Korea": "Korea Republic",
    "Bosnia": "Bosnia-Herzegovina",
    "Bosnia and Herzegovina": "Bosnia-Herzegovina",
    "Iran": "IR Iran",
    "Ivory Coast": "Côte d'Ivoire",
    "Cote d'Ivoire": "Côte d'Ivoire",
    "Turkey": "Türkiye",
    "Czech Republic": "Czechia",
    "Cape Verde": "Cabo Verde",
    "Curacao": "Curaçao",
    "USA": "United States",
    "Republic of Ireland": "Ireland",
}


def canon(name: str) -> str:
    """Normalize a team name to a comparison key (alias-resolved, lowercase, ascii-folded)."""
    name = (name or "").strip()
    name = NAME_ALIASES.get(name, name)
    folded = (name.lower()
              .replace("ç", "c").replace("ü", "u").replace("ö", "o")
              .replace("é", "e").replace("è", "e").replace("í", "i")
              .replace("á", "a").replace("ã", "a").replace("-", " ")
              .replace(".", "").replace("'", ""))
    return " ".join(folded.split())


def save_quotes(entries: list[dict]) -> dict:
    """Persist the harvested MPP export. Returns a small summary."""
    payload = {"fetched_at": time.time(), "entries": entries}
    with _lock:
        STORE.write_text(json.dumps(payload, ensure_ascii=False, indent=1))
    return {"saved": len(entries), "fetched_at": payload["fetched_at"]}


def load_quotes() -> dict | None:
    with _lock:
        if not STORE.exists():
            return None
        try:
            return json.loads(STORE.read_text())
        except (ValueError, OSError):
            return None


def _index(entries: list[dict]) -> dict[frozenset, dict]:
    """Index quotes by the unordered pair of team names, keeping home/away orientation."""
    idx: dict[frozenset, dict] = {}
    for e in entries:
        home, away = canon(e.get("home", "")), canon(e.get("away", ""))
        if home and away:
            idx[frozenset((home, away))] = {
                "home": home, "away": away, "q": e.get("q", {}),
            }
    return idx


def quotes_for(poly_home: str, poly_away: str) -> dict | None:
    """Return MPP points {win, draw, loss} oriented to the Polymarket home/away teams,
    or None if this match has no stored quotation."""
    data = load_quotes()
    if not data:
        return None
    idx = _index(data.get("entries", []))
    ph, pa = canon(poly_home), canon(poly_away)
    entry = idx.get(frozenset((ph, pa)))
    if not entry:
        return None
    q = entry["q"]
    if not all(k in q for k in ("home", "draw", "away")):
        return None
    # MPP quotations are stored in hundredths of a point.
    home_pts, draw_pts, away_pts = q["home"] / 100, q["draw"] / 100, q["away"] / 100
    # Re-orient: Polymarket "home" (team A) may be MPP's away team.
    if entry["home"] == ph:
        win, loss = home_pts, away_pts
    else:
        win, loss = away_pts, home_pts
    return {"win": round(win, 2), "draw": round(draw_pts, 2), "loss": round(loss, 2)}
