<script lang="ts">
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { onDestroy } from 'svelte';
	import { api, ApiError } from '$lib/api';
	import { session } from '$lib/session.svelte';
	import type { ImportStatus } from '$lib/types';

	type Method = 'pc' | 'file' | 'mobile';
	let method = $state<Method>((page.url.searchParams.get('method') as Method) ?? 'pc');

	let link = $state('');
	let status = $state<ImportStatus | null>(null);
	let error = $state<string | null>(null);
	let busy = $state(false);
	let copied = $state(false);
	let fileResult = $state<
		{ uid: string; records: number; added: number; skipped: number }[] | null
	>(null);
	let timer: ReturnType<typeof setInterval> | null = null;

	const command = $derived(`irm ${page.url.origin}/get-wish-url.ps1 | iex`);
	const looksValid = $derived(/https?:\/\/\S+authkey=/.test(link));

	async function copyCommand() {
		try {
			await navigator.clipboard.writeText(command);
			copied = true;
			setTimeout(() => (copied = false), 2000);
		} catch {
			copied = false;
		}
	}

	async function pasteFromClipboard() {
		try {
			link = (await navigator.clipboard.readText()).trim();
		} catch {
			/* browser refused: the user can paste by hand */
		}
	}

	async function startImport() {
		error = null;
		status = null;
		busy = true;
		try {
			const { id } = await api.startImport(link.trim());
			link = ''; // don't keep the authkey around in the page
			poll(id);
		} catch (e) {
			busy = false;
			error = e instanceof ApiError ? e.message : 'Something went wrong.';
		}
	}

	function poll(id: string) {
		stopPolling();
		const tick = async () => {
			try {
				status = await api.importStatus(id);
				if (status.status !== 'running') {
					stopPolling();
					busy = false;
					if (status.status === 'done') await session.refresh();
				}
			} catch (e) {
				stopPolling();
				busy = false;
				error = e instanceof ApiError ? e.message : 'Lost contact with the server.';
			}
		};
		tick();
		timer = setInterval(tick, 800);
	}

	function stopPolling() {
		if (timer) clearInterval(timer);
		timer = null;
	}

	async function uploadFile(file: File | undefined) {
		if (!file) return;
		error = null;
		fileResult = null;
		busy = true;
		try {
			fileResult = (await api.importUigf(file)).accounts;
			await session.refresh();
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Upload failed.';
		} finally {
			busy = false;
		}
	}

	function openDashboard(uid: string) {
		session.select(uid);
		goto(`/u/${uid}`);
	}

	onDestroy(stopPolling);

	const tabs: { id: Method; label: string }[] = [
		{ id: 'pc', label: 'PC' },
		{ id: 'file', label: 'Export file' },
		{ id: 'mobile', label: 'Mobile / console' }
	];
</script>

<svelte:head><title>Import wishes · Paimon's Planner</title></svelte:head>

<div class="mx-auto max-w-3xl">
	<h1 class="text-3xl sm:text-4xl">Import your wishes</h1>
	<p class="mt-2 text-night-300">
		Takes about a minute. We only read your history, and the link is thrown away right after.
	</p>

	<a
		href="/link"
		class="panel mt-5 flex items-center justify-between gap-4 border-gold-400/30 p-4 transition hover:border-gold-400/60"
	>
		<span>
			<span class="block font-display text-lg text-gold-200"
				>Easier: link your HoYoverse account</span
			>
			<span class="text-sm text-night-300"
				>Wishes and characters update with one click, no scripts.</span
			>
		</span>
		<span class="text-gold-400">→</span>
	</a>

	<div
		class="mt-6 inline-flex rounded-full border border-gold-400/20 bg-night-900/60 p-1"
		role="tablist"
	>
		{#each tabs as tab (tab.id)}
			<button
				role="tab"
				aria-selected={method === tab.id}
				class="rounded-full px-4 py-1.5 text-sm transition {method === tab.id
					? 'bg-gold-400/20 text-gold-200'
					: 'text-night-300 hover:text-gold-200'}"
				onclick={() => (method = tab.id)}>{tab.label}</button
			>
		{/each}
	</div>

	{#if method === 'pc'}
		<ol class="mt-6 space-y-4">
			<li class="panel flex gap-4 p-5">
				<span class="step">1</span>
				<div>
					<h2 class="text-lg">Open your wish history in the game</h2>
					<p class="mt-1 text-sm text-night-300">
						In Genshin Impact, open <b class="text-gold-200">Wish</b> (F3), then
						<b class="text-gold-200">History</b>. Wait until the list loads. You can close the game
						afterwards.
					</p>
				</div>
			</li>

			<li class="panel flex gap-4 p-5">
				<span class="step">2</span>
				<div class="min-w-0 flex-1">
					<h2 class="text-lg">Copy your wish link</h2>
					<p class="mt-1 text-sm text-night-300">
						Press the <b class="text-gold-200">Windows key</b>, type
						<b class="text-gold-200">PowerShell</b>, and open it. Paste this command and press
						<b class="text-gold-200">Enter</b>. It finds the link on your PC and copies it for you.
					</p>
					<div class="mt-3 flex items-stretch gap-2">
						<code
							class="min-w-0 flex-1 overflow-x-auto rounded-xl border border-night-600 bg-night-950/80 px-4 py-3 font-mono text-sm whitespace-nowrap text-gold-200"
							>{command}</code
						>
						<button class="btn btn-ghost shrink-0" onclick={copyCommand}>
							{copied ? 'Copied ✓' : 'Copy'}
						</button>
					</div>
					<details class="mt-3 text-xs text-night-400">
						<summary class="cursor-pointer hover:text-night-200">What does this command do?</summary
						>
						<p class="mt-2">
							It downloads a short script from this site and runs it. The script reads the game's
							log to find where Genshin is installed, looks in the game's web cache for the
							wish-history link, and copies it to your clipboard. It doesn't change anything or send
							anything anywhere.
							<a href="/get-wish-url.ps1" target="_blank" class="text-gold-400 underline">
								Read the script
							</a>.
						</p>
					</details>
				</div>
			</li>

			<li class="panel flex gap-4 p-5">
				<span class="step">3</span>
				<div class="min-w-0 flex-1">
					<h2 class="text-lg">Paste it here</h2>
					<textarea
						class="input mt-3 h-24 resize-none font-mono text-xs"
						placeholder="https://public-operation-hk4e-sg.hoyoverse.com/…authkey=…"
						bind:value={link}
						disabled={busy}
						spellcheck="false"
						autocomplete="off"></textarea>
					<div class="mt-3 flex flex-wrap items-center gap-3">
						<button class="btn btn-gold" disabled={!looksValid || busy} onclick={startImport}>
							{busy ? 'Importing…' : 'Import wishes'}
						</button>
						<button class="btn btn-ghost" disabled={busy} onclick={pasteFromClipboard}>
							Paste from clipboard
						</button>
						{#if link && !looksValid}
							<span class="text-xs text-lost">That doesn't look like a wish link yet.</span>
						{/if}
					</div>
				</div>
			</li>
		</ol>
	{:else if method === 'file'}
		<div class="panel mt-6 p-6">
			<h2 class="text-lg">Import an export file</h2>
			<p class="mt-1 text-sm text-night-300">
				Coming from another tracker? Export your wishes as <b class="text-gold-200">UIGF</b> JSON (paimon.moe,
				Starward, HoYo.Gacha and others support it) and drop the file here. This also brings in wishes
				older than one year.
			</p>
			<label
				class="mt-5 flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-gold-400/30 bg-night-950/40 px-6 py-10 text-center transition hover:border-gold-400/60"
			>
				<span class="font-display text-lg text-gold-200">Choose a .json file</span>
				<span class="text-xs text-night-400">UIGF v2, v3 or v4</span>
				<input
					type="file"
					accept=".json,application/json"
					class="sr-only"
					disabled={busy}
					onchange={(e) => uploadFile(e.currentTarget.files?.[0])}
				/>
			</label>
			{#if fileResult}
				<div class="mt-5 space-y-2">
					{#each fileResult as r (r.uid)}
						<div
							class="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-night-800/60 px-4 py-3"
						>
							<span class="text-sm">
								UID <b class="text-gold-200">{r.uid}</b>: {r.added} new of {r.records} wishes
								{#if r.skipped}<span class="text-lost">· {r.skipped} unreadable</span>{/if}
							</span>
							<button class="btn btn-gold px-4 py-1.5" onclick={() => openDashboard(r.uid)}>
								Open dashboard
							</button>
						</div>
					{/each}
				</div>
			{/if}
		</div>
	{:else}
		<div class="panel mt-6 space-y-3 p-6 text-sm text-night-300">
			<h2 class="text-lg">On mobile or console?</h2>
			<p>
				The wish link is easiest to get on a PC. Your wish history belongs to your account, not the
				device, so if you can log in on a Windows PC once, use the <b class="text-gold-200">PC</b> steps
				there.
			</p>
			<p>
				Already use a tracker app on your phone? Export a UIGF file from it and use
				<button class="text-gold-400 underline" onclick={() => (method = 'file')}
					>Export file</button
				>.
			</p>
			<p class="text-night-400">
				Android users can also read the link with developer tools (adb), which is technical. Ask
				whoever runs this site if you need help.
			</p>
		</div>
	{/if}

	{#if status}
		<div class="panel mt-6 p-6" aria-live="polite">
			{#if status.status === 'running'}
				<div class="flex items-center gap-4">
					<span
						class="h-8 w-8 animate-spin rounded-full border-2 border-gold-400/30 border-t-gold-300"
					></span>
					<div>
						<p class="text-gold-200">Reading {status.stage ?? 'your history'}…</p>
						<p class="text-sm text-night-400">{status.fetched} wishes so far</p>
					</div>
				</div>
			{:else if status.status === 'done'}
				<p class="font-display text-2xl text-gold-200">All done!</p>
				<p class="mt-1 text-night-300">
					{status.added === 0
						? 'You were already up to date.'
						: `Imported ${status.added} new wishes`}
					{#if status.uid}for UID {status.uid}.{/if}
				</p>
				{#if status.uid}
					<button class="btn btn-gold mt-4" onclick={() => openDashboard(status!.uid!)}>
						See my pity →
					</button>
				{/if}
			{:else if status.error}
				<p class="text-lost">{status.error.message}</p>
			{/if}
		</div>
	{/if}

	{#if error}
		<div class="panel mt-6 border-lost/40 p-5 text-sm text-lost" role="alert">{error}</div>
	{/if}
</div>

<style>
	.step {
		display: flex;
		height: 2rem;
		width: 2rem;
		flex-shrink: 0;
		align-items: center;
		justify-content: center;
		border-radius: 9999px;
		border: 1px solid rgb(217 187 126 / 0.4);
		font-family: var(--font-display);
		color: var(--color-gold-200);
	}
</style>
