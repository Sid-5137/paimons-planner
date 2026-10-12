"""Rate the teams a player actually used (Battle Chronicle: Spiral Abyss, Imaginarium
Theater, Stygian Onslaught) with the same team engine as the Teams page, and suggest the
swap from their own characters that helps each team most."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.gamedata.catalog import Catalog
from app.recommend.build import grade_for
from app.recommend.endgame import disjoint_teams
from app.recommend.teams import Member, TeamResult, best_swaps, score_team
from app.services.teams import candidate
from app.sources.hoyolab import TRAVELER_IDS

HALF = {1: "1st half", 2: "2nd half"}


def resolve_name(who: dict[str, Any], catalog: Catalog, owned: dict[str, Member]) -> str | None:
    """A Battle Chronicle character (id, maybe a name) → the name the app uses."""
    name, cid = who.get("name") or "", str(who.get("id") or "")
    if cid in TRAVELER_IDS or name == "Traveler":
        return "Traveler"
    if name in owned or name in catalog.items:
        return name
    item = catalog.by_id.get(cid)
    return item.name if item else (name or None)


# (team result, every character by name, borrowed names) → the team as the page shows it
TeamView = Callable[[TeamResult, dict[str, Member], set[str]], dict[str, Any]]


class _Rater:
    def __init__(
        self, catalog: Catalog, members: list[Member], enablers, adventure_rank, view: TeamView
    ):
        self.view_fn = view
        self.catalog = catalog
        self.members = members
        self.owned = {m.name: m for m in members}
        self.enablers = enablers
        self.adventure_rank = adventure_rank
        self.extra: dict[str, Member] = {}  # characters used but not owned (trials, friends')

    def member(self, name: str) -> Member | None:
        if name in self.owned:
            return self.owned[name]
        if name not in self.extra:
            found = candidate(self.catalog, name, self.adventure_rank)
            if found is None:
                return None
            self.extra[name] = found
        return self.extra[name]

    def team(self, people: list[dict[str, Any]]) -> tuple[tuple[Member, ...], list[str]] | None:
        names = [resolve_name(p, self.catalog, self.owned) for p in people]
        if not names or None in names:
            return None
        members = [self.member(n) for n in names]
        if None in members:
            return None
        return tuple(members), names

    def view(self, result: TeamResult, trials: set[str] | None = None) -> dict[str, Any]:
        everyone = {**self.extra, **self.owned}
        return {**self.view_fn(result, everyone, trials or set()), "grade": grade_for(result.score)}

    def rated(self, team: tuple[Member, ...], trials=frozenset(), exclude=frozenset(), swap=True):
        result = score_team(team, self.enablers)
        entry: dict[str, Any] = {"team": self.view(result, set(trials))}
        if swap and len(team) == 4:
            swaps = best_swaps(team, self.members, self.enablers, exclude=exclude, k=1)
            entry["swap"] = (
                {
                    "out": swaps[0]["out"],
                    "in": swaps[0]["in"],
                    "delta": swaps[0]["delta"],
                    "after": self.view(swaps[0]["after"]),
                }
                if swaps
                else None
            )
        return entry


def _where(spots: list[tuple[int, int, int]]) -> str:
    """ "Floor 12 · Chambers 1–3 · 1st half" for the chambers one team was used in."""
    floors: dict[int, list[tuple[int, int]]] = {}
    for floor, chamber, half in spots:
        floors.setdefault(floor, []).append((chamber, half))
    parts = []
    for floor in sorted(floors, reverse=True):
        rooms = sorted({c for c, _ in floors[floor]})
        halves = sorted({h for _, h in floors[floor]})
        rooms_text = (
            f"Chamber {rooms[0]}"
            if len(rooms) == 1
            else f"Chambers {rooms[0]}–{rooms[-1]}"
            if rooms == list(range(rooms[0], rooms[-1] + 1))
            else "Chambers " + ", ".join(map(str, rooms))
        )
        half_text = HALF.get(halves[0], "") if len(halves) == 1 else "both halves"
        parts.append(f"Floor {floor} · {rooms_text} · {half_text}")
    return "; ".join(parts[:2]) + (" …" if len(parts) > 2 else "")


def rate_played(
    played: dict[str, Any],
    catalog: Catalog,
    members: list[Member],
    enablers: dict[str, list[str]],
    adventure_rank: int | None,
    view: TeamView,
) -> dict[str, Any]:
    rater = _Rater(catalog, members, enablers, adventure_rank, view)
    out: dict[str, Any] = {"fetched_at": played.get("fetched_at")}
    for mode in ("abyss", "theater", "onslaught"):
        if played.get(f"{mode}_error"):
            out[f"{mode}_error"] = played[f"{mode}_error"]

    abyss = played.get("abyss")
    if abyss:
        groups: dict[frozenset[str], dict[str, Any]] = {}
        partners: dict[frozenset[str], set[str]] = {}
        by_room: dict[tuple[int, int], dict[int, list[str]]] = {}
        for t in abyss["teams"]:
            found = rater.team(t["members"])
            if found is None:
                continue
            team, names = found
            key = frozenset(names)
            g = groups.setdefault(key, {"team": team, "spots": [], "stars": 0, "floor": 0})
            g["spots"].append((t["floor"], t["chamber"], t["half"]))
            g["floor"] = max(g["floor"], t["floor"])
            by_room.setdefault((t["floor"], t["chamber"]), {})[t["half"]] = names
        for room in by_room.values():
            for half, names in room.items():
                other = room.get(3 - half, [])
                partners.setdefault(frozenset(names), set()).update(other)
        teams = []
        for key, g in sorted(groups.items(), key=lambda kv: (-kv[1]["floor"], kv[1]["spots"])):
            entry = rater.rated(g["team"], exclude=partners.get(key, set()))
            entry["where"] = _where(g["spots"])
            teams.append(entry)
        # Your deepest chamber's two halves vs the strongest pair your characters can make.
        pair = None
        if by_room:
            deepest = max(by_room)
            halves = by_room[deepest]
            if 1 in halves and 2 in halves:
                yours = [score_team(groups[frozenset(halves[h])]["team"], enablers) for h in (1, 2)]
                best = disjoint_teams(members, enablers, 2)
                pair = {
                    "floor": deepest[0],
                    "chamber": deepest[1],
                    "yours": [rater.view(r) for r in yours],
                    "best": [rater.view(r) for r in best] if len(best) == 2 else None,
                }
        out["abyss"] = {
            "max_floor": abyss.get("max_floor"),
            "stars": abyss.get("stars"),
            "start": abyss.get("start"),
            "end": abyss.get("end"),
            "teams": teams,
            "pair": pair,
        }

    theater = played.get("theater")
    if theater:
        acts = []
        seen: set[frozenset[str]] = set()
        for act in theater["acts"]:
            found = rater.team(act["members"])
            if found is None:
                continue
            team, names = found
            if frozenset(names) in seen:
                continue
            seen.add(frozenset(names))
            borrowed = {
                n for n, p in zip(names, act["members"], strict=True) if p.get("kind") != "own"
            }
            # Theater limits elements and who can enter, so no swaps from the whole roster.
            entry = rater.rated(team, trials=borrowed, swap=False)
            entry["where"] = f"Act {act['act']}" + (" · medal" if act.get("medal") else "")
            acts.append(entry)
        out["theater"] = {
            "difficulty": theater.get("difficulty"),
            "best_act": theater.get("best_act"),
            "medals": theater.get("medals"),
            "start": theater.get("start"),
            "teams": acts,
        }

    onslaught = played.get("onslaught")
    if onslaught:
        fights = []
        for fight in onslaught["fights"]:
            found = rater.team(fight["members"])
            if found is None:
                continue
            entry = rater.rated(found[0])
            entry["where"] = f"{fight['boss']} · {fight['seconds']}s" if fight.get("boss") else ""
            fights.append(entry)
        out["onslaught"] = {
            "name": onslaught.get("name"),
            "difficulty": onslaught.get("difficulty"),
            "seconds": onslaught.get("seconds"),
            "teams": fights,
        }
    return out
