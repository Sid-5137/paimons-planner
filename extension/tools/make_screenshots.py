"""Make the store screenshots (1280 x 800) from the real popup, rendered in headless Chrome.

Run from the repo root (needs Chrome or Edge installed):

    uv run --with pillow python extension/tools/make_screenshots.py

The popup is loaded with a stand-in for the browser's extension API, so every screen shows
made-up demo data (a sample site address and UIDs), never anyone's real account. Writes
extension/store/screenshot-{1,2,3}-*.png.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_icons import EXTENSION, GOLD, INK, MUTED, STORE, TEXT, font, night_sky  # noqa: E402

SCALE = 2  # render the popup at 2x for crisp text
SHOTS = [
    (
        "screenshot-1-confirm.png",
        "ready",
        "Link in one click",
        ["See exactly where your login goes,", "then press Link my account."],
    ),
    (
        "screenshot-2-done.png",
        "done",
        "Done in seconds",
        ["Go back to the planner tab.", "It shows your account by itself."],
    ),
    (
        "screenshot-3-steps.png",
        "start",
        "Clear next steps",
        ["The helper shows what's done", "and what to do next."],
    ),
]

# A stand-in for the chrome.* API with demo data, injected before popup.js.
MOCK = """<script>
(() => {
  const S = '%s';
  const SITE = 'https://your-planner.trycloudflare.com';
  const login = [
    ['ltoken_v2', 'demo'], ['ltuid_v2', '100000001'], ['ltmid_v2', 'demo'],
    ['cookie_token_v2', 'demo'], ['account_id_v2', '100000001'], ['account_mid_v2', 'demo'],
  ].map(([name, value]) => ({ name, value }));
  const tabUrl = S === 'start' ? 'https://www.example.com/' : SITE + '/link#helper=DEMO2345AB';
  const nothing = async () => ({});
  const api = {
    runtime: { getManifest: () => ({ version: '%s' }) },
    tabs: { query: async () => [{ id: 1, url: tabUrl }], create: nothing, update: nothing },
    cookies: { getAll: async ({ domain }) => (domain === 'hoyolab.com' ? login : []) },
    storage: {
      local: { get: async () => ({ lastOrigin: SITE }), set: nothing, remove: nothing },
    },
  };
  Object.defineProperty(window, 'chrome', { value: api, configurable: true, writable: true });
  window.close = () => {};
  window.fetch = async () => new Response(JSON.stringify({ status: 'linked', link: {
    can_fetch_wishes: true,
    accounts: [{ uid: '800000001', nickname: 'Traveler', adventure_rank: 60 }],
  } }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  if (S === 'done') {
    const press = () => document.getElementById('ready-link').click();
    addEventListener('load', () => setTimeout(press, 200));
  }
})();
</script>
"""


def find_browser() -> str:
    candidates = [
        os.environ.get("CHROME", ""),
        shutil.which("chrome") or "",
        shutil.which("google-chrome") or "",
        shutil.which("msedge") or "",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    sys.exit("Chrome or Edge not found. Set CHROME to its path.")


def render_popup(browser: str, scenario: str, work: Path) -> Image.Image:
    import json

    version = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))["version"]
    html = (EXTENSION / "popup.html").read_text(encoding="utf-8")
    html = html.replace('href="popup.css"', f'href="{(EXTENSION / "popup.css").as_uri()}"')
    html = html.replace(
        '<script src="popup.js"></script>',
        MOCK % (scenario, version) + f'<script src="{(EXTENSION / "popup.js").as_uri()}"></script>',
    )
    page = work / f"{scenario}.html"
    page.write_text(html, encoding="utf-8")
    png = work / f"{scenario}.png"
    subprocess.run(
        [
            browser,
            "--headless=new",
            f"--user-data-dir={work / 'profile'}",
            "--no-first-run",
            "--disable-extensions",
            "--hide-scrollbars",
            "--allow-file-access-from-files",
            f"--force-device-scale-factor={SCALE}",
            "--window-size=360,900",
            "--virtual-time-budget=4000",
            f"--screenshot={png}",
            page.as_uri(),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    shot = Image.open(png).convert("RGB")
    # Trim the empty page below the popup's footer.
    box = ImageChops.difference(shot, Image.new("RGB", shot.size, INK)).getbbox()
    bottom = min(shot.height, (box[3] if box else shot.height) + 12 * SCALE)
    return shot.crop((0, 0, shot.width, bottom))


def compose(popup: Image.Image, title: str, lines: list[str]) -> Image.Image:
    W, H = 1280 * SCALE, 800 * SCALE
    img = night_sky(W, H, 260)

    # The popup on the right, in a rounded frame with a soft shadow.
    width = 400 * SCALE
    popup = popup.resize((width, round(popup.height * width / popup.width)), Image.LANCZOS)
    max_h = H - 120 * SCALE
    if popup.height > max_h:
        popup = popup.crop((0, 0, popup.width, max_h))
    x = W - popup.width - 150 * SCALE
    y = (H - popup.height) // 2
    radius = 16 * SCALE
    mask = Image.new("L", popup.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *popup.size), radius=radius, fill=255)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (x, y + 18 * SCALE, x + popup.width, y + popup.height + 18 * SCALE),
        radius=radius,
        fill=(0, 0, 0, 170),
    )
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(28 * SCALE)))
    img.paste(popup, (x, y), mask)
    ImageDraw.Draw(img).rounded_rectangle(
        (x, y, x + popup.width - 1, y + popup.height - 1),
        radius=radius,
        outline=GOLD + (70,),
        width=SCALE,
    )

    # The words on the left.
    draw = ImageDraw.Draw(img)
    room = x - 60 * SCALE - 120 * SCALE  # between the left margin and the popup
    size = 64
    while True:  # shrink a long heading until it fits beside the popup
        heading = font(["georgiab.ttf", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf"], size * SCALE)
        if size <= 36 or draw.textlength(title, font=heading) <= room:
            break
        size -= 2
    body = font(["segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"], 30 * SCALE)
    small = font(["segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"], 22 * SCALE)
    left = 120 * SCALE
    top = H // 2 - 120 * SCALE
    draw.text((left, top - 50 * SCALE), "PAIMON'S PLANNER HELPER", font=small, fill=MUTED)
    draw.text((left, top), title, font=heading, fill=GOLD)
    for i, line in enumerate(lines):
        draw.text((left, top + (110 + 46 * i) * SCALE), line, font=body, fill=TEXT)
    draw.text(
        (left, H - 90 * SCALE),
        "Read-only. Fan-made, not affiliated with HoYoverse.",
        font=small,
        fill=MUTED,
    )
    return img.convert("RGB").resize((1280, 800), Image.LANCZOS)


def main() -> None:
    browser = find_browser()
    STORE.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name, scenario, title, lines in SHOTS:
            popup = render_popup(browser, scenario, Path(tmp))
            path = STORE / name
            compose(popup, title, lines).save(path, optimize=True)
            print(f"wrote {path.relative_to(EXTENSION.parent)}")


if __name__ == "__main__":
    main()
