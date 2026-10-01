# Store listing: Paimon's Planner helper

Everything to paste into the Chrome Web Store Developer Dashboard and Microsoft Edge Partner
Center. Images are in this folder (made by `extension/tools/make_icons.py` and
`make_screenshots.py`). Step-by-step publishing: `PUBLISHING.md`.

## Basics

| Field | Value |
|---|---|
| Name | Paimon's Planner helper (from `manifest.json`) |
| Short description / summary | Link your HoYoLAB login to your Paimon's Planner site in one click, so it can read your wishes and characters. Read-only. (from `manifest.json`, 121 characters; the limit is 132) |
| Category (Chrome) | Productivity → Tools |
| Category (Edge) | Productivity |
| Language | English |
| Price | Free |
| Visibility | **Unlisted** (Chrome) / **Hidden** (Edge): only people with the link can find and install it. Recommended while the planner is a friends' site. |
| Mature content | No |
| Homepage / website | The planner site's address, once it has a permanent one (e.g. `https://<app>.fly.dev`). Leave empty while it's a quick-tunnel link. |
| Support | The planner site's **Report a problem** page (`/feedback`) on the permanent address, or a contact email. |
| Privacy policy URL | A permanent address for `PRIVACY.md` (see `PUBLISHING.md`, step 1). |

## Images

| What | File | Where it goes |
|---|---|---|
| Store icon, 128 x 128 | `../icons/icon-128.png` | Chrome: Store listing → Store icon |
| Store logo, 300 x 300 | `logo-300.png` | Edge: Store listings → Extension store logo |
| Screenshots, 1280 x 800 | `screenshot-1-confirm.png`, `screenshot-2-done.png`, `screenshot-3-steps.png` | Both stores: Screenshots (in this order) |
| Small promo tile, 440 x 280 | `promo-small-440x280.png` | Both stores: Small promo tile |

The screenshots are the real popup, rendered with made-up demo data (a sample address and
UIDs), so no real account appears. To redo them after changing the popup, run
`uv run --with pillow python extension/tools/make_screenshots.py` from the repo root. To make
your own instead: load the helper, open it on each screen, press Win + Shift + S, and place the
capture on a 1280 x 800 (or 640 x 400) canvas. Don't show real UIDs or account IDs.

## Detailed description

Paste this as the description in both stores (Edge needs at least 250 characters).

```
Paimon's Planner helper links your HoYoLAB login to Paimon's Planner, a fan-made Genshin Impact
planner for wishes, pity, characters, teams and resin. It's for people who sign in to HoYoLAB
with Google, Apple or Facebook and so have no password to type.

How it works
1. Sign in at hoyolab.com in your browser, the way you usually do.
2. On your Paimon's Planner site, open Account → Link → "I use Google, Apple or Facebook" and
   press Start linking.
3. Click the helper's star icon on that tab. It shows the exact site address your login will
   go to. Press "Link my account".
4. Go back to the planner tab. It shows your account by itself.

Safe by design
• Your login only goes to the planner site you're on, and only after you press "Link my
  account" on a screen that shows its address. Logins only travel over https (or to a planner
  running on your own computer).
• It reads only the six HoYoLAB sign-in cookies the planner needs. It never stores them.
• No tracking, no analytics, no ads, and no code loaded from the internet.
• Read-only: the planner reads your wishes, characters and account stats. Nothing in your game
  changes. You can unlink at any time on the planner's Account page.

Paimon's Planner and this helper are fan-made and not affiliated with or endorsed by
HoYoverse. Genshin Impact and HoYoLAB are trademarks of their owners.
```

## Privacy tab (Chrome) / privacy questions (Edge)

### Single purpose

```
Links the user's HoYoLAB login to the Paimon's Planner site they have open, so that site can
read their Genshin Impact wish history and characters (read-only). When the user clicks the
icon, the popup checks for a HoYoLAB login and shows the planner's address; only after the user
presses "Link my account" does it send the HoYoLAB sign-in cookies to that address. It does
nothing else.
```

### Permission justifications

**activeTab**
```
When the user clicks the toolbar icon, the popup reads the address of the current tab to find
the Paimon's Planner site and the one-time linking code that site puts in its address
(#helper=CODE). The popup shows that address so the user knows where their login will go. No
page content is read, no scripts are injected, and other tabs are never seen.
```

**cookies**
```
Reads the six HoYoLAB sign-in cookies the planner needs (ltoken_v2, ltuid_v2, ltmid_v2,
cookie_token_v2, account_id_v2, account_mid_v2). Some are HttpOnly, so the planner's web page
can't read them itself; that's why an extension is needed. They're sent only after the user
confirms, only to the planner address shown on screen, and they're never stored by the
extension.
```

**storage**
```
Remembers the address of the last planner site the user linked to, so the popup can offer to
open it again. No personal data and no cookies are stored.
```

**Host permission: https://*.hoyolab.com/***
```
The cookies API needs it to read the HoYoLAB sign-in cookies, which are set on .hoyolab.com.
The extension makes no requests to HoYoLAB and runs no scripts on its pages.
```

**Host permission: https://*.hoyoverse.com/***
```
Signing in at account.hoyoverse.com puts the cookies wish history needs (cookie_token_v2,
account_id_v2, account_mid_v2) on .hoyoverse.com. The cookies API needs this permission to read
them. No requests are made to HoYoverse and no scripts run on its pages.
```

**Host permissions: http://localhost/* and http://127.0.0.1/***
```
Paimon's Planner can also run on the user's own computer. These let the popup check that a
local page really is the planner (it asks /api/meta) and, after the user confirms, send the
login to it. Nothing leaves the user's computer in that case.
```

**Why there's no permission for the hosted planner sites:** a hosted planner answers the
helper's link request from any origin (a plain `text/plain` POST that the site answers with
`Access-Control-Allow-Origin: *`), so the helper doesn't need `<all_urls>` or any broad host
permission. Include this sentence if a reviewer asks how it reaches the planner site.

### Remote code

```
No, I am not using remote code. All JavaScript is packaged in the extension (popup.js), and
the extension pages' content security policy only allows scripts from the extension itself.
```

### Data usage (Chrome's checkboxes)

What user data does the extension collect? Tick only:

- **Authentication information**: yes. The HoYoLAB sign-in cookies are sent, after the user
  confirms, to the Paimon's Planner site the user has open, which uses them to read the user's
  game data.

Leave everything else unticked: personally identifiable information, health, financial and
payment, personal communications, location, web history, user activity and website content.
(The current tab's address is read on the user's device only, at the moment they click the
icon, and isn't collected or sent anywhere.)

Certify all three:

- I do not sell or transfer user data to third parties, outside of the approved use cases.
- I do not use or transfer user data for purposes that are unrelated to my item's single
  purpose.
- I do not use or transfer user data to determine creditworthiness or for lending purposes.

## Notes for reviewers (both stores)

```
This extension links a HoYoLAB (Genshin Impact community site) login to a Paimon's Planner
site, a fan-made planner that individuals run for themselves and their friends.

To see the interface: click the toolbar icon on any page. Without a planner tab it shows the
three steps and a form to enter a planner address and code by hand.

To test the full flow you need your own HoYoLAB account (we can't share credentials) and a
running planner. [If you host one during review, add its address here: open it, go to
Account → Link → "I use Google, Apple or Facebook" → Start linking, then click the icon.]

The extension sends the HoYoLAB cookies only to the planner address shown in the popup, only
after the user presses "Link my account", only over https (or to localhost), and with
redirects refused. It stores no cookies and makes no other network requests.
```
