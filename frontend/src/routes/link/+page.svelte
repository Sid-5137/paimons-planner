<script lang="ts">
	import Icon from '$lib/components/Icon.svelte';
	import UidLookup from '$lib/components/UidLookup.svelte';
	import { goto, replaceState } from '$app/navigation';
	import { onMount } from 'svelte';
	import { api, ApiError, waitForRun } from '$lib/api';
	import { solveCaptcha } from '$lib/geetest';
	import { timeAgo } from '$lib/format';
	import { session } from '$lib/session.svelte';

	const hosted = $derived(session.meta?.mode === 'hosted');
	import type { ImportStatus, LinkInfo } from '$lib/types';

	type Method = 'password' | 'cookies';
	type Step = 'form' | 'captcha' | 'email_code' | 'working';

	let method = $state<Method>('password');
	let step = $state<Step>('form');
	let account = $state('');
	let password = $state('');
	let emailCode = $state('');
	let cookieText = $state('');
	let flowId = $state<string | null>(null);
	let error = $state<string | null>(null);
	let notice = $state<string | null>(null);

	let links = $state<LinkInfo[]>([]);
	let secureStorage = $state(true);
	let syncing = $state<Record<number, ImportStatus | null>>({});

	onMount(() => {
		loadLinks();
		// The browser helper links from its own popup; pick that up when the user comes back.
		const onFocus = () => loadLinks();
		window.addEventListener('focus', onFocus);
		return () => window.removeEventListener('focus', onFocus);
	});

	let copied = $state<string | null>(null);
	async function copyPath(text: string) {
		try {
			await navigator.clipboard.writeText(text);
			copied = text;
			setTimeout(() => (copied = null), 2000);
		} catch {
			/* the user can select it by hand */
		}
	}

	// Browser helper on a hosted site: a one-time code (tied to this browser's private profile)
	// goes in this page's address, where the helper reads it when its icon is clicked.
	let helper = $state<{ code: string; until: number; before: number } | null>(null);
	let helperError = $state<string | null>(null);
	let helperTimer: ReturnType<typeof setInterval> | undefined;

	async function startHelper() {
		helperError = null;
		try {
			const r = await api.helperCode();
			helper = { code: r.code, until: Date.now() + r.expires_in * 1000, before: links.length };
			replaceState(`#helper=${r.code}`, {});
			clearInterval(helperTimer);
			helperTimer = setInterval(watchHelper, 3000);
		} catch (e) {
			helperError = e instanceof ApiError ? e.message : 'Could not start linking.';
		}
	}

	async function watchHelper() {
		if (!helper) return;
		if (Date.now() > helper.until) {
			stopHelper();
			helperError = 'The code expired. Press Start linking again.';
			return;
		}
		// Logged in before with this HoYoverse account: the helper brought that planner back.
		const { key } = await api.linkHandoff().catch(() => ({ key: null }));
		if (key) {
			stopHelper();
			await session.signIn(key);
			await loadLinks();
			const newest = links[links.length - 1];
			welcomeBack();
			if (newest) await sync(newest.id);
			return;
		}
		const before = helper.before;
		await loadLinks();
		const fresh = links.length > before ? links[links.length - 1] : null;
		if (fresh) {
			stopHelper();
			await onLinked(fresh);
		}
	}

	function stopHelper() {
		clearInterval(helperTimer);
		helper = null;
		replaceState(location.pathname, {});
	}

	onMount(() => () => clearInterval(helperTimer));

	async function loadLinks() {
		try {
			const res = await api.links();
			links = res.links;
			secureStorage = res.secure_storage;
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not load your links.';
		}
	}

	function reset() {
		step = 'form';
		flowId = null;
		emailCode = '';
	}

	async function loginStep(
		extra: { captcha?: Record<string, string>; email_code?: string; new_code?: boolean } = {}
	) {
		error = null;
		codeLimited = false;
		const before = step;
		step = 'working';
		try {
			const res = await api.login({ account, password, flow_id: flowId, ...extra });
			if (res.status === 'captcha') {
				flowId = res.flow_id;
				step = 'captcha';
				notice = 'HoYoverse wants a quick captcha.';
				try {
					const answer = await solveCaptcha(res.captcha);
					notice = null;
					await loginStep({ captcha: answer });
				} catch (e) {
					error = e instanceof Error ? e.message : 'Captcha failed.';
					reset();
				}
			} else if (res.status === 'email_code') {
				flowId = res.flow_id;
				step = 'email_code';
				notice = res.note ?? 'HoYoverse emailed you a verification code. Enter it below.';
			} else {
				await onLinked(res.link);
			}
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Sign-in failed.';
			// A mistyped code, or a new code asked for too soon, keeps the same code box:
			// retyping costs no new email.
			if (
				e instanceof ApiError &&
				before === 'email_code' &&
				(e.code === 'code_wrong' || e.code === 'code_recent')
			) {
				step = 'email_code';
				notice = null;
				return;
			}
			// HoYoverse stopped emailing codes to this account: point at the ways in that need none.
			codeLimited = e instanceof ApiError && e.code === 'code_rate_limited';
			reset();
		}
	}

	let codeLimited = $state(false);
	function useInstead(where: 'helper' | 'uid') {
		error = null;
		codeLimited = false;
		if (where === 'helper') {
			method = 'cookies';
			reset();
			document.getElementById('link-form')?.scrollIntoView({ behavior: 'smooth' });
		} else {
			document.getElementById('uid-lookup')?.scrollIntoView({ behavior: 'smooth' });
		}
	}

	async function linkWithCookies() {
		error = null;
		codeLimited = false;
		step = 'working';
		try {
			const res = await api.linkCookies(cookieText);
			await onLinked(res.link);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Linking failed.';
			step = 'form';
		}
	}

	async function onLinked(link: LinkInfo) {
		password = '';
		cookieText = '';
		emailCode = '';
		reset();
		if (link.signed_in_key) {
			await session.signIn(link.signed_in_key);
			welcomeBack();
		} else {
			notice = `Linked! Found ${link.accounts.length} Genshin ${link.accounts.length === 1 ? 'account' : 'accounts'}. Syncing now…`;
		}
		await loadLinks();
		await sync(link.id);
	}

	function welcomeBack() {
		notice = `Welcome back${session.profile?.username ? `, ${session.profile.username}` : ''}! Your planner is here. Syncing now…`;
	}

	async function sync(id: number) {
		error = null;
		try {
			const { id: runId } = await api.syncLink(id);
			const final = await waitForRun(runId, (s) => (syncing = { ...syncing, [id]: s }));
			await session.refresh();
			await loadLinks();
			if (final.status === 'done') {
				notice = final.error
					? `Synced, with a note: ${final.error.message}`
					: `Synced! ${final.added} new ${final.added === 1 ? 'wish' : 'wishes'} and your characters are up to date.`;
			} else {
				error = final.error?.message ?? 'Sync failed.';
			}
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Sync failed.';
		} finally {
			syncing = { ...syncing, [id]: null };
		}
	}

	async function unlink(id: number) {
		try {
			await api.unlink(id);
			notice = 'Unlinked. Your saved login was deleted; your wish history stays.';
			await loadLinks();
			await session.refresh();
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not unlink.';
		}
	}

	function open(uid: string) {
		session.select(uid);
		goto(`/u/${uid}`);
	}
</script>

<svelte:head><title>Link account · Paimon's Planner</title></svelte:head>

<div class="mx-auto max-w-3xl">
	<h1 class="page-title">Your HoYoverse account</h1>
	<p class="mt-2 text-night-300">
		Link once and your wishes and characters update with one click. No game links, no scripts.
	</p>

	{#if notice}
		<div
			class="panel mt-5 border-guaranteed/30 px-5 py-3 text-sm text-guaranteed"
			aria-live="polite"
		>
			{notice}
		</div>
	{/if}
	{#if error}
		<div class="panel mt-5 border-lost/40 px-5 py-3 text-sm text-lost" role="alert">
			{error}
			{#if codeLimited}
				<div class="mt-3 flex flex-wrap gap-2">
					<button class="btn btn-ghost py-1.5 text-night-100" onclick={() => useInstead('helper')}
						>Use the browser helper</button
					>
					<button class="btn btn-ghost py-1.5 text-night-100" onclick={() => useInstead('uid')}
						>Just my UID</button
					>
				</div>
			{/if}
		</div>
	{/if}

	{#if links.length}
		<section class="mt-6 space-y-3">
			{#each links as link (link.id)}
				{@const run = syncing[link.id]}
				<div class="panel p-5">
					<div class="flex flex-wrap items-start justify-between gap-3">
						<div>
							<p class="text-xs font-semibold tracking-wider text-gold-400 uppercase">
								Linked · {link.method === 'password'
									? 'signed in'
									: link.method === 'helper'
										? 'via the browser helper'
										: 'via cookies'}
							</p>
							<p class="mt-1 text-sm text-night-400">
								Last sync {timeAgo(link.last_sync_at)}
								{#if link.can_fetch_wishes === false}· characters only (no wish access){/if}
							</p>
						</div>
						<div class="flex flex-wrap gap-2">
							<button class="btn btn-gold" disabled={!!run} onclick={() => sync(link.id)}>
								{run ? 'Syncing…' : 'Sync now'}
							</button>
							<button
								class="btn btn-ghost"
								disabled={!!run}
								onclick={() => unlink(link.id)}
								title="Deletes the saved HoYoverse login; your data stays"
							>
								Unlink
							</button>
							<button class="btn btn-ghost" onclick={() => (session.askLogout = true)}>
								<Icon name="logout" size={16} /> Log out
							</button>
						</div>
					</div>
					{#if run}
						<p class="mt-3 text-sm text-night-300">
							{run.stage ?? 'Starting…'} · {run.fetched} wishes read
						</p>
					{/if}
					{#if link.last_error && !run}
						<p class="mt-3 text-sm text-lost">{link.last_error}</p>
					{/if}
					<div class="mt-4 grid gap-2 sm:grid-cols-2">
						{#each link.accounts as a (a.uid)}
							<button
								class="flex items-center justify-between rounded-xl bg-night-800/70 px-4 py-3 text-left transition hover:bg-night-700/70"
								onclick={() => open(a.uid)}
							>
								<span>
									<span class="block font-display text-lg text-gold-200">UID {a.uid}</span>
									<span class="text-xs text-night-400">
										{a.region_label}{a.adventure_rank ? ` · AR ${a.adventure_rank}` : ''}
									</span>
								</span>
								<span class="text-gold-400">→</span>
							</button>
						{/each}
					</div>
				</div>
			{/each}
		</section>
	{/if}

	<section class="panel mt-6 p-6" id="link-form">
		<h2 class="text-xl">{links.length ? 'Link another account' : 'Link your account'}</h2>

		{#if !secureStorage}
			<p class="mt-3 text-sm text-lost">
				This computer has no secure place to keep your login, so linking is turned off.
			</p>
		{:else}
			<div class="segmented mt-4 flex w-full sm:inline-flex sm:w-auto" role="tablist">
				<button
					role="tab"
					class="flex-1 sm:flex-none"
					aria-selected={method === 'password'}
					onclick={() => ((method = 'password'), reset())}>Email & password</button
				>
				<button
					role="tab"
					class="flex-1 sm:flex-none"
					aria-selected={method === 'cookies'}
					onclick={() => ((method = 'cookies'), reset())}>I use Google, Apple or Facebook</button
				>
			</div>

			{#if method === 'password'}
				<form
					class="mt-5 space-y-4"
					onsubmit={(e) => {
						e.preventDefault();
						if (step === 'email_code') loginStep({ email_code: emailCode });
						else loginStep();
					}}
				>
					<label class="block">
						<span class="label">HoYoverse email or username</span>
						<input
							class="input"
							autocomplete="username"
							bind:value={account}
							disabled={step !== 'form'}
							required
						/>
					</label>
					<label class="block">
						<span class="label">Password</span>
						<input
							class="input"
							type="password"
							autocomplete="current-password"
							bind:value={password}
							disabled={step !== 'form'}
							required
						/>
					</label>
					{#if step === 'email_code'}
						<label class="block">
							<span class="label">Code from your email</span>
							<span class="mb-1 block text-xs text-night-400"
								>Mistyped it? Just fix it and press Verify: that doesn't send another email.</span
							>
							<input
								class="input tracking-[0.3em]"
								inputmode="numeric"
								autocomplete="one-time-code"
								bind:value={emailCode}
								required
							/>
						</label>
					{/if}
					<div class="flex flex-wrap items-center gap-3">
						<button class="btn btn-gold" disabled={step === 'working' || step === 'captcha'}>
							{step === 'working'
								? 'Signing in…'
								: step === 'captcha'
									? 'Waiting for captcha…'
									: step === 'email_code'
										? 'Verify'
										: 'Link account'}
						</button>
						{#if step === 'email_code'}
							<button
								type="button"
								class="btn btn-ghost"
								onclick={() => {
									emailCode = '';
									loginStep({ new_code: true });
								}}>Email me a new code</button
							>
						{/if}
						{#if step !== 'form'}
							<button type="button" class="btn btn-ghost" onclick={reset}>Start over</button>
						{/if}
					</div>
				</form>
				<ul class="mt-5 space-y-2 text-xs text-night-400">
					<li class="flex gap-2">
						<Icon name="check" size={14} class="mt-px text-guaranteed" stroke={2.4} />
						{hosted
							? 'Your password passes through this site to HoYoverse once and is never saved or logged.'
							: 'Your password goes straight from this app to HoYoverse and is never saved.'}
					</li>
					<li class="flex gap-2">
						<Icon name="check" size={14} class="mt-px text-guaranteed" stroke={2.4} />
						{hosted
							? "We keep HoYoverse's login token, encrypted, on the computer that runs this site. Unlink any time to delete it."
							: "We keep HoYoverse's login token, encrypted with Windows' built-in protection, on this PC only. Unlink any time to delete it."}
					</li>
					<li class="flex gap-2">
						<Icon name="check" size={14} class="mt-px text-guaranteed" stroke={2.4} />
						Read-only: we only read wishes, characters and stats. Nothing in the game changes.
					</li>
				</ul>
			{:else}
				<div class="mt-5 space-y-4 text-sm text-night-300">
					{#if hosted}
						<div class="rounded-xl border border-gold-400/25 bg-gold-400/[0.05] p-4">
							<div class="flex items-center gap-3">
								<span
									class="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-gold-400/15 text-gold-300"
								>
									<Icon name="puzzle" size={18} />
								</span>
								<div>
									<p class="font-display text-base font-semibold text-night-100">
										On a computer: the browser helper
									</p>
									<p class="text-xs text-night-400">
										For Google, Apple and Facebook logins, no password needed. Chrome or Edge.
									</p>
								</div>
							</div>
							<p class="label mt-4">Install once</p>
							<ol class="list-decimal space-y-1.5 pl-5">
								<li>
									<a href="/api/helper.zip" class="text-gold-300 underline" download
										>Download the helper</a
									> and unzip it (right-click → Extract all).
								</li>
								<li>
									Open <code class="text-gold-200">chrome://extensions</code> (Edge:
									<code class="text-gold-200">edge://extensions</code>) in the address bar and turn
									on
									<b class="text-night-100">Developer mode</b>.
								</li>
								<li>
									Click <b class="text-night-100">Load unpacked</b> and choose the unzipped
									<code class="text-gold-200">paimons-planner-helper</code> folder. Then click the
									puzzle-piece icon and the pin next to
									<b class="text-night-100">Paimon's Planner helper</b>, so its gold star stays in
									your toolbar.
								</li>
							</ol>
							<p class="label mt-4">Then</p>
							<ol class="list-decimal space-y-1.5 pl-5" start="4">
								<li>
									Sign in at <a
										href="https://www.hoyolab.com"
										target="_blank"
										rel="noopener"
										class="text-gold-300 underline">hoyolab.com</a
									> in the same browser, then come back to this tab.
								</li>
								<li>Press <b class="text-night-100">Start linking</b> below.</li>
								<li>
									Click the gold star (<b class="text-night-100">Paimon's Planner helper</b>) in
									your toolbar while on this tab, check it shows this site's address, and press
									<b class="text-night-100">Link my account</b>. This page updates by itself.
								</li>
							</ol>
							{#if helper}
								<div class="mt-4 rounded-xl border border-white/[0.07] bg-night-950/60 p-3">
									<p class="flex items-start gap-2 text-night-100">
										<span class="mt-1.5 h-2 w-2 shrink-0 animate-pulse rounded-full bg-guaranteed"
										></span>
										<span
											>Ready. Click the gold star in your toolbar and press <b>Link my account</b
											>.</span
										>
									</p>
									<p class="mt-1 text-xs text-night-400">
										Waiting for the helper… (the code lasts 10 minutes)
									</p>
									<p class="mt-3 text-xs text-night-400">
										Not on this tab? In the helper open
										<b class="text-night-200">Enter the site address and code yourself</b> and type:
									</p>
									<div class="mt-2 grid gap-2 sm:grid-cols-2">
										{#each [['Site', location.origin], ['Code', helper.code]] as [label, value] (label)}
											<div class="flex items-center gap-2">
												<span class="w-9 shrink-0 text-xs text-night-400">{label}</span>
												<code
													class="min-w-0 flex-1 truncate rounded-lg bg-night-900 px-2 py-1.5 text-xs text-gold-200"
													>{value}</code
												>
												<button
													class="btn btn-ghost shrink-0 px-2.5 py-1 text-xs"
													onclick={() => copyPath(value)}
													aria-label="Copy {label.toLowerCase()}"
												>
													<Icon name={copied === value ? 'check' : 'copy'} size={14} />
												</button>
											</div>
										{/each}
									</div>
									<button class="mt-3 text-xs text-night-400 underline" onclick={stopHelper}
										>Cancel</button
									>
								</div>
							{:else}
								<button class="btn btn-gold mt-4" onclick={startHelper}>Start linking</button>
							{/if}
							{#if helperError}<p class="mt-2 text-sm text-lost">{helperError}</p>{/if}
							<p class="mt-3 text-[11px] text-night-400">
								The helper only sends your login to the site it shows you, after you press the
								button. <a href="/helper-privacy" class="underline">Privacy policy</a>
							</p>
						</div>
						<p class="text-xs text-night-400">
							On a phone? Give your HoYoverse account a password (steps below) and use the
							<button
								class="text-gold-400 underline"
								onclick={() => ((method = 'password'), reset())}>Email & password</button
							> tab, or look up your UID at the bottom of this page to see your showcase characters.
						</p>
					{:else}
						<div class="rounded-xl border border-gold-400/30 bg-gold-400/5 p-4">
							<p class="font-display text-lg text-gold-200">Easiest: the browser helper</p>
							<p class="mt-1">
								Log in at hoyolab.com the way you always do (Google works), then click one button.
								No password needed.
							</p>
							<p class="mt-3 text-xs font-semibold tracking-wider text-night-400 uppercase">
								Install once (Chrome or Edge)
							</p>
							<ol class="mt-1 list-decimal space-y-1.5 pl-5">
								<li>
									In the address bar, open <code class="text-gold-200">chrome://extensions</code>
									(Edge:
									<code class="text-gold-200">edge://extensions</code>).
								</li>
								<li>Turn on <b class="text-gold-200">Developer mode</b>.</li>
								<li>
									Click <b class="text-gold-200">Load unpacked</b> and choose this folder:
									{#if session.meta?.extension_dir}
										<span class="mt-1 flex items-center gap-2">
											<code
												class="min-w-0 flex-1 truncate rounded-lg bg-night-950/80 px-2 py-1 text-xs text-gold-200"
												>{session.meta.extension_dir}</code
											>
											<button
												class="btn btn-ghost shrink-0 px-3 py-1 text-xs"
												onclick={() => copyPath(session.meta!.extension_dir!)}
												>{copied === session.meta.extension_dir ? 'Copied ✓' : 'Copy'}</button
											>
										</span>
									{:else}
										<code class="text-gold-200">extension</code> in the Paimon's Planner folder.
									{/if}
								</li>
							</ol>
							<p class="mt-3 text-xs font-semibold tracking-wider text-night-400 uppercase">
								Then, any time
							</p>
							<ol class="mt-1 list-decimal space-y-1.5 pl-5">
								<li>
									Log in at <a
										href="https://www.hoyolab.com"
										target="_blank"
										rel="noopener"
										class="text-gold-400 underline">hoyolab.com</a
									> in the same browser.
								</li>
								<li>
									Click the gold star (<b class="text-gold-200">Paimon's Planner helper</b>) in your
									toolbar while on this tab → <b class="text-gold-200">Link my account</b>. This
									page updates when you come back.
								</li>
							</ol>
						</div>
					{/if}

					<details class="rounded-xl border border-white/10 bg-night-950/40 p-4">
						<summary class="cursor-pointer text-night-200">
							Or give your account a password and sign in normally
						</summary>
						<ol class="mt-3 list-decimal space-y-1.5 pl-5">
							<li>
								Open <a
									href="https://account.hoyoverse.com/"
									target="_blank"
									rel="noopener"
									class="text-gold-400 underline">account.hoyoverse.com</a
								> and log in the way you usually do.
							</li>
							<li>
								Go to <b class="text-gold-200">Account Security</b> and set a password (or use
								<b class="text-gold-200">Having problems? → Forgot password?</b> on the login screen).
							</li>
							<li>
								Use the <button
									class="text-gold-400 underline"
									onclick={() => ((method = 'password'), reset())}>Email & password</button
								> tab.
							</li>
						</ol>
						<p class="mt-2 text-xs text-night-400">
							Not possible while HoYoverse has an email change on hold for your account; use the
							helper instead. See HoYoverse's <a
								href="https://support.hoyoverse.com/hc/en-us/articles/49686176595225-How-can-I-reset-my-password"
								target="_blank"
								rel="noopener"
								class="underline">help article</a
							>.
						</p>
					</details>

					<details class="rounded-xl border border-white/10 bg-night-950/40 p-4">
						<summary class="cursor-pointer text-night-200">
							Advanced: link with browser cookies instead
						</summary>
						<div class="mt-3 space-y-4">
							<ol class="list-decimal space-y-1.5 pl-5">
								<li>
									Open <a
										href="https://www.hoyolab.com"
										target="_blank"
										rel="noopener"
										class="text-gold-400 underline">hoyolab.com</a
									> in Chrome or Edge and log in.
								</li>
								<li>
									Press <b class="text-gold-200">F12</b>, open the
									<b class="text-gold-200">Application</b> tab, then
									<b class="text-gold-200">Cookies → https://www.hoyolab.com</b>.
								</li>
								<li>
									Copy each of these as <code class="text-gold-200">name=value</code>, one per line:
									<span class="text-gold-200">
										ltoken_v2, ltuid_v2, ltmid_v2, cookie_token_v2, account_id_v2, account_mid_v2</span
									>.
								</li>
							</ol>
							<textarea
								class="input h-32 resize-none font-mono text-xs"
								placeholder={'ltoken_v2=v2_…\nltuid_v2=…\ncookie_token_v2=v2_…'}
								bind:value={cookieText}
								spellcheck="false"
								autocomplete="off"></textarea>
							<button
								class="btn btn-gold"
								disabled={step === 'working' || cookieText.trim().length < 10}
								onclick={linkWithCookies}
							>
								{step === 'working' ? 'Linking…' : 'Link with cookies'}
							</button>
							<p class="text-xs text-night-400">
								Cookies expire after a while; if syncing stops working, paste fresh ones. They're
								stored encrypted {hosted
									? 'on the computer that runs this site'
									: 'on this PC only'}.
							</p>
						</div>
					</details>
				</div>
			{/if}
		{/if}
	</section>

	<section class="panel mt-6 p-6" id="uid-lookup">
		<h2 class="text-xl">No login: just your UID</h2>
		<p class="mt-1 text-sm text-night-400">
			See the characters in your in-game showcase (up to 12, with their builds) through
			Enka.Network. Teams, builds and artifacts work with them; wishes and resin need a link.
		</p>
		<div class="mt-4"><UidLookup compact /></div>
	</section>

	<p class="mt-6 text-center text-sm text-night-400">
		Prefer not to link? <a href="/import" class="text-gold-400 underline"
			>Import with a wish link or file</a
		>
	</p>
</div>
