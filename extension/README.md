# Paimon's Planner: Link HoYoLAB (browser helper)

This extension for Chrome and Edge links a HoYoverse account without a password, so it also works for Google, Apple and Facebook logins.

When you click **Link my account**, it:
1. Reads your HoYoLAB login cookies from `*.hoyolab.com` and `*.hoyoverse.com`. This includes the HttpOnly cookies that web pages can't read.
2. Sends them to your own Paimon's Planner (`http://localhost:8000` unless you change the address).

The only thing the extension stores is that address. It sends the cookies nowhere else. The planner encrypts them before saving (see `backend/app/secret_box.py`).

## Install (developer mode)
1. Open `chrome://extensions` (or `edge://extensions`).
2. Turn on **Developer mode**.
3. Click **Load unpacked** and choose this folder.

For the hosted Friends beta, publish the extension to the Chrome Web Store and Edge Add-ons so friends can install it in one click.
