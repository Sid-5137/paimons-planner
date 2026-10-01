# Publishing the helper to the Chrome Web Store and Edge Add-ons

Once it's in the stores, friends install the helper with one click instead of unzipping a
folder and turning on Developer mode. You do every step below yourself: creating the
accounts, paying the Chrome fee and pressing Submit. Plan about an hour, plus review time.

Everything to paste is in `listing.md`. The images are in this folder.

## Before you start

1. **Give the privacy policy a permanent address.** Both stores ask for a privacy policy
   link, and it has to keep working. A quick-tunnel link (`…trycloudflare.com`) changes every
   time you run `host.cmd`, so it won't do.
   - First replace `CONTACT_EMAIL` at the bottom of `PRIVACY.md` with an email address you're
     happy to show publicly (both stores also show a contact email on the listing).
   - Then pick one:
     - **Later, on Fly.io:** the planner site will serve the policy at
       `https://<your-app>.fly.dev/helper-privacy`. Use that.
     - **Now:** paste `PRIVACY.md` into a public GitHub Gist (gist.github.com → "Create
       public gist", name it `privacy.md`) or a Google Doc shared as "Anyone with the link can
       view", and use that link.
2. **Build the upload.** From the repo root:
   ```
   python extension/tools/package.py
   ```
   It writes `dist/paimons-planner-helper-1.0.0.zip` (manifest at the root of the zip, as the
   stores want) and lists the files inside.
3. **Try that exact zip once.** Unzip it to a folder, open `chrome://extensions`, turn on
   Developer mode, click **Load unpacked** and pick the folder. Link an account on your own
   planner and on the friends' site. Then remove this test copy, so you don't end up with two
   helpers once the store one is installed.
4. **About the name.** "Paimon" is a HoYoverse character and HoYoLAB is a HoYoverse
   trademark. The description says the helper is fan-made and not affiliated, which helps, but
   a reviewer could still object to the name. Publishing as **Unlisted** (Chrome) / **Hidden**
   (Edge) keeps it to people with the link and draws less attention. If the planner is
   renamed before a public launch, rename the helper too (`name` in `manifest.json`).

## Chrome Web Store

1. Open the **Chrome Web Store Developer Dashboard**: https://chrome.google.com/webstore/devconsole
   and sign in with the Google account that should own the listing. Turn on 2-Step
   Verification for that account first; the dashboard requires it.
2. **Register as a developer:** accept the developer agreement and pay the one-time **US$5**
   registration fee.
3. **Account** tab: set a publisher name (for example "Paimon's Planner"), add and verify the
   contact email, and answer the trader question. For a free hobby project, "non-trader" is
   usually right.
4. Click **New item** and upload `dist/paimons-planner-helper-1.0.0.zip`.
5. **Store listing** tab:
   - Description: the "Detailed description" from `listing.md`.
   - Category: Productivity → Tools. Language: English.
   - Store icon: `extension/icons/icon-128.png`.
   - Screenshots: the three `screenshot-*.png` files, in order.
   - Small promo tile: `promo-small-440x280.png`.
   - Homepage and support links: optional (see `listing.md`).
6. **Privacy** tab:
   - Single purpose: paste from `listing.md`.
   - Permission justifications: paste each one (activeTab, cookies, storage, host
     permissions).
   - Remote code: "No, I am not using remote code".
   - Data usage: tick only **Authentication information**, then tick the three
     certifications.
   - Privacy policy: the permanent link from "Before you start".
7. **Distribution** tab: Free, visibility **Unlisted**, all regions.
8. Click **Submit for review**. Reviews often take a few days; extensions that read cookies
   can take longer. You get an email either way. If it's rejected, the email says why; fix it,
   bump the version (see "Updating" below) and resubmit.
9. Once approved, copy the listing link and send it to friends, and ask for the planner's
   Account → Link page to point to it (the downloadable zip can stay as a fallback).

## Microsoft Edge Add-ons

1. Open **Partner Center**: https://partner.microsoft.com/dashboard/microsoftedge/overview and
   sign in with a Microsoft account. Register for the Microsoft Edge program (free; choose an
   individual account) and fill in the contact details.
2. Click **Create new extension** and upload the same zip.
3. **Availability:** visibility **Hidden** (only people with the link can install it), all
   markets.
4. **Properties:** category Productivity, the privacy policy link, a support contact (email
   or the planner's `/feedback` page), mature content: no.
5. **Store listings → English:**
   - Description: the "Detailed description" from `listing.md` (Edge needs at least 250
     characters; it has more).
   - Short description: the one from `listing.md`.
   - Extension store logo: `logo-300.png`.
   - Small promotional tile: `promo-small-440x280.png`.
   - Screenshots: the three `screenshot-*.png` files.
6. **Submission options → Notes for certification:** paste "Notes for reviewers" from
   `listing.md`. If you run the friends' site during review, add its address there.
7. Click **Publish**. Edge reviews take up to about 7 business days.
8. Once it's live, share the Edge listing link the same way as the Chrome one. Edge can also
   install from the Chrome Web Store, but its own listing is smoother for Edge users.

## Updating later

1. Change the files in `extension/`, then raise `"version"` in `extension/manifest.json`
   (for example `1.0.0` → `1.0.1`). The stores refuse an upload with the same version.
2. If the popup's look changed, rerun the image scripts (see `listing.md`).
3. Run `python extension/tools/package.py` again.
4. Chrome: open the item → **Package** → **Upload new package** → **Submit for review**.
   Edge: open the extension → **Update** → upload → **Publish**.
5. Friends' browsers pick up the new version by themselves within a few hours.

The planner's download (`/api/helper.zip`) always serves the files in `extension/`, so it
updates when you update the planner.
