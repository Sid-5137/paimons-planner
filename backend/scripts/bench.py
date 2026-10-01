"""Time the API endpoints the frontend uses, on a copy of a real database.

Run from backend/:
  uv run python scripts/bench.py                        # cold + warm timings and sizes
  uv run python scripts/bench.py --save var/golden      # also save every response
  uv run python scripts/bench.py --compare var/golden   # prove responses are unchanged
  uv run python scripts/bench.py --profile teams        # cProfile one endpoint's first call
  uv run python scripts/bench.py --synthetic 90         # a made-up roster of 90 characters
  uv run python scripts/bench.py --good 1500            # plus a GOOD inventory (1500 spare)
  uv run python scripts/bench.py --wishes 6000          # plus 6000 older made-up wishes

"Cold" is the first call in a fresh process (nothing cached); "fresh" is the first call
after a sync (kept answers dropped, server warm); "warm" is the median of
repeated calls once the endpoint has been called. Sizes are raw JSON and gzip -9.

The source database (default var/planner.db) is only read, through SQLite's backup API on a
read-only connection; the app runs on the copy var/bench.db. Nothing touches the network:
auto-sync and game-data refresh are off, outgoing HTTP is refused, live status and balance
are asked with refresh=false, and a throwaway key stands in for the OS credential store.
The clock is frozen (--now) so saved responses can be compared exactly.
"""

from __future__ import annotations

import argparse
import cProfile
import gzip
import io
import json
import os
import pstats
import random
import sqlite3
import statistics
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

DEFAULT_NOW = "2026-10-01T12:00:00+00:00"


# --- Setup --------------------------------------------------------------------------------


def copy_db(source: Path, target: Path) -> None:
    """Copy `source` (opened read-only, so it's never written) into `target`."""
    target.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(f"{target}{suffix}").unlink(missing_ok=True)
    src = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()


def synthesize_roster(db: Path, gamedata: Path, count: int, seed: int = 7) -> None:
    """Replace the first account's roster with `count` characters built from the catalog,
    using the real roster's entries as templates (levels and gear varied at random)."""
    from app.gamedata.catalog import Catalog

    catalog = Catalog.load(BACKEND.parent / "data", gamedata)
    con = sqlite3.connect(db)
    account_id, source, data = con.execute(
        "SELECT account_id, source, data FROM rostersnapshot ORDER BY account_id LIMIT 1"
    ).fetchone()
    templates = [c for c in json.loads(data) if c.get("artifacts")] or json.loads(data)
    rng = random.Random(seed)
    names = sorted(
        n for n, i in catalog.items.items() if i.kind == "character" and i.element and i.id
    )
    rng.shuffle(names)
    levels = (1, 20, 40, 50, 60, 70, 80, 80, 90, 90)
    roster = []
    for i, name in enumerate(names[:count]):
        item = catalog.items[name]
        c = json.loads(json.dumps(templates[i % len(templates)]))
        level = rng.choice(levels)
        c.update(
            id=item.id,
            name=name,
            element=item.element,
            rarity=item.rarity,
            level=level,
            constellation=rng.choice((0, 0, 0, 1, 2, 6)),
        )
        c["weapon"]["level"] = max(1, level - rng.choice((0, 0, 10, 20)))
        for a in c.get("artifacts") or []:
            a["level"] = rng.choice((0, 8, 12, 16, 20))
            a["rarity"] = rng.choice((4, 5, 5))
        if level <= 20:
            c["artifacts"] = []
        roster.append(c)
    con.execute(
        "UPDATE rostersnapshot SET data = ? WHERE account_id = ? AND source = ?",
        (json.dumps(roster), account_id, source),
    )
    con.commit()
    con.close()


def synthesize_wishes(db: Path, gamedata: Path, count: int, seed: int = 13) -> None:
    """Add `count` made-up older wishes to the first account (a long-time player's history):
    4-stars about every 9 pulls, 5-stars every 60-90, spread over the years before the
    real history, on the character, weapon, standard and chronicled banners."""
    from datetime import timedelta

    from app.gamedata.catalog import Catalog

    catalog = Catalog.load(BACKEND.parent / "data", gamedata)
    items = list(catalog.items.values())
    five_chars = [i.name for i in items if i.kind == "character" and i.rarity == 5]
    five_weapons = [i.name for i in items if i.kind == "weapon" and i.rarity == 5]
    fours = [i for i in items if i.rarity == 4]
    threes = [i.name for i in items if i.kind == "weapon" and i.rarity == 3] or ["Debate Club"]
    con = sqlite3.connect(db)
    account_id, first_id, first_time = con.execute(
        "SELECT account_id, MIN(id), MIN(time) FROM wish GROUP BY account_id ORDER BY account_id"
    ).fetchone()
    rng = random.Random(seed)
    start = datetime.fromisoformat(first_time) - timedelta(days=count // 40 + 1)
    pity = {t: [0, 0, rng.randint(60, 90)] for t in ("301", "302", "200", "500")}
    rows = []
    next_id = int(first_id) - count * 120 - 1000
    for n in range(count):
        gacha = rng.choices(("301", "302", "200", "500"), (55, 20, 20, 5))[0]
        p4, p5, at = pity[gacha]
        p4, p5 = p4 + 1, p5 + 1
        if p5 >= at:
            name = rng.choice(five_weapons if gacha == "302" else five_chars)
            kind = "Weapon" if gacha == "302" else "Character"
            rank, p5, at = 5, 0, rng.randint(60, 90)
        elif p4 >= 9 or rng.random() < 0.05:
            item = rng.choice(fours)
            name, kind, rank, p4 = item.name, item.kind.title(), 4, 0
        else:
            name, kind, rank = rng.choice(threes), "Weapon", 3
        pity[gacha] = [p4, p5, at]
        when = start + timedelta(minutes=n * 15)
        next_id += rng.randint(1, 10) if n % 10 else 1000
        rows.append(
            (account_id, str(next_id), gacha, when.isoformat(sep=" "), name, kind, rank, "uigf")
        )
    con.executemany(
        "INSERT INTO wish (account_id, id, gacha_type, time, name, item_type, rank, source, "
        "imported_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '2026-10-01 12:00:00')",
        rows,
    )
    con.commit()
    con.close()


def synthesize_good(db: Path, gamedata: Path, spare: int, seed: int = 11) -> None:
    """Give the first account a GOOD inventory: everything its characters wear, plus `spare`
    made-up unequipped pieces (random sets, main stats, substats and levels)."""
    from app.gamedata.catalog import Catalog
    from app.recommend.artifacts import MAX_ROLL, Piece, from_hoyolab
    from app.sources.good import Inventory

    catalog = Catalog.load(BACKEND.parent / "data", gamedata)
    con = sqlite3.connect(db)
    account_id, data = con.execute(
        "SELECT account_id, data FROM rostersnapshot WHERE source != 'good' "
        "ORDER BY account_id LIMIT 1"
    ).fetchone()
    rng = random.Random(seed)
    worn = [from_hoyolab(a, c["name"]) for c in json.loads(data) for a in c.get("artifacts") or []]
    sets = [s["name"] for s in catalog.artifact_sets] or ["Gladiator's Finale"]
    mains = {
        1: ["hp_flat"],
        2: ["atk_flat"],
        3: ["atk_pct", "hp_pct", "def_pct", "elemental_mastery", "energy_recharge"],
        4: ["atk_pct", "hp_pct", "pyro_dmg", "hydro_dmg", "cryo_dmg", "elemental_mastery"],
        5: ["crit_rate", "crit_dmg", "atk_pct", "hp_pct", "healing_bonus", "elemental_mastery"],
    }
    pieces = [Piece(**{**p.__dict__, "id": f"good:{i}"}) for i, p in enumerate(worn)]
    for i in range(spare):
        slot = rng.randint(1, 5)
        main = rng.choice(mains[slot])
        keys = rng.sample([k for k in MAX_ROLL if k != main], 4)
        pieces.append(
            Piece(
                id=f"good:{len(worn) + i}",
                slot=slot,
                set=rng.choice(sets),
                rarity=rng.choice((4, 5, 5, 5)),
                level=rng.choice((0, 0, 4, 8, 12, 16, 20)),
                main=main,
                subs=tuple((k, round(MAX_ROLL[k] * rng.uniform(0.7, 3.0), 1)) for k in keys),
            )
        )
    inv = Inventory(source="bench", artifacts=pieces)
    con.execute(
        "INSERT OR REPLACE INTO rostersnapshot (account_id, source, fetched_at, data) "
        "VALUES (?, 'good', ?, ?)",
        (account_id, "2026-10-01 12:00:00", inv.to_json()),
    )
    con.commit()
    con.close()


def freeze_clock(now: datetime) -> None:
    """Make "now" fixed everywhere the API reads the clock, so responses are repeatable."""
    import app.api.farming
    import app.api.views

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.astimezone(UTC).replace(tzinfo=None)

    app.api.views.datetime = Frozen
    app.api.farming.datetime = Frozen


def make_client(db: Path, gamedata: Path):
    import httpx
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.secret_box import SecretBox
    from app.settings import load_settings

    def no_network(request: httpx.Request) -> httpx.Response:
        raise RuntimeError(f"bench: network call refused ({request.url.host})")

    cfg = replace(
        load_settings(),
        mode="local",
        db_path=db,
        gamedata_dir=gamedata,
        frontend_dir=BACKEND / "var" / "no-frontend",
        auto_sync_hours=0,
        gamedata_refresh_hours=0,
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(no_network))
    box = SecretBox(Fernet.generate_key())
    return TestClient(create_app(cfg, http=http, secret_box=box))


# --- Endpoints ----------------------------------------------------------------------------


def endpoint_params(db: Path, gamedata: Path) -> dict:
    """The UID and a few realistic inputs, worked out without starting the app."""
    from app.gamedata.catalog import Catalog
    from app.services.teams import roster_members

    con = sqlite3.connect(db)
    uid, account_id, ar = con.execute(
        "SELECT uid, id, adventure_rank FROM account ORDER BY id LIMIT 1"
    ).fetchone()
    row = con.execute(
        "SELECT data FROM rostersnapshot WHERE account_id = ? ORDER BY source = 'hoyolab' DESC",
        (account_id,),
    ).fetchone()
    con.close()
    catalog = Catalog.load(BACKEND.parent / "data", gamedata)
    roster = json.loads(row[0]) if row else []
    members, checks = roster_members(catalog, roster, ar)
    # The Teams page's default pick: everyone levelled and geared enough to use.
    ready = [
        m.name for m in members if checks[m.name].status in ("building", "built") and m.power > 0
    ]
    owned = {c["name"] for c in roster}
    unowned = sorted(
        n
        for n, i in catalog.items.items()
        if i.kind == "character" and i.rarity == 5 and n not in owned and i.element
    )
    return {"uid": uid, "ready": ready, "whatif": unowned[:1]}


def endpoints(p: dict) -> list[tuple[str, str, str, dict | None]]:
    u = f"/api/accounts/{p['uid']}"
    q = lambda key, names: "&".join(f"{key}={quote(n)}" for n in names)  # noqa: E731
    plan = {
        "goal": "character_then_weapon",
        "copies": 2,
        "character_start": {"pity": 40, "guaranteed": False, "radiance": 1},
        "budget": {"primogems": 16000, "fates": 20, "daily_primogems": 90, "days": 40},
    }
    return [
        ("meta", "GET", "/api/meta", None),
        ("gamedata", "GET", "/api/gamedata", None),
        ("accounts", "GET", "/api/accounts", None),
        ("overview", "GET", f"{u}/overview", None),
        ("wishes", "GET", f"{u}/wishes", None),
        ("wishes_4star_500", "GET", f"{u}/wishes?min_rank=4&limit=500", None),
        ("planner", "POST", "/api/planner", plan),
        ("schedule", "GET", f"{u}/schedule", None),
        ("wishlist", "GET", f"{u}/wishlist", None),
        ("balance", "GET", f"{u}/balance?refresh=false", None),
        ("status", "GET", f"{u}/status?refresh=false", None),
        ("characters", "GET", f"{u}/characters", None),
        ("catalog_characters", "GET", "/api/catalog/characters", None),
        ("teams", "GET", f"{u}/teams", None),
        ("teams_whatif", "GET", f"{u}/teams/whatif?{q('names', p['whatif'])}", None),
        ("teams_custom", "GET", f"{u}/teams/custom?{q('names', p['ready'])}", None),
        ("endgame", "GET", f"{u}/endgame", None),
        ("farming", "GET", f"{u}/farming", None),
        ("artifacts", "GET", f"{u}/artifacts", None),
        ("export", "GET", f"{u}/export", None),
    ]


def call(client, method: str, path: str, body: dict | None):
    t = time.perf_counter()
    resp = client.request(method, path, json=body)
    return (time.perf_counter() - t) * 1000, resp


def forget_results(app) -> None:
    """Drop every kept answer and search memo, as a new sync or import does for an account
    (the catalog's own caches stay: they live as long as the server)."""
    for value in list(vars(app.state).values()):
        if isinstance(value, dict) and value is not vars(app.state).get("_state"):
            value.clear()
    memo = getattr(app.state.catalog, "_memo", None)  # engine states (new wishes miss it)
    if isinstance(memo, dict):
        memo.clear()
    teams = sys.modules.get("app.recommend.teams")
    for memo in ("_MEMO", "_SCORES"):
        if isinstance(getattr(teams, memo, None), dict):
            getattr(teams, memo).clear()


def normalised(name: str, resp) -> object:
    data = resp.json()
    if name == "export" and isinstance(data, dict):
        data.get("info", {}).pop("export_timestamp", None)  # the export's own clock
    return data


def first_difference(a, b, path: str = "$") -> str | None:
    if type(a) is not type(b):
        return f"{path}: {type(a).__name__} != {type(b).__name__}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                return f"{path}.{k}: only on one side"
            d = first_difference(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: {len(a)} items != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            d = first_difference(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    return None if a == b else f"{path}: {a!r} != {b!r}"


# --- Modes --------------------------------------------------------------------------------


def child(args) -> None:
    """One cold call in this fresh process; prints a JSON line for the parent."""
    freeze_clock(datetime.fromisoformat(args.now))
    p = json.loads(args.params)
    name, method, path, body = next(e for e in endpoints(p) if e[0] == args.child)
    t = time.perf_counter()
    client = make_client(Path(args.db), Path(args.gamedata))
    with client:
        startup = (time.perf_counter() - t) * 1000
        ms, resp = call(client, method, path, body)
    print(json.dumps({"ms": ms, "startup": startup, "status": resp.status_code}))


def profile(args, p: dict) -> None:
    freeze_clock(datetime.fromisoformat(args.now))
    name, method, path, body = next(e for e in endpoints(p) if e[0] == args.profile)
    with make_client(Path(args.db), Path(args.gamedata)) as client:
        prof = cProfile.Profile()
        prof.enable()
        ms, resp = call(client, method, path, body)
        prof.disable()
    print(f"{name}: {ms:.0f} ms, HTTP {resp.status_code}")
    out = io.StringIO()
    stats = pstats.Stats(prof, stream=out)
    stats.sort_stats("cumulative").print_stats(35)
    stats.sort_stats("tottime").print_stats(25)
    print(out.getvalue())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--source", type=Path, default=BACKEND / "var" / "planner.db")
    ap.add_argument("--gamedata", type=Path, default=BACKEND / "var" / "gamedata")
    ap.add_argument("--db", type=Path, default=BACKEND / "var" / "bench.db")
    ap.add_argument("--repeat", type=int, default=5, help="warm runs per endpoint")
    ap.add_argument("--fresh", type=int, default=3, help="after-sync runs per endpoint")
    ap.add_argument("--now", default=DEFAULT_NOW, help="frozen clock (ISO time with offset)")
    ap.add_argument("--save", type=Path, help="write each response here as JSON")
    ap.add_argument("--compare", type=Path, help="compare each response with files saved here")
    ap.add_argument("--profile", help="cProfile the first call of this endpoint")
    ap.add_argument("--only", help="comma-separated endpoint names")
    ap.add_argument("--no-cold", action="store_true", help="skip the fresh-process cold runs")
    ap.add_argument("--synthetic", type=int, help="replace the roster with N made-up characters")
    ap.add_argument("--good", type=int, help="add a GOOD inventory with N extra spare pieces")
    ap.add_argument("--wishes", type=int, help="add N made-up older wishes")
    ap.add_argument("--child", help=argparse.SUPPRESS)
    ap.add_argument("--params", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.child:
        child(args)
        return 0

    if args.db.resolve() == args.source.resolve():
        print("--db must differ from --source (the source is never written)")
        return 1
    copy_db(args.source, args.db)
    if args.synthetic:
        synthesize_roster(args.db, args.gamedata, args.synthetic)
    if args.good is not None:
        synthesize_good(args.db, args.gamedata, args.good)
    if args.wishes:
        synthesize_wishes(args.db, args.gamedata, args.wishes)
    p = endpoint_params(args.db, args.gamedata)
    if args.profile:
        profile(args, p)
        return 0
    eps = endpoints(p)
    if args.only:
        wanted = set(args.only.split(","))
        eps = [e for e in eps if e[0] in wanted]
    print(f"UID {p['uid']}, {len(p['ready'])} ready characters, db copy {args.db}\n")

    cold: dict[str, dict] = {}
    if not args.no_cold:
        for name, *_ in eps:
            out = subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--child",
                    name,
                    "--params",
                    json.dumps(p),
                    "--db",
                    str(args.db),
                    "--gamedata",
                    str(args.gamedata),
                    "--now",
                    args.now,
                ],
                capture_output=True,
                text=True,
                env={**os.environ, "PP_AUTO_SYNC_HOURS": "0", "PP_GAMEDATA_REFRESH_HOURS": "0"},
            )
            lines = out.stdout.strip().splitlines()
            if out.returncode or not lines:
                print(f"cold run of {name} failed:\n{out.stderr[-2000:]}")
                return 1
            cold[name] = json.loads(lines[-1])

    freeze_clock(datetime.fromisoformat(args.now))
    if args.save:
        args.save.mkdir(parents=True, exist_ok=True)
    rows, diffs = [], 0
    t = time.perf_counter()
    with make_client(args.db, args.gamedata) as client:
        startup = (time.perf_counter() - t) * 1000
        for name, method, path, body in eps:
            _, resp = call(client, method, path, body)
            data = normalised(name, resp)
            if args.save:
                (args.save / f"{name}.json").write_text(
                    json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False), "utf-8"
                )
            verdict = ""
            if args.compare:
                saved = json.loads((args.compare / f"{name}.json").read_text("utf-8"))
                d = first_difference(saved, data)
                verdict = "same" if d is None else f"DIFF {d}"
                diffs += d is not None
            warm = statistics.median(
                call(client, method, path, body)[0] for _ in range(max(1, args.repeat))
            )
            fresh = []
            for _ in range(max(1, args.fresh)):
                forget_results(client.app)
                fresh.append(call(client, method, path, body)[0])
            rows.append(
                (
                    name,
                    resp.status_code,
                    cold.get(name, {}).get("ms"),
                    statistics.median(fresh),
                    warm,
                    len(resp.content),
                    len(gzip.compress(resp.content, 9)),
                    verdict,
                )
            )

    print(
        f"{'endpoint':<20} {'HTTP':>4} {'cold ms':>9} {'fresh ms':>9} {'warm ms':>9} "
        f"{'KB':>8} {'gzip KB':>8}"
    )
    for name, status, c, f, w, size, gz, verdict in rows:
        c_txt = f"{c:9.1f}" if c is not None else f"{'-':>9}"
        print(
            f"{name:<20} {status:>4} {c_txt} {f:9.1f} {w:9.1f} {size / 1024:8.1f} {gz / 1024:8.1f}"
            + (f"  {verdict}" if verdict else "")
        )
    print(
        "\ncold: first call in a fresh process; fresh: first call after a sync (kept answers"
        " dropped, server warm); warm: repeat calls"
    )
    starts = [c["startup"] for c in cold.values()]
    if starts:
        print(
            f"\nstartup (lifespan incl. Catalog.load), median of cold runs: "
            f"{statistics.median(starts):.0f} ms"
        )
    else:
        print(f"\nstartup (lifespan incl. Catalog.load): {startup:.0f} ms")
    if args.compare:
        print(f"{'all responses unchanged' if not diffs else f'{diffs} responses differ'}")
    return 1 if diffs else 0


if __name__ == "__main__":
    raise SystemExit(main())
