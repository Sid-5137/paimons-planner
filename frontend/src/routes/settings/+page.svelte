<script lang="ts">
	import { api, ApiError, currentProfileKey, downloadExport } from '$lib/api';
	import { timeAgo } from '$lib/format';
	import { session } from '$lib/session.svelte';
	import type { GameDataInfo } from '$lib/types';

	let confirming = $state<string | null>(null);
	let message = $state<string | null>(null);
	let gamedata = $state<GameDataInfo | null>(null);
	let checking = $state(false);
	let copied = $state(false);

	const privateLink = $derived.by(() => {
		if (session.meta?.mode !== 'hosted') return null;
		const key = currentProfileKey();
		return key ? `${location.origin}/#key=${key}` : null;
	});

	async function copyLink() {
		if (!privateLink) return;
		try {
			await navigator.clipboard.writeText(privateLink);
			copied = true;
			setTimeout(() => (copied = false), 2000);
		} catch {
			message = 'Copy failed; select the link and copy it by hand.';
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

<h1 class="text-3xl sm:text-4xl">Your data</h1>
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
			<button class="btn btn-ghost" onclick={copyLink}>{copied ? 'Copied ✓' : 'Copy link'}</button>
		</div>
		<p class="text-xs text-lost">
			Treat it like a password: anyone with this link can see and change your data here.
		</p>
	</section>
{/if}

<div class="mt-6 space-y-4">
	{#each session.accounts as a (a.uid)}
		<div class="panel flex flex-wrap items-center justify-between gap-4 p-5">
			<div>
				<p class="font-display text-xl text-gold-200">UID {a.uid}</p>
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
