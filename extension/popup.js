// Reads the HoYoLAB login cookies (including HttpOnly ones a web page can't see) and sends them
// to the user's own Paimon's Planner. Nothing is stored here except the planner address.

const WANTED = [
  'ltoken_v2',
  'ltuid_v2',
  'ltmid_v2',
  'cookie_token_v2',
  'account_id_v2',
  'account_mid_v2'
];
const DEFAULT_BASE = 'http://localhost:8000';

const $ = (id) => document.getElementById(id);

function show(message, tone) {
  const el = $('status');
  el.hidden = false;
  el.className = `status ${tone || ''}`;
  el.textContent = message;
}

async function getBase() {
  const { base } = await chrome.storage.local.get('base');
  return (base || DEFAULT_BASE).replace(/\/+$/, '');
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

async function link() {
  $('link').disabled = true;
  $('open-hoyolab').hidden = true;
  $('open-planner').hidden = true;
  try {
    const cookies = await collectCookies();
    const hasLogin = cookies.ltoken_v2 || cookies.cookie_token_v2;
    if (!hasLogin) {
      show("You're not logged in to HoYoLAB in this browser yet.", 'bad');
      $('open-hoyolab').hidden = false;
      return;
    }
    const base = await getBase();
    show('Linking…');
    const text = Object.entries(cookies)
      .map(([k, v]) => `${k}=${v}`)
      .join('; ');
    const res = await fetch(`${base}/api/link/cookies`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cookies: text })
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      show(body.message || `The planner refused the link (${res.status}).`, 'bad');
      return;
    }
    const accounts = body.link?.accounts ?? [];
    const names = accounts.map((a) => `${a.nickname || 'Traveler'} (UID ${a.uid})`).join(', ');
    let message = `Linked! ${names || 'Account found.'}`;
    if (body.link && body.link.can_fetch_wishes === false) {
      message +=
        '\n\nCharacters will sync, but wishes need one more login cookie. Log in at account.hoyoverse.com in this browser, then click Link again.';
    } else {
      message += '\n\nOpen the planner and press Sync now.';
    }
    show(message, 'good');
    $('open-planner').hidden = false;
  } catch (err) {
    show(
      "Couldn't reach Paimon's Planner. Is it running? (Check the planner address below.)",
      'bad'
    );
  } finally {
    $('link').disabled = false;
  }
}

document.addEventListener('DOMContentLoaded', async () => {
  $('base').value = await getBase();
  $('base').addEventListener('change', (e) =>
    chrome.storage.local.set({ base: e.target.value.trim() || DEFAULT_BASE })
  );
  $('link').addEventListener('click', link);
  $('open-hoyolab').addEventListener('click', () =>
    chrome.tabs.create({ url: 'https://www.hoyolab.com/' })
  );
  $('open-planner').addEventListener('click', async () =>
    chrome.tabs.create({ url: `${await getBase()}/link` })
  );
});
