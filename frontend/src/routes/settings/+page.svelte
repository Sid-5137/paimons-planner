<script lang="ts">
	import { api, ApiError, currentProfileKey, downloadExport } from '$lib/api';
	import { timeAgo } from '$lib/format';
	import { session } from '$lib/session.svelte';
	import type { GameDataInfo } from '$lib/types';
	import Icon from '$lib/components/Icon.svelte';

	let confirming = $state<string | null>(null);
	let message = $state<string | null>(null);
	let gamedata = $state<GameDataInfo | null>(null);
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

	$effect(() => {
		api
			.gamedata()
			.then((g) => (gamedata = g))
			.catch(() => (gamedata = null));
	});

	// Username (chosen at setup; shown instead of in-game names).
	let name = $state('');
	let editingName = $state(false);
	async function saveName(e: Event) {
		e.preventDefault();
		try {
			session.profile = await api.setUsername(name);
			editingName = false;
			message = 'Username saved.';
		} catch (err) {
			message = err instanceof ApiError ? err.message : 'Could not save that name.';
		}
	}

	// Delete my account: everything goes after 7 days unless cancelled.
	let confirmDelete = $state(false);
	async function scheduleDeletion() {
		try {
			session.profile = await api.scheduleDeletion();
			confirmDelete = false;
		} catch (err) {
			message = err instanceof ApiError ? err.message : 'Could not schedule the deletion.';
		}
	}
	async function cancelDeletion() {
		try {
			session.profile = await api.cancelDeletion();
			message = 'Deletion cancelled. Your account stays.';
		} catch (err) {
			message = err instanceof ApiError ? err.message : 'Could not cancel it. Try again.';
		}
	}
	const deleteOn = $derived(
		session.profile?.delete_after
			? new Date(session.profile.delete_after).toLocaleString(undefined, {
					weekday: 'long',
					day: 'numeric',
					month: 'long',
					hour: '2-digit',
					minute: '2-digit'
				})
			: null
	);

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

<section class="panel mt-6 flex flex-wrap items-center gap-4 p-5 text-sm text-night-300">
	<div class="min-w-0 flex-1">
		<p class="label mb-1">Your username</p>
		{#if editingName}
			<form class="flex flex-wrap gap-2" onsubmit={saveName}>
				<input class="input max-w-64 py-2" maxlength="24" bind:value={name} />
				<button class="btn btn-gold py-2" disabled={name.trim().length < 2}>Save</button>
				<button type="button" class="btn btn-ghost py-2" onclick={() => (editingName = false)}
					>Cancel</button
				>
			</form>
		{:else}
			<p class="font-display text-lg font-semibold text-night-100">
				{session.profile?.username ?? 'Not set yet'}
			</p>
			<p class="text-xs text-night-400">Shown instead of your in-game name.</p>
		{/if}
	</div>
	{#if !editingName}
		<button
			class="btn btn-ghost"
			onclick={() => ((name = session.profile?.username ?? ''), (editingName = true))}
			>{session.profile?.username ? 'Change' : 'Choose a username'}</button
		>
	{/if}
</section>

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

<div class="mt-6 space-y-4">
	{#each session.accounts as a (a.uid)}
		<div class="panel flex flex-wrap items-center justify-between gap-4 p-5">
			<div>
				<p class="font-display text-lg font-semibold text-night-100">UID {a.uid}</p>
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
	</section>
{/if}

{#if session.accounts.length || session.profile?.username}
	<section class="panel mt-8 flex flex-wrap items-center gap-4 p-6 text-sm text-night-300">
		<div class="min-w-0 flex-1 space-y-1">
			<h2 class="text-lg">Log out</h2>
			<p>
				{session.meta?.mode === 'hosted'
					? 'Your planner disappears from this browser but stays saved. Log in with the same HoYoverse account (or use your private link above) to come back.'
					: 'Your planner disappears from this browser until you log back in. Everything stays saved on this computer.'}
			</p>
		</div>
		<button class="btn btn-ghost" onclick={() => (session.askLogout = true)}>
			<Icon name="logout" size={16} /> Log out
		</button>
	</section>
{/if}

<section class="panel mt-8 space-y-3 border-lost/20 p-6 text-sm text-night-300">
	<h2 class="text-lg">Delete my account</h2>
	{#if deleteOn}
		<p class="text-night-100">
			Your account is set to be deleted on <b>{deleteOn}</b>. Syncing has stopped. Until then you
			can change your mind.
		</p>
		<button class="btn btn-gold" onclick={cancelDeletion}>Cancel deletion</button>
	{:else}
		<p>
			Deletes everything: your username, game accounts, wish history, characters, problem reports
			and your saved HoYoverse login. It happens 7 days after you ask, so you can cancel if you
			change your mind. Backup copies made before then are removed within 14 days.
		</p>
		{#if confirmDelete}
			<div class="flex flex-wrap gap-2">
				<button class="btn bg-lost/90 text-night-950 hover:bg-lost" onclick={scheduleDeletion}>
					Yes, delete my account in 7 days
				</button>
				<button class="btn btn-ghost" onclick={() => (confirmDelete = false)}>Keep it</button>
			</div>
		{:else}
			<button class="btn btn-ghost border-lost/40 text-lost" onclick={() => (confirmDelete = true)}>
				Delete my account
			</button>
		{/if}
	{/if}
</section>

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
