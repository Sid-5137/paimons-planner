// Paimon's Planner helper.
//
// Reads your HoYoLAB sign-in cookies (including the HttpOnly ones a web page can't see) and,
// only after you press "Link my account", sends them to the Paimon's Planner site open in
// your current tab. A friend's site is recognised by the one-time code in its address
// (…#helper=CODE), which ties the login to your private profile there. The planner on your
// own computer (http://localhost) needs no code.
//
// Rules this file keeps:
// - The login only goes to the planner tab you opened this popup on (or an address you typed),
//   and only after you confirm on a screen that shows that address. https only, except a
//   planner running on this computer.
// - Redirects are refused, so the login can't be bounced to another site.
// - Cookies are never stored and never logged. The only thing stored is the address of the
//   last planner you linked to, so the popup can offer to open it again.

'use strict';

const HOYOLAB_HOME = 'https://www.hoyolab.com/home';
const HOYOVERSE_ACCOUNT = 'https://account.hoyoverse.com/';

// The only cookies read or sent. The planner needs ltoken_v2 + ltuid_v2 for characters and
// cookie_token_v2 + account_id_v2 + account_mid_v2 for wish history (backend:
// app/sources/hoyolab.py, ROSTER_COOKIES / WISH_COOKIES).
const SENT = [
  'ltoken_v2',
  'ltuid_v2',
  'ltmid_v2',
  'cookie_token_v2',
  'account_id_v2',
  'account_mid_v2'
];
const ROSTER = ['ltoken_v2', 'ltuid_v2'];
const WISHES = ['cookie_token_v2', 'account_id_v2', 'account_mid_v2'];
const COOKIE_DOMAINS = ['hoyolab.com', 'hoyoverse.com'];

const CODE_IN_URL = /[#&]helper=([A-Za-z0-9-]{6,24})/;
const CODE_CHARS = /^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6,24}$/; // as the planner makes them
const LOCAL_HOSTS = ['localhost', '127.0.0.1'];
const SEND_TIMEOUT_MS = 60000;
const CHECK_TIMEOUT_MS = 3000;

const START_LINKING = 'choose "I use Google, Apple or Facebook" and press Start linking';

const state = {
  login: null, // { cookies, usable, accountId, canWishes }: in memory only, never stored
  target: null, // { origin, host, local, code, tabId }: where the login would go
  last: null // origin of the last planner linked from here (not secret)
};

const $ = (id) => document.getElementById(id);

function show(name) {
  for (const view of document.querySelectorAll('.view')) {
    view.hidden = view.id !== `view-${name}`;
  }
}

// --- Addresses ------------------------------------------------------------------------------

function normalizeCode(text) {
  return String(text || '')
    .toUpperCase()
    .replace(/[\s-]/g, '');
}

/** A page address → { origin, host, local, code, path } if a planner could live there. */
function readAddress(text) {
  let url;
  try {
    url = new URL(String(text || '').trim());
  } catch {
    return null;
  }
  const local = url.protocol === 'http:' && LOCAL_HOSTS.includes(url.hostname);
  if (url.protocol !== 'https:' && !local) return null; // logins only travel over https
  if (url.username || url.password) return null;
  const m = CODE_IN_URL.exec(url.hash);
  return {
    origin: url.origin,
    host: url.host, // punycode for international names, so look-alike letters show plainly
    local,
    code: m ? normalizeCode(m[1]) : null,
    path: url.pathname
  };
}

/** What someone typed: "name.trycloudflare.com", "localhost:8000" or a full address. */
function readTypedAddress(text) {
  let raw = String(text || '').trim();
  if (!raw) return null;
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(raw)) {
    const host = raw.split(/[/:?#]/)[0].toLowerCase();
    raw = (LOCAL_HOSTS.includes(host) ? 'http://' : 'https://') + raw;
  }
  return readAddress(raw);
}

/** "local" or "hosted" if a Paimon's Planner answers at this local origin, else null. */
async function localPlannerMode(origin) {
  try {
    const res = await fetch(`${origin}/api/meta`, {
      credentials: 'omit',
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(CHECK_TIMEOUT_MS)
    });
    if (!res.ok) return null;
    const meta = await res.json();
    return meta && (meta.mode === 'local' || meta.mode === 'hosted') ? meta.mode : null;
  } catch {
    return null;
  }
}

async function activeTab() {
  try {
    // activeTab: clicking the toolbar icon lets the popup see the open tab's address.
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    return tab ? { id: tab.id, url: tab.url || '' } : null;
  } catch {
    return null;
  }
}

// --- HoYoLAB login --------------------------------------------------------------------------

const usable = (set) => ROSTER.every((k) => set[k]) || WISHES.every((k) => set[k]);
const accountIdOf = (set) => set.account_id_v2 || set.ltuid_v2 || '';

async function readLogin() {
  const sets = [];
  for (const domain of COOKIE_DOMAINS) {
    const found = {};
    for (const c of await chrome.cookies.getAll({ domain })) {
      if (SENT.includes(c.name) && c.value && !(c.name in found)) found[c.name] = c.value;
    }
    sets.push(found);
  }
  // Use one account's cookies: start from the domain with a usable login, and fill gaps from
  // the other domain only when it belongs to the same HoYoverse account.
  let [first, second] = sets;
  if (!usable(first) && usable(second)) [first, second] = [second, first];
  const cookies = { ...first };
  const id = accountIdOf(first);
  const otherId = accountIdOf(second);
  if (!id || !otherId || id === otherId) {
    for (const [name, value] of Object.entries(second)) if (!cookies[name]) cookies[name] = value;
  }
  const accountId = accountIdOf(cookies);
  return {
    cookies,
    usable: usable(cookies),
    accountId: /^\d{1,20}$/.test(accountId) ? accountId : '',
    canWishes: WISHES.every((k) => cookies[k])
  };
}

async function readLoginSafely() {
  try {
    return await readLogin();
  } catch {
    return { cookies: {}, usable: false, accountId: '', canWishes: false };
  }
}

// --- Views ----------------------------------------------------------------------------------

function showStart(hint) {
  $('start-hint').hidden = !hint;
  $('start-hint').textContent = hint || '';

  const signedIn = state.login && state.login.usable;
  $('step-hoyolab').classList.toggle('done', !!signedIn);
  $('step-hoyolab-status').textContent = signedIn
    ? `Done${state.login.accountId ? `: account ID ${state.login.accountId}` : ''}.`
    : 'Not signed in yet. Google, Apple and Facebook sign-ins work too.';
  $('start-signin').hidden = !!signedIn;

  $('open-last').hidden = !state.last;
  if (state.last) $('open-last').textContent = `Open ${new URL(state.last).host}`;
  if (state.last && !$('manual-site').value) $('manual-site').value = state.last;
  show('start');
}

function showSignin() {
  $('signin-host').textContent = state.target.host;
  $('signin-status').hidden = true;
  show('signin');
}

function showReady() {
  const { target, login } = state;
  $('ready-host').textContent = target.host;
  $('ready-origin').textContent = target.origin;
  $('ready-local').hidden = !target.local;
  $('ready-local').textContent = target.code
    ? 'A planner running on this computer'
    : 'Your own planner on this computer';
  $('ready-account').textContent = login.accountId ? `ID ${login.accountId}` : 'Found';
  $('ready-partial').hidden = login.canWishes;
  $('ready-link').disabled = false;
  show('ready'); // no autofocus on the button: a stray Enter mustn't send the login
}

function goTarget(target) {
  state.target = target;
  if (state.login && state.login.usable) showReady();
  else showSignin();
}

function showDone(link) {
  const fromTab = state.target.tabId != null;
  const list = $('done-accounts');
  list.replaceChildren();
  const accounts = Array.isArray(link.accounts)
    ? link.accounts.filter((a) => a && typeof a === 'object').slice(0, 6)
    : [];
  for (const a of accounts) {
    const item = document.createElement('li');
    const name = document.createElement('span');
    name.className = 'name';
    const rank = a.adventure_rank ? ` · AR ${a.adventure_rank}` : '';
    name.textContent = `${a.nickname || 'Traveler'}${rank}`;
    const uid = document.createElement('span');
    uid.className = 'uid';
    uid.textContent = `UID ${a.uid}`;
    item.append(name, uid);
    list.append(item);
  }
  list.hidden = accounts.length === 0;
  const noWishes = link.can_fetch_wishes === false;
  $('done-partial').hidden = !noWishes;
  $('done-hoyoverse').hidden = !noWishes;
  $('done-text').textContent = fromTab
    ? 'Go back to the planner tab — it updates by itself.'
    : 'Go back to your planner tab — it updates by itself.';
  $('done-back').textContent = fromTab ? 'Back to the planner' : 'Close';
  show('done');
}

// --- Errors ---------------------------------------------------------------------------------

const ACTIONS = {
  retry: { label: 'Try again', run: retry },
  signin: { label: 'Sign in to HoYoLAB', run: openHoyolab },
  close: { label: 'Close', run: () => window.close() }
};

function showError({ title, text, primary = 'close', secondary = null }) {
  $('error-title').textContent = title;
  $('error-text').textContent = text;
  const first = ACTIONS[primary];
  $('error-primary').textContent = first.label;
  $('error-primary').onclick = first.run;
  const second = secondary && ACTIONS[secondary];
  $('error-secondary').hidden = !second;
  if (second) {
    $('error-secondary').textContent = second.label;
    $('error-secondary').onclick = second.run;
  }
  show('error');
}

/** The planner's answer ({code, message} JSON, or just a status) → friendly words. */
function explain(status, body, target) {
  const code = body && typeof body.code === 'string' ? body.code : '';
  const said = body && typeof body.message === 'string' ? body.message.slice(0, 300) : '';
  switch (code) {
    case 'bad_code':
      return {
        title: 'This code expired',
        text: "This code expired or was already used. Click 'Start linking' on the site again, then click this icon again."
      };
    case 'bad_cookies':
      return {
        title: "HoYoLAB didn't accept the login",
        text: 'Your HoYoLAB sign-in may have run out. Sign out and back in at hoyolab.com, then click this icon again on the planner tab.',
        primary: 'signin',
        secondary: 'close'
      };
    case 'no_genshin':
      return {
        title: 'No Genshin Impact profile',
        text: "This HoYoLAB account has no Genshin Impact profile. If you have more than one account, sign in to HoYoLAB with the one you play on, then try again.",
        primary: 'signin',
        secondary: 'close'
      };
    case 'rate_limited':
      return {
        title: 'Too many tries',
        text: said || 'Too many tries in a short time. Wait a few minutes, then try again.',
        primary: 'retry',
        secondary: 'close'
      };
    case 'no_secure_storage':
      return {
        title: "The planner can't store logins",
        text: "The planner can't keep logins safely right now, so linking is switched off. Let the person who runs the site know."
      };
    case 'bad_request':
      return {
        title: 'Something went wrong',
        text: "The planner didn't understand the helper. Make sure you have the latest helper, then try again.",
        primary: 'retry',
        secondary: 'close'
      };
    default:
      break;
  }
  if (status === 401) {
    return {
      title: 'This planner needs a code',
      text: `On the planner's Link page, ${START_LINKING}. Then click this icon again on that tab.`
    };
  }
  if (status === 403 || status === 404 || status === 405) {
    return {
      title: "This site doesn't take the helper",
      text: `${target.host} didn't accept the helper. Check it's your Paimon's Planner site, or ask the person who runs it to update.`
    };
  }
  if (status === 429) {
    return {
      title: 'Too many tries',
      text: 'Too many tries in a short time. Wait a few minutes, then try again.',
      primary: 'retry',
      secondary: 'close'
    };
  }
  if (status >= 500) {
    return {
      title: 'The planner had a problem',
      text: `The planner ran into a problem (error ${status}). Wait a minute, then try again.`,
      primary: 'retry',
      secondary: 'close'
    };
  }
  return {
    title: "That didn't work",
    text: said || `The planner answered with an error (${status || 'unknown'}). Try again in a moment.`,
    primary: 'retry',
    secondary: 'close'
  };
}

function networkProblem(target, err) {
  if (err && err.name === 'TimeoutError') {
    return {
      title: 'No answer from the planner',
      text: 'The planner took too long to answer. Check the site still works, then try again.',
      primary: 'retry',
      secondary: 'close'
    };
  }
  const running = target.local ? ' and that the planner is running' : '';
  return {
    title: "Couldn't reach the planner",
    text: `Couldn't reach ${target.host}. Check the site still opens in a tab${running}. If you tried several times in a row, wait a few minutes, then try again.`,
    primary: 'retry',
    secondary: 'close'
  };
}

// --- Actions --------------------------------------------------------------------------------

function send(target, cookieText) {
  const helper = !!target.code;
  return fetch(`${target.origin}/api/link/${helper ? 'helper' : 'cookies'}`, {
    method: 'POST',
    // text/plain keeps the call to a friend's site a "simple" request, with no CORS preflight.
    // The site accepts it from the helper because the one-time code says whose profile it is.
    headers: { 'Content-Type': helper ? 'text/plain' : 'application/json' },
    body: JSON.stringify(
      helper ? { code: target.code, cookies: cookieText } : { cookies: cookieText }
    ),
    credentials: 'omit',
    cache: 'no-store',
    redirect: 'error', // never let a redirect carry the login to another address
    referrerPolicy: 'no-referrer',
    signal: AbortSignal.timeout(SEND_TIMEOUT_MS)
  });
}

async function link() {
  const target = state.target;
  $('ready-link').disabled = true; // one send per click, even on a double-click
  // Read the login again right before sending, in case it changed since the popup opened.
  state.login = await readLoginSafely();
  if (!state.login.usable) return showSignin();
  show('sending');

  const cookies = state.login.cookies;
  const cookieText = SENT.filter((k) => cookies[k])
    .map((k) => `${k}=${cookies[k]}`)
    .join('; ');
  let res;
  let body = null;
  try {
    res = await send(target, cookieText);
    body = await res.json().catch(() => null);
  } catch (err) {
    return showError(networkProblem(target, err));
  }
  if (!res.ok || !body || body.status !== 'linked') {
    return showError(explain(res.status, body, target));
  }
  await remember(target.origin);
  showDone(body.link || {});
}

async function retry() {
  state.login = await readLoginSafely();
  goTarget(state.target);
}

async function openTab(url) {
  try {
    await chrome.tabs.create({ url });
  } finally {
    window.close();
  }
}

function openHoyolab() {
  return openTab(HOYOLAB_HOME);
}

async function recheckLogin() {
  state.login = await readLoginSafely();
  if (state.login.usable) return showReady();
  $('signin-status').textContent =
    'Still no HoYoLAB login in this browser. Sign in at hoyolab.com, then check again.';
  $('signin-status').hidden = false;
}

async function backToPlanner() {
  const tabId = state.target && state.target.tabId;
  if (tabId != null) {
    try {
      await chrome.tabs.update(tabId, { active: true });
    } catch {
      // The tab may have been closed; nothing else to do.
    }
  }
  window.close();
}

// --- Manual address + code ------------------------------------------------------------------

function manualError(message) {
  $('manual-error').textContent = message || '';
  $('manual-error').hidden = !message;
}

async function manualSubmit(event) {
  event.preventDefault();
  manualError('');
  // The whole link (https://site/link#helper=CODE) pasted into the code box: split it up.
  const linkInCode = readAddress($('manual-code').value);
  if (linkInCode && linkInCode.code) {
    if (!$('manual-site').value.trim()) $('manual-site').value = linkInCode.origin;
    $('manual-code').value = linkInCode.code;
  }
  const siteText = $('manual-site').value;
  if (!siteText.trim()) {
    return manualError("Enter the planner's address, like https://your-planner.trycloudflare.com.");
  }
  const seen = readTypedAddress(siteText);
  if (!seen) {
    return manualError(
      'Use the address that starts with https:// (or http://localhost for a planner on this computer).'
    );
  }
  const code = normalizeCode($('manual-code').value) || seen.code; // a pasted link carries one
  if (code && !CODE_CHARS.test(code)) {
    return manualError(
      "That code doesn't look right. Copy the letters and digits shown on the planner's Link page."
    );
  }
  if (!code) {
    if (!seen.local) {
      return manualError(
        "Enter the code shown on the planner's Link page after you press Start linking."
      );
    }
    $('manual-go').disabled = true;
    const mode = await localPlannerMode(seen.origin);
    $('manual-go').disabled = false;
    if (mode === 'hosted') {
      return manualError('This planner needs a code. Press Start linking on its Link page.');
    }
    if (mode !== 'local') {
      return manualError(`Couldn't find Paimon's Planner at ${seen.host}. Is it running?`);
    }
  }
  goTarget({ origin: seen.origin, host: seen.host, local: seen.local, code, tabId: null });
}

function manualSiteInput() {
  // Someone pasted a whole link (https://site/link#helper=CODE): fill in the code for them.
  const seen = readTypedAddress($('manual-site').value);
  if (seen && seen.code && !$('manual-code').value.trim()) $('manual-code').value = seen.code;
}

// --- Storage (just the last planner address) ------------------------------------------------

async function loadLast() {
  try {
    // "base" is where version 0.2 kept your own planner's address.
    const { lastOrigin, base } = await chrome.storage.local.get(['lastOrigin', 'base']);
    const seen = readTypedAddress(lastOrigin || base || '');
    return seen ? seen.origin : null;
  } catch {
    return null;
  }
}

async function remember(origin) {
  try {
    await chrome.storage.local.set({ lastOrigin: origin });
    await chrome.storage.local.remove('base');
  } catch {
    // Not important: it only pre-fills the address next time.
  }
}

// --- Start ----------------------------------------------------------------------------------

/** What the open tab means: a planner to link to, or a hint for the start screen. */
async function fromTab(tab) {
  const seen = tab && tab.url ? readAddress(tab.url) : null;
  if (!seen) return { hint: null };
  const target = { origin: seen.origin, host: seen.host, local: seen.local, tabId: tab.id };
  if (seen.code) return { target: { ...target, code: seen.code } };
  if (seen.local) {
    const mode = await localPlannerMode(seen.origin);
    if (mode === 'local') return { target: { ...target, code: null } };
    if (mode === 'hosted') {
      return { hint: `This planner needs a one-time code. On its Link page, ${START_LINKING}.` };
    }
    return { hint: null };
  }
  if (seen.path === '/link' || seen.path.startsWith('/link/')) {
    return {
      hint: `On a planner's Link page? Choose "I use Google, Apple or Facebook" and press Start linking, then click this icon again.`
    };
  }
  return { hint: null };
}

function wire() {
  $('start-signin').addEventListener('click', openHoyolab);
  $('open-last').addEventListener('click', () => openTab(`${state.last}/link`));
  $('manual-form').addEventListener('submit', manualSubmit);
  $('manual-site').addEventListener('input', manualSiteInput);
  $('signin-open').addEventListener('click', openHoyolab);
  $('signin-recheck').addEventListener('click', recheckLogin);
  $('ready-link').addEventListener('click', link);
  $('ready-cancel').addEventListener('click', () => window.close());
  $('done-back').addEventListener('click', backToPlanner);
  $('done-hoyoverse').addEventListener('click', () => openTab(HOYOVERSE_ACCOUNT));
}

async function start() {
  $('version').textContent = `v${chrome.runtime.getManifest().version}`;
  wire();
  const [tab, login, last] = await Promise.all([activeTab(), readLoginSafely(), loadLast()]);
  state.login = login;
  state.last = last;
  const found = await fromTab(tab);
  if (found.target) goTarget(found.target);
  else showStart(found.hint);
}

document.addEventListener('DOMContentLoaded', start);
