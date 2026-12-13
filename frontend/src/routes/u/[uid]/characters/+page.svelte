<script lang="ts">
	import Icon from '$lib/components/Icon.svelte';
	import CharacterTabs from '$lib/components/CharacterTabs.svelte';
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import { elementColor, timeAgo } from '$lib/format';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import Portrait from '$lib/components/Portrait.svelte';
	import { keptRoster, readRoster } from '$lib/roster';
	import { morph } from '$lib/morph.svelte';
	import { flip } from 'svelte/animate';
	import type { Character, Roster } from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	let roster = $state<Roster | null>(null);
	let missing = $state(false);
	let error = $state<string | null>(null);
	let element = $state<string>('');
	let role = $state<string>('');
	let q = $state('');
	let sort = $state<'level' | 'needs' | 'crit' | 'cons'>('level');
	// Back from a character's page: the same filters (SvelteKit keeps the scroll).
	export const snapshot = {
		capture: () => ({ element, role, q, sort }),
		restore: (kept: { element: string; role: string; q: string; sort: typeof sort }) =>
			({ element, role, q, sort } = kept)
	};
	let refreshing = $state(false);

	async function refreshShowcase() {
		refreshing = true;
		try {
			await api.lookupUid(uid);
			roster = await readRoster(uid);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not refresh the showcase.';
		} finally {
			refreshing = false;
		}
	}

	$effect(() => {
		const current = uid;
		roster = keptRoster(current);
		missing = false;
		error = null;
		readRoster(current)
			.then((r) => {
				if (current === uid) roster = r;
			})
			.catch((e) => {
				if (current !== uid || roster) return; // (what we have is better than an error)
				if (e instanceof ApiError && e.status === 404) missing = true;
				else error = e instanceof ApiError ? e.message : 'Could not load characters.';
			});
	});

	const elements = ['Pyro', 'Hydro', 'Anemo', 'Electro', 'Dendro', 'Cryo', 'Geo'];
	// Main DPS, Sub-DPS, Support (app/recommend/roles.py on the server).
	const ROLE_GROUPS = [
		{ key: 'dps', name: 'Main DPS', hint: 'On the field dealing most of the damage' },
		{ key: 'sub_dps', name: 'Sub-DPS', hint: 'Damage from off the field or in short bursts' },
		{ key: 'support', name: 'Support', hint: 'Heal, shield, buff or debuff for the team' }
	] as const;

	// Graded characters with the lowest score first; early/unbuilt ones last.
	function rankForWork(c: Character): number {
		return c.build.grade === '-' ? 1000 + (90 - c.level) : c.build.score;
	}

	const shown = $derived.by(() => {
		let list = (roster?.characters ?? []).filter(
			(c) =>
				(!element || c.element === element) &&
				(!role || c.role?.role === role || !!c.role?.also.some((a) => a.key === role)) &&
				(!q || c.name.toLowerCase().includes(q.trim().toLowerCase()))
		);
		if (sort === 'needs') list = [...list].sort((a, b) => rankForWork(a) - rankForWork(b));
		if (sort === 'crit') list = [...list].sort((a, b) => b.total_crit_value - a.total_crit_value);
		if (sort === 'cons') list = [...list].sort((a, b) => b.constellation - a.constellation);
		return list;
	});
	// With no role picked, the roster is grouped by each character's main role.
	const groups = $derived(
		role
			? [{ key: role, name: '', hint: '', list: shown }]
			: ROLE_GROUPS.map((g) => ({
					...g,
					list: shown.filter((c) => c.role?.role === g.key)
				})).filter((g) => g.list.length)
	);

	// The ring around a build grade: gold for S and A, grey for B, copper below.
	const gradeRing: Record<string, string> = {
		S: '#ffcc33',
		A: '#f1c570',
		B: '#a9adc1',
		C: '#b9876b',
		D: '#b9876b'
	};
	const iconFor = (name: string) => roster?.characters.find((c) => c.name === name);
	const href = (name: string) => `/u/${uid}/characters/${encodeURIComponent(name)}`;
	const shownName = (c: Character) => (c.name === 'Traveler' ? `${c.element} Traveler` : c.name);
</script>

<svelte:head><title>Characters · Paimon's Planner</title></svelte:head>

<div class="flex flex-wrap items-end justify-between gap-4">
	<div>
		<h1 class="page-title">Your characters</h1>
		{#if roster}
			<p class="page-sub">
				{roster.characters.length} characters · from {roster.source === 'enka'
					? 'your in-game showcase'
					: 'HoYoLAB'} · updated {timeAgo(roster.fetched_at)}
			</p>
		{/if}
	</div>
	{#if roster?.source === 'enka'}
		<button class="btn btn-ghost" disabled={refreshing} onclick={refreshShowcase}>
			{refreshing ? 'Refreshing…' : 'Refresh showcase'}
		</button>
	{:else}
		<a href="/link" class="btn btn-ghost">Sync</a>
	{/if}
</div>
{#if roster?.source === 'enka'}
	<p class="mt-2 text-xs text-night-400">
		Only the characters in your in-game showcase (up to 12) show here.
		<a href="/link" class="text-gold-400 underline">Link your account</a> to see all of them.
	</p>
{/if}
<CharacterTabs {uid} />

{#if error}
	<div class="panel mt-6 p-5 text-lost">{error}</div>
{:else if missing}
	<div class="panel mt-6 p-8 text-center">
		<p class="font-display text-2xl text-night-100">No characters yet</p>
		<p class="mx-auto mt-2 max-w-md text-night-300">
			Link your HoYoverse account and we'll bring in every character with their level,
			constellations, talents, weapon and artifacts.
		</p>
		<a href="/link" class="btn btn-gold mt-5">Link my account</a>
	</div>
{:else if !roster}
	<div class="skeleton mt-6 h-24"></div>
	<div class="mt-4 grid grid-cols-4 gap-3 sm:grid-cols-6 lg:grid-cols-8">
		{#each Array.from({ length: 16 }, (_, i) => i) as i (i)}<div
				class="skeleton aspect-square"
			></div>{/each}
	</div>
{:else}
	{#if roster.next_steps.length}
		<section class="parchment mt-6 p-4">
			<h2 class="text-base">Your next upgrades</h2>
			<ol class="mt-3 grid gap-2 sm:grid-cols-2">
				{#each roster.next_steps.slice(0, 4) as step, i (i)}
					{@const ch = iconFor(step.character)}
					<li>
						<a
							href={href(step.character)}
							class="flex items-center gap-3 rounded-2xl bg-night-950/35 px-3 py-2 transition hover:bg-white/[0.08]"
						>
							<span
								class="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-gold-400/15 font-display text-xs font-semibold text-gold-300"
								>{i + 1}</span
							>
							{#if ch}<ItemIcon
									name={ch.name}
									icon={ch.icon}
									rarity={ch.rarity}
									size={34}
									round
								/>{/if}
							<span class="text-sm text-ink">{step.message}</span>
						</a>
					</li>
				{/each}
			</ol>
		</section>
	{/if}

	<div class="mt-6 flex flex-wrap items-center gap-2">
		<div class="segmented no-scrollbar max-w-full overflow-x-auto">
			<button aria-pressed={role === ''} onclick={() => (role = '')}>All</button>
			{#each ROLE_GROUPS as g (g.key)}
				<button
					class="whitespace-nowrap"
					aria-pressed={role === g.key}
					onclick={() => (role = role === g.key ? '' : g.key)}>{g.name}</button
				>
			{/each}
		</div>
		<div class="segmented no-scrollbar max-w-full overflow-x-auto">
			<button aria-pressed={element === ''} onclick={() => (element = '')}>Any</button>
			{#each elements as el (el)}
				<button
					class="inline-flex items-center gap-1.5"
					aria-pressed={element === el}
					aria-label={el}
					title={el}
					onclick={() => (element = element === el ? '' : el)}
				>
					<span
						class="h-2.5 w-2.5 rotate-45"
						style="background:{elementColor[el]};box-shadow:0 0 6px {elementColor[el]}"
					></span>
					<span class="hidden sm:inline">{el}</span>
				</button>
			{/each}
		</div>
		<label class="relative min-w-40 flex-1 sm:max-w-56">
			<Icon
				name="search"
				size={16}
				class="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-night-400"
			/>
			<input
				class="input py-2 pl-10 text-sm"
				placeholder="Search"
				aria-label="Search"
				bind:value={q}
			/>
		</label>
		<select class="input w-auto py-2 text-sm" bind:value={sort} aria-label="Sort">
			<option value="level">Rarity & level</option>
			<option value="needs">Needs work first</option>
			<option value="crit">Artifact crit value</option>
			<option value="cons">Constellations</option>
		</select>
	</div>

	{#each groups as g (g.key)}
		<section class="mt-6">
			{#if g.name}
				<div class="flex items-baseline gap-2">
					<h2 class="text-lg">{g.name}</h2>
					<span class="text-sm text-night-400 tabular-nums">{g.list.length}</span>
					<span class="hidden text-xs text-night-400 sm:inline">· {g.hint}</span>
				</div>
			{/if}
			<ul class="mt-3 grid grid-cols-4 gap-x-3 gap-y-4 sm:grid-cols-6 lg:grid-cols-8">
				{#each g.list as c (c.id)}
					<li animate:flip={{ duration: 280 }}>
						<a
							href={href(c.name)}
							class="group flex flex-col items-center gap-1.5 text-center"
							onclick={() => (morph.name = c.name)}
						>
							<span
								class="block w-full transition group-hover:-translate-y-0.5"
								style:view-transition-name={morph.name === c.name ? 'portrait' : undefined}
							>
								<Portrait
									name={c.name}
									icon={c.icon}
									rarity={c.rarity}
									element={c.element}
									strip="Lv. {c.level}"
								>
									{#snippet badge()}
										{#if c.build.grade !== '-'}
											<span
												class="grid h-5 w-5 place-items-center rounded-full bg-paper font-display text-[11px] font-bold text-paper-ink"
												style="box-shadow:0 0 0 1.5px {gradeRing[c.build.grade] ?? '#1d2340'}"
												title="Build grade">{c.build.grade}</span
											>
										{/if}
									{/snippet}
								</Portrait>
							</span>
							<span class="w-full truncate text-xs font-bold text-night-100">{shownName(c)}</span>
							<span class="-mt-1 text-[10px] text-night-400 tabular-nums">C{c.constellation}</span>
						</a>
					</li>
				{/each}
			</ul>
		</section>
	{:else}
		<p class="mt-6 text-sm text-night-300">Nobody matches those filters.</p>
	{/each}

	<p class="mt-8 text-center text-xs text-night-400">
		Grades come from our own checks: level, weapon, talents, artifact main stats, set bonus, Energy
		Recharge and crit balance. Tap a character for the details.
	</p>
{/if}
