<script lang="ts">
	import { api, ApiError, currentProfileKey, downloadExport } from '$lib/api';
	import { timeAgo } from '$lib/format';
	import { session } from '$lib/session.svelte';
	import type { GameDataInfo } from '$lib/types';
	import Icon from '$lib/components/Icon.svelte';

	let confirming = $state<string | null>(null);
	let message = $state<string | null>(null);
	let gamedata = $state<GameDataInfo | null>(null);
	let checking = $state(false);
	let copied = $state<string | null>(null);

	const privateLink = $derived.by(() => {
		if (session.meta?.mode !== 'hosted') return null;
		const key = currentProfileKey();
		return key ? `${location.origin}/#key=${key}` : null;
	});

	async function copyText(text: string | null, which: string) {
		if (!text) return;
		try {
			await navigator.clipboard.writeText(text);
			copied = which;
			setTimeout(() => (copied = null), 2000);
		} catch {
			message = 'Copy failed; select the link and copy it by hand.';
		}
	}

	// The owner's own address: the friends' site link and a phone link to their own data.
	const owner = $derived(session.meta?.mode === 'local');
	const publicUrl = $derived(session.meta?.public_url ?? null);
	let phoneKey = $state<string | null>(null);
	const phoneLink = $derived(publicUrl && phoneKey ? `${publicUrl}/#key=${phoneKey}` : null);

	async function makePhoneLink() {
		try {
			phoneKey = (await api.makePhoneLink()).key;
			await session.refresh();
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'Could not make the link.';
		}
	}

	async function removePhoneLink() {
		try {
			await api.removePhoneLink();
			phoneKey = null;
			await session.refresh();
			message = 'Phone link turned off. Anyone who had it can no longer open your data.';
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'Could not turn it off.';
		}
	}

	$effect(() => {
		api
			.gamedata()
			.then((g) => (gamedata = g))
			.catch(() => (gamedata = null));
	});

	const CHECK_RESULT: Record<string, string> = {
		current: 'Game data is already up to date.',
		updated: 'Downloaded new game data (banners, events, characters).',
		rejected: 'The new game data looked incomplete, so we kept what you had.',
		busy: 'Already checking…'
	};

	async function checkGamedata() {
		checking = true;
		message = null;
		try {
			const r = await api.refreshGamedata();
			message = CHECK_RESULT[r.status];
			gamedata = await api.gamedata();
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'Could not check for updates.';
		} finally {
			checking = false;
		}
	}

	async function remove(uid: string) {
		try {
			await api.deleteAccount(uid);
			confirming = null;
			message = `Deleted all data for UID ${uid}.`;
			await session.refresh();
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'Delete failed.';
		}
	}

	async function exportUid(uid: string) {
		try {
			await downloadExport(uid);
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'Export failed.';
		}
	}
</script>

<svelte:head><title>Your data · Paimon's Planner</title></svelte:head>

<h1 class="page-title">Your data</h1>
<p class="mt-1 text-sm text-night-400">
	Export your wish history as a UIGF file (a backup that other trackers can read), or delete it.
</p>

{#if message}
	<div class="panel mt-4 px-5 py-3 text-sm text-gold-200">{message}</div>
{/if}

{#if privateLink}
	<section class="panel mt-6 space-y-3 p-6 text-sm text-night-300">
		<h2 class="text-lg">Your private link</h2>
		<p>
			This site has no passwords: your data belongs to this browser. To open it on your phone or
			another computer (or after clearing this browser), use this link.
		</p>
		<div class="flex flex-wrap items-center gap-2">
			<code
				class="min-w-0 flex-1 truncate rounded-lg bg-night-950/80 px-3 py-2 text-xs text-gold-200"
				>{privateLink}</code
			>
			<button class="btn btn-ghost" onclick={() => copyText(privateLink, 'private')}>
				<Icon name={copied === 'private' ? 'check' : 'copy'} size={16} />
				{copied === 'private' ? 'Copied' : 'Copy link'}
			</button>
		</div>
		<p class="text-xs text-lost">
			Treat it like a password: anyone with this link can see and change your data here.
		</p>
	</section>
{/if}

{#if owner}
	<section class="mt-6 grid gap-4 md:grid-cols-2">
		<div class="panel flex flex-col gap-3 p-5 text-sm text-night-300">
			<div class="flex items-center gap-2.5">
				<span class="grid h-8 w-8 place-items-center rounded-lg bg-gold-400/10 text-gold-300">
					<Icon name="globe" size={17} />
				</span>
				<h2 class="text-base">Friends' site</h2>
				<span
					class="chip ml-auto {publicUrl
						? 'bg-guaranteed/10 text-guaranteed'
						: 'bg-white/[0.05] text-night-400'}">{publicUrl ? 'Online' : 'Offline'}</span
				>
			</div>
			{#if publicUrl}
				<p>Send this link to your friends. It changes each time you start <b>host.cmd</b>.</p>
				<div class="flex items-center gap-2">
					<code
						class="min-w-0 flex-1 truncate rounded-lg bg-night-950/80 px-3 py-2 text-xs text-gold-200"
						>{publicUrl}</code
					>
					<button class="btn btn-ghost px-3" onclick={() => copyText(publicUrl, 'public')}>
						<Icon name={copied === 'public' ? 'check' : 'copy'} size={16} />
						<span class="sr-only sm:not-sr-only">{copied === 'public' ? 'Copied' : 'Copy'}</span>
					</button>
				</div>
			{:else}
				<p>
					Start <b>host.cmd</b> to put the site online for friends. You keep using this address; your
					data stays yours.
				</p>
			{/if}
		</div>

		<div class="panel flex flex-col gap-3 p-5 text-sm text-night-300">
			<div class="flex items-center gap-2.5">
				<span class="grid h-8 w-8 place-items-center rounded-lg bg-gold-400/10 text-gold-300">
					<Icon name="phone" size={17} />
				</span>
				<h2 class="text-base">Open on your phone</h2>
				{#if session.meta?.phone_link}
					<span class="chip ml-auto bg-guaranteed/10 text-guaranteed">On</span>
				{/if}
			</div>
			{#if phoneLink}
				<p>Open this on your phone (it goes through the friends' site):</p>
				<div class="flex items-center gap-2">
					<code
						class="min-w-0 flex-1 truncate rounded-lg bg-night-950/80 px-3 py-2 text-xs text-gold-200"
						>{phoneLink}</code
					>
					<button class="btn btn-ghost px-3" onclick={() => copyText(phoneLink, 'phone')}>
						<Icon name={copied === 'phone' ? 'check' : 'copy'} size={16} />
						<span class="sr-only sm:not-sr-only">{copied === 'phone' ? 'Copied' : 'Copy'}</span>
					</button>
				</div>
				<p class="text-xs text-lost">
					Like a password: anyone with it can see and change your data.
				</p>
			{:else if publicUrl}
				<p>
					A private link that opens your own data on the friends' site.
					{session.meta?.phone_link ? 'Making a new one turns the old one off.' : ''}
				</p>
				<div class="flex flex-wrap gap-2">
					<button class="btn btn-gold" onclick={makePhoneLink}>
						{session.meta?.phone_link ? 'Make a new link' : 'Make my phone link'}
					</button>
					{#if session.meta?.phone_link}
						<button class="btn btn-ghost" onclick={removePhoneLink}>Turn off</button>
					{/if}
				</div>
			{:else}
				<p>Works while the friends' site is online (start <b>host.cmd</b>).</p>
				{#if session.meta?.phone_link}
					<button class="btn btn-ghost self-start" onclick={removePhoneLink}
						>Turn off phone link</button
					>
				{/if}
			{/if}
		</div>
	</section>
{/if}

<div class="mt-6 space-y-4">
	{#each session.accounts as a (a.uid)}
		<div class="panel flex flex-wrap items-center justify-between gap-4 p-5">
			<div>
				<p class="font-display text-lg font-semibold text-night-100">
					{a.nickname ? `${a.nickname} · ` : ''}UID {a.uid}
				</p>
				<p class="text-sm text-night-400">
					{a.region_label} · {a.wish_count.toLocaleString()} wishes · updated {timeAgo(
						a.last_import_at
					)}
				</p>
			</div>
			<div class="flex flex-wrap gap-2">
				<button class="btn btn-ghost" onclick={() => exportUid(a.uid)}>Export UIGF</button>
				{#if confirming === a.uid}
					<button class="btn bg-lost/90 text-night-950 hover:bg-lost" onclick={() => remove(a.uid)}>
						Yes, delete everything
					</button>
					<button class="btn btn-ghost" onclick={() => (confirming = null)}>Cancel</button>
				{:else}
					<button
						class="btn btn-ghost border-lost/40 text-lost"
						onclick={() => (confirming = a.uid)}
					>
						Delete
					</button>
				{/if}
			</div>
		</div>
	{:else}
		<div class="panel p-6 text-night-300">
			No wish history yet. <a href="/import" class="text-gold-400 underline">Import your wishes</a>
		</div>
	{/each}
</div>

{#if gamedata}
	<section class="panel mt-8 flex flex-wrap items-center gap-4 p-6 text-sm text-night-300">
		<div class="min-w-0 flex-1 space-y-1">
			<h2 class="text-lg">Game data</h2>
			<p>
				Banners, characters, Abyss and Theater schedules from {gamedata.date ??
					'an unknown date'}{gamedata.refreshed ? ' (downloaded by the app)' : ''}.
			</p>
			<p class="text-xs text-night-400">
				{gamedata.auto_hours > 0
					? `Checked for updates every ${gamedata.auto_hours === 24 ? 'day' : `${gamedata.auto_hours} hours`} while the app runs.`
					: 'Automatic updates are off.'}
			</p>
		</div>
		{#if session.meta?.mode === 'local'}
			<button
				class="btn btn-ghost"
				disabled={checking || gamedata.checking}
				onclick={checkGamedata}
			>
				{checking ? 'Checking… (can take a minute)' : 'Check for updates'}
			</button>
		{/if}
	</section>
{/if}

<section class="panel mt-8 space-y-2 p-6 text-sm text-night-300">
	<h2 class="text-lg">Privacy</h2>
	<p>
		Your wish link contains a temporary key (it expires after about a day). We use it once to read
		your history from HoYoverse and never store or log it.
	</p>
	<p>
		What we keep: your UID and your wish records (item, time, banner). The wish history only covers
		the last 12 months, so importing now and then keeps older wishes safe here.
	</p>
</section>
