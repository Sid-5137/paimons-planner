// Reads the HoYoLAB login cookies (including HttpOnly ones a web page can't see) and sends them
// to Paimon's Planner: either your own copy (the address below, http://localhost:8000 by
// default) or a friend's site. A friend's site is recognised by a one-time code in the address
// of its open tab (…#helper=CODE), which ties the login to your private profile there. The
// popup always shows where the login will go before anything is sent. Nothing is stored here
// except your own planner's address.

const WANTED = [
  'ltoken_v2',
  'ltuid_v2',
  'ltmid_v2',
  'cookie_token_v2',
  'account_id_v2',
  'account_mid_v2'
];
const DEFAULT_BASE = 'http://localhost:8000';
const HELPER = /[#&]helper=([A-Za-z0-9-]{6,24})/;

let target = null; // { base, code } for a friend's site; null means your own planner

const $ = (id) => document.getElementById(id);

function show(message, tone) {
  const el = $('status');
  el.hidden = false;
  el.className = `status ${tone || ''}`;
  el.textContent = message;
}

/** Just the site's origin: "https://x.example/link" and "x.example/" both become the origin. */
function origin(text) {
  try {
    const raw = String(text || '').trim();
    return new URL(/^https?:\/\//.test(raw) ? raw : `http://${raw}`).origin;
  } catch {
    return null;
  }
}

/** A friend's-site link key (https://site/…#helper=CODE) → { base, code }, else null. */
function parseKey(text) {
  try {
    const url = new URL(String(text || '').trim());
    const m = HELPER.exec(url.hash);
    if (!m) return null;
    const local = ['localhost', '127.0.0.1'].includes(url.hostname);
    if (url.protocol !== 'https:' && !local) return null; // logins only travel over https
    return { base: url.origin, code: m[1] };
  } catch {
    return null;
  }
}

async function fromActiveTab() {
  try {
    // activeTab: clicking the toolbar icon lets the popup read the open tab's address.
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    return tab && tab.url ? parseKey(tab.url) : null;
  } catch {
    return null;
  }
}

async function getBase() {
  const { base } = await chrome.storage.local.get('base');
  return origin(base) || DEFAULT_BASE;
}

async function render() {
  $('target').hidden = !target;
  $('own').hidden = !!target;
  if (target) $('target-origin').textContent = target.base;
  else $('own-base').textContent = await getBase();
}

async function collectCookies() {
  const found = {};
  for (const domain of ['hoyolab.com', 'hoyoverse.com']) {
    const cookies = await chrome.cookies.getAll({ domain });
    for (const c of cookies) {
      if (WANTED.includes(c.name) && c.value && !found[c.name]) found[c.name] = c.value;
    }
  }
  return found;
}

async function send(cookieText) {
  if (target) {
    // text/plain keeps this a "simple" request with no CORS preflight; the site accepts it
    // from the helper because the one-time code is what identifies you.
    return fetch(`${target.base}/api/link/helper`, {
      method: 'POST',
      headers: { 'Content-Type': 'text/plain' },
      body: JSON.stringify({ code: target.code, cookies: cookieText })
    });
  }
  return fetch(`${await getBase()}/api/link/cookies`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cookies: cookieText })
  });
}

async function link() {
  $('link').disabled = true;
  $('open-hoyolab').hidden = true;
  $('open-planner').hidden = true;
  try {
    const cookies = await collectCookies();
    if (!cookies.ltoken_v2 && !cookies.cookie_token_v2) {
      show("You're not logged in to HoYoLAB in this browser yet.", 'bad');
      $('open-hoyolab').hidden = false;
      return;
    }
    show('Linking…');
    const text = Object.entries(cookies)
      .map(([k, v]) => `${k}=${v}`)
      .join('; ');
    const res = await send(text);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      show(body.message || `The planner refused the link (${res.status}).`, 'bad');
      return;
    }
    const accounts = (body.link && body.link.accounts) || [];
    const names = accounts.map((a) => `${a.nickname || 'Traveler'} (UID ${a.uid})`).join(', ');
    let message = `Linked! ${names || 'Account found.'}`;
    if (body.link && body.link.can_fetch_wishes === false) {
      message +=
        '\n\nCharacters will sync, but wishes need one more login cookie. Log in at account.hoyoverse.com in this browser, then link again.';
    } else {
      message += target
        ? '\n\nGo back to the planner tab: it shows your account by itself. Press Sync now there.'
        : '\n\nOpen the planner and press Sync now.';
    }
    show(message, 'good');
    $('open-planner').hidden = false;
    if (target) target = { ...target, used: true };
  } catch (err) {
    show(
      target
        ? `Couldn't reach ${target.base}. Is the site still online?`
        : "Couldn't reach Paimon's Planner. Is it running? (Check its address below.)",
      'bad'
    );
  } finally {
    $('link').disabled = false;
  }
}

document.addEventListener('DOMContentLoaded', async () => {
  target = await fromActiveTab();
  $('base').value = await getBase();
  await render();

  $('base').addEventListener('change', async (e) => {
    await chrome.storage.local.set({ base: origin(e.target.value) || DEFAULT_BASE });
    e.target.value = await getBase();
    await render();
  });
  $('key').addEventListener('input', async (e) => {
    const parsed = parseKey(e.target.value);
    if (parsed) target = parsed;
    else if (!e.target.value.trim()) target = await fromActiveTab();
    $('key-error').hidden = !e.target.value.trim() || !!parsed;
    await render();
  });
  $('link').addEventListener('click', link);
  $('open-hoyolab').addEventListener('click', () =>
    chrome.tabs.create({ url: 'https://www.hoyolab.com/' })
  );
  $('open-planner').addEventListener('click', async () => {
    const base = target ? target.base : await getBase();
    chrome.tabs.create({ url: `${base}/link` });
  });
});
