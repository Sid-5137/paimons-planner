<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import { timeAgo } from '$lib/format';
	import ArtifactPiece from '$lib/components/ArtifactPiece.svelte';
	import CharacterTabs from '$lib/components/CharacterTabs.svelte';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import type { ArtifactsView } from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	let data = $state<ArtifactsView | null>(null);
	let missing = $state(false);
	let error = $state<string | null>(null);
	let uploading = $state(false);
	let note = $state<string | null>(null);
	let fileInput = $state<HTMLInputElement | null>(null);

	function load(current: string) {
		api
			.artifacts(current)
			.then((r) => {
				if (current === uid) data = r;
			})
			.catch((e) => {
				if (current !== uid) return;
				if (e instanceof ApiError && e.status === 404) missing = true;
				else error = e instanceof ApiError ? e.message : 'Could not load artifacts.';
			});
	}

	$effect(() => {
		const current = uid;
		data = null;
		missing = false;
		error = null;
		load(current);
	});

	async function upload(e: Event) {
		const file = (e.currentTarget as HTMLInputElement).files?.[0];
		if (!file) return;
		uploading = true;
		error = null;
		note = null;
		try {
			const r = await api.importGood(uid, file);
			note = `Imported ${r.artifacts.toLocaleString()} artifacts and ${r.characters} characters.${
				r.unknown.length ? ` Not recognised: ${r.unknown.slice(0, 5).join(', ')}.` : ''
			}`;
			load(uid);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not import that file.';
		} finally {
			uploading = false;
			if (fileInput) fileInput.value = '';
		}
	}

	async function forget() {
		try {
			await api.forgetGood(uid);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not forget it. Try again.';
			return;
		}
		note = 'Forgot the GOOD file; back to the pieces your characters wear.';
		load(uid);
	}

	const moving = $derived(data?.characters.filter((c) => c.changes.length) ?? []);
	const keepers = $derived(data?.spare.filter((s) => s.verdict !== 'fodder') ?? []);
	const fodder = $derived(data?.spare.filter((s) => s.verdict === 'fodder') ?? []);
</script>

<svelte:head><title>Artifacts · Paimon's Planner</title></svelte:head>

<h1 class="page-title">Your characters</h1>
<CharacterTabs {uid} />

<input
	bind:this={fileInput}
	type="file"
	accept=".json,application/json"
	class="hidden"
	onchange={upload}
/>

{#if error}
	<div class="panel mt-6 p-5 text-lost">{error}</div>
{/if}

{#if missing}
	<div class="panel mt-6 p-8 text-center">
		<p class="font-display text-2xl text-gold-200">Link your account first</p>
		<p class="mt-2 text-night-300">Artifact advice is built from your synced characters.</p>
		<a href="/link" class="btn btn-gold mt-5">Link my account</a>
	</div>
{:else if !data}
	{#if !error}
		<div class="mt-6 space-y-4">
			<div class="panel h-20 animate-pulse"></div>
			<div class="panel h-64 animate-pulse"></div>
		</div>
	{/if}
{:else}
	<section class="panel mt-6 flex flex-wrap items-center gap-3 p-4">
		<div class="min-w-0 flex-1 basis-full text-sm sm:basis-0">
			{#if data.good}
				<p class="text-night-200">
					Using your whole inventory from <b class="text-gold-200">{data.good.source}</b>
					({data.good.artifacts.toLocaleString()} artifacts, imported {timeAgo(
						data.good.imported_at
					)}).
				</p>
				<p class="text-xs text-night-400">
					Re-import after you change things in game; the file is a snapshot.
				</p>
			{:else}
				<p class="text-night-200">Rated from the pieces your characters wear (from HoYoLAB).</p>
				<p class="text-xs text-night-400">
					For keep-or-fodder advice on everything in your bag, export a GOOD file from a scanner
					such as Inventory Kamera and import it here.
				</p>
			{/if}
			{#if note}<p class="mt-1 text-xs text-guaranteed">{note}</p>{/if}
		</div>
		<div class="flex gap-2">
			<button class="btn btn-gold" disabled={uploading} onclick={() => fileInput?.click()}>
				{uploading ? 'Importing…' : data.good ? 'Import again' : 'Import GOOD file'}
			</button>
			{#if data.good}<button class="btn btn-ghost" onclick={forget}>Forget it</button>{/if}
		</div>
	</section>

	<section class="mt-8">
		<h2 class="text-xl">Who should wear what</h2>
		<p class="text-sm text-night-400">
			Moves that make your account stronger overall. Characters in your best teams come first, and a
			swap only happens if the one giving a piece loses less than the one getting it gains.
		</p>
		{#if moving.length}
			<div class="mt-3 grid gap-4 lg:grid-cols-2">
				{#each moving as c (c.name)}
					<article class="panel tile p-4">
						<div class="flex items-center gap-3">
							<ItemIcon name={c.name} icon={c.icon} rarity={5} size={40} />
							<p class="flex-1 font-display text-lg text-gold-200">{c.name}</p>
							<span class="text-sm text-guaranteed tabular-nums"
								>+{(c.best_value - c.value).toFixed(1)} rolls</span
							>
						</div>
						<ul class="mt-3 space-y-3">
							{#each c.changes as ch (ch.slot_name)}
								<li class="rounded-xl bg-night-950/30 p-3">
									<p class="mb-2 text-xs text-night-400">
										{ch.slot_name}: {ch.from ? `take ${ch.from}'s` : 'from your bag'}{ch.replaces &&
										ch.from
											? ` (${ch.from} gets ${c.name}'s)`
											: ''}
									</p>
									<ArtifactPiece piece={ch.piece} detailed />
								</li>
							{/each}
						</ul>
					</article>
				{/each}
			</div>
		{:else}
			<p class="mt-3 text-night-300">Your pieces are already where they help most.</p>
		{/if}
	</section>

	<section class="mt-8">
		<h2 class="text-xl">Your characters' pieces</h2>
		<p class="text-sm text-night-400">
			Grades rate a piece's rolls for its wearer, against the best that rarity can roll (so a lucky
			4★ can be an A). ✗ means the main stat isn't one they want.
		</p>
		<div class="mt-3 space-y-3">
			{#each data.characters as c (c.name)}
				<article class="panel tile p-4">
					<div class="flex flex-wrap items-center gap-3">
						<ItemIcon name={c.name} icon={c.icon} rarity={5} size={40} />
						<div class="min-w-0 flex-1">
							<p class="font-display text-lg text-gold-200">{c.name}</p>
							<p class="text-xs text-night-400">
								{#if c.weakest}
									Replace first: <b class="text-night-200">{c.weakest.slot_name}</b>
									({!c.weakest.main_ok
										? 'wrong main stat'
										: c.weakest.rarity < 5
											? `${c.weakest.rarity}★, a 5★ will be much stronger`
											: `grade ${c.weakest.grade}`}){c.sets.length ? ` · aim for ${c.sets[0]}` : ''}
								{:else}
									No artifacts equipped{#if c.sets.length}; aim for {c.sets[0]}{/if}.
								{/if}
							</p>
						</div>
					</div>
					<div class="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5">
						{#each c.pieces as p, i (i)}
							{#if p}
								<ArtifactPiece piece={p} />
							{:else}
								<div
									class="flex h-10 items-center rounded-lg border border-dashed border-trim/15 px-2 text-[11px] text-night-400"
								>
									{['Flower', 'Plume', 'Sands', 'Goblet', 'Circlet'][i]}: empty
								</div>
							{/if}
						{/each}
					</div>
				</article>
			{/each}
		</div>
	</section>

	{#if data.good}
		<section class="mt-8">
			<h2 class="text-xl">Spare pieces</h2>
			<p class="text-sm text-night-400">
				Unequipped pieces: keep, level up, or use as fodder. "For" is who they suit best.
			</p>
			<div class="mt-3 flex flex-wrap gap-2 text-sm">
				<span class="chip bg-guaranteed/15 text-guaranteed">Keep {data.spare_counts.keep}</span>
				<span class="chip bg-gold-400/15 text-gold-200">Level {data.spare_counts.level}</span>
				<span class="chip bg-lost/15 text-lost">Fodder {data.spare_counts.fodder}</span>
			</div>
			{#if keepers.length}
				<div class="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
					{#each keepers as s (s.id)}
						<div class="panel tile p-3">
							<ArtifactPiece piece={s} detailed />
							<p class="mt-2 text-xs {s.verdict === 'keep' ? 'text-guaranteed' : 'text-gold-200'}">
								{s.verdict === 'keep' ? 'Keep' : 'Level'} · {s.why}
							</p>
						</div>
					{/each}
				</div>
			{/if}
			{#if fodder.length}
				<details class="mt-3 text-sm">
					<summary class="cursor-pointer text-night-300">
						Fodder ({data.spare_counts.fodder}{data.spare_counts.fodder > fodder.length
							? `, showing ${fodder.length}`
							: ''})
					</summary>
					<div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
						{#each fodder as s (s.id)}
							<div class="rounded-xl bg-night-950/30 p-2">
								<ArtifactPiece piece={s} />
								<p class="mt-1 text-[11px] text-night-400">{s.why}</p>
							</div>
						{/each}
					</div>
				</details>
			{/if}
		</section>
	{/if}
{/if}
