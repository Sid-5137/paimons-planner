"""Build the zip to upload to the Chrome Web Store and Microsoft Edge Add-ons.

Run from the repo root (standard library only):

    python extension/tools/package.py

Writes dist/paimons-planner-helper-<version>.zip with manifest.json at the zip's root, as the
stores want. (The planner's own download, GET /api/helper.zip, puts the same files inside a
folder instead, so friends can point "Load unpacked" at it.) The runtime files are picked the
same way as backend/app/api/linking.py: the browser-loaded files at the top of extension/,
the README, and the assets in icons/ and _locales/. tools/ and store/ are left out.
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

EXTENSION = Path(__file__).resolve().parent.parent
REPO = EXTENSION.parent
DIST = REPO / "dist"

TOP_TYPES = frozenset({".json", ".html", ".css", ".js", ".md"})
DIRS = ("icons", "_locales")
DIR_TYPES = frozenset({".png", ".svg", ".json"})


def runtime_files(folder: Path = EXTENSION) -> list[str]:
    """The helper's runtime files, as sorted '/'-separated paths relative to extension/."""

    def wanted(path: Path, types: frozenset[str]) -> bool:
        return path.is_file() and not path.name.startswith(".") and path.suffix in types

    names = [p.name for p in folder.iterdir() if wanted(p, TOP_TYPES)]
    for sub in DIRS:
        if (folder / sub).is_dir():
            names += [
                p.relative_to(folder).as_posix()
                for p in (folder / sub).rglob("*")
                if wanted(p, DIR_TYPES)
            ]
    return sorted(names)


def check(folder: Path, names: list[str]) -> dict:
    """Stop early on the mistakes a store would reject the upload for."""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    if len(manifest.get("description", "")) > 132:
        problems.append("the description is longer than 132 characters")
    referenced = list(manifest.get("icons", {}).values())
    referenced += list(manifest.get("action", {}).get("default_icon", {}).values())
    popup = manifest.get("action", {}).get("default_popup")
    if popup:
        referenced.append(popup)
    for path in referenced:
        if path not in names:
            problems.append(f"manifest.json points at {path}, which isn't packaged")
    if problems:
        sys.exit("Not packaged: " + "; ".join(problems))
    return manifest


def main() -> None:
    names = runtime_files()
    manifest = check(EXTENSION, names)
    DIST.mkdir(exist_ok=True)
    out = DIST / f"paimons-planner-helper-{manifest['version']}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.write(EXTENSION / name, name)
    print(f"wrote {out.relative_to(REPO)} ({out.stat().st_size // 1024} KB, {len(names)} files)")
    for name in names:
        print(f"  {name}")


if __name__ == "__main__":
    main()
