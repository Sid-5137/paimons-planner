<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import { shortDate, timeLeft } from '$lib/format';
	import AbyssPanel from '$lib/components/AbyssPanel.svelte';
	import TeamCard from '$lib/components/TeamCard.svelte';
	import TheaterPanel from '$lib/components/TheaterPanel.svelte';
	import type { Endgame } from '$lib/types';

	type Mode = 'abyss' | 'theater' | 'onslaught';
	const MODE_KEY = 'pp.endgameMode';

	const uid = $derived(page.params.uid ?? '');
	let data = $state<Endgame | null>(null);
	let missing = $state(false);
	let error = $state<string | null>(null);
	let mode = $state<Mode>(readMode());

	function readMode(): Mode {
		try {
			const saved = localStorage.getItem(MODE_KEY);
			if (saved === 'abyss' || saved === 'theater' || saved === 'onslaught') return saved;
		} catch {
			/* storage blocked: start on the Abyss */
		}
		return 'abyss';
	}

	function choose(m: Mode) {
		mode = m;
		try {
			localStorage.setItem(MODE_KEY, m);
		} catch {
			/* not remembered, that's fine */
		}
	}

	$effect(() => {
		const current = uid;
		data = null;
		missing = false;
		error = null;
		api
			.endgame(current)
			.then((r) => {
				if (current === uid) data = r;
			})
			.catch((e) => {
				if (current !== uid) return;
				if (e instanceof ApiError && e.status === 404) missing = true;
				else error = e instanceof ApiError ? e.message : 'Could not load endgame plans.';
			});
	});

	const modes = $derived([
		{
			key: 'abyss' as const,
			label: 'Spiral Abyss',
			hint: data?.abyss.current ? timeLeft(data.abyss.current.days_left) : ''
		},
		{
			key: 'theater' as const,
			label: 'Imaginarium Theater',
			hint: data?.theater.current ? timeLeft(data.theater.current.days_left) : ''
		},
		{
			key: 'onslaught' as const,
			label: 'Stygian Onslaught',
			hint: data?.onslaught ? timeLeft(data.onslaught.days_left) : ''
		}
	]);
</script>

<svelte:head><title>Endgame · Paimon's Planner</title></svelte:head>

<h1 class="page-title">Endgame</h1>
<p class="mt-1 text-sm text-night-400">
	Plans for this period's Spiral Abyss, Imaginarium Theater and Stygian Onslaught, built from your
	characters. Schedules and disorders come from the game data.
</p>

{#if error}
	<div class="panel mt-6 p-5 text-lost">{error}</div>
{:else if missing}
	<div class="panel mt-6 p-8 text-center">
		<p class="font-display text-2xl text-gold-200">Link your account first</p>
		<p class="mt-2 text-night-300">Endgame plans are built from your synced characters.</p>
		<a href="/link" class="btn btn-gold mt-5">Link my account</a>
	</div>
{:else if !data}
	<div class="mt-6 space-y-4">
		<div class="panel h-12 animate-pulse"></div>
		<div class="grid gap-4 lg:grid-cols-2">
			<div class="panel h-72 animate-pulse"></div>
			<div class="panel h-72 animate-pulse"></div>
		</div>
	</div>
{:else}
	<div
		class="mt-6 grid grid-cols-3 gap-1 rounded-2xl border border-trim/40 bg-night-950/60 p-1"
		role="tablist"
		aria-label="Endgame mode"
	>
		{#each modes as m (m.key)}
			<button
				role="tab"
				aria-selected={mode === m.key}
				class="rounded-xl px-2 py-2 text-center transition {mode === m.key
					? 'bg-paper text-paper-ink shadow'
					: 'text-night-300 hover:text-night-100'}"
				onclick={() => choose(m.key)}
			>
				<span class="block text-sm leading-tight font-bold">{m.label}</span>
				{#if m.hint}<span
						class="block text-[10px] {mode === m.key ? 'text-paper-ink/70' : 'text-night-400'}"
						>{m.hint}</span
					>{/if}
			</button>
		{/each}
	</div>

	<div class="mt-5" role="tabpanel">
		{#if mode === 'abyss'}
			<AbyssPanel current={data.abyss.current} next={data.abyss.next} />
		{:else if mode === 'theater'}
			<TheaterPanel
				current={data.theater.current}
				next={data.theater.next}
				openingBonus={data.theater.opening_bonus}
			/>
		{:else if data.onslaught}
			<div class="panel p-5">
				<p class="text-xs tracking-wider text-night-400 uppercase">Stygian Onslaught</p>
				<p class="font-display text-2xl text-gold-200">{data.onslaught.name}</p>
				<p class="text-sm text-night-300">
					{shortDate(data.onslaught.start)} – {shortDate(data.onslaught.end)} · {timeLeft(
						data.onslaught.days_left
					)}
				</p>
				<p class="mt-3 text-sm text-night-400">
					A boss challenge with one team, so bring your strongest. Boss-by-boss advice needs data
					the game files don't include yet.
				</p>
			</div>
			{#if data.onslaught.team}
				<div class="mt-4 max-w-xl">
					<TeamCard team={data.onslaught.team} title="Your strongest team" />
				</div>
			{/if}
		{:else}
			<div class="panel p-6 text-night-300">No Stygian Onslaught running right now.</div>
		{/if}
	</div>
{/if}
