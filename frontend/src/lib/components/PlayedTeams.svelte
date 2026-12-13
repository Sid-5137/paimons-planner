<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import TeamCard from './TeamCard.svelte';
	import type { PlayedEntry, PlayedTeams } from '$lib/types';

	interface Props {
		uid: string;
	}
	let { uid }: Props = $props();

	type Mode = 'abyss' | 'theater' | 'onslaught';
	let data = $state<PlayedTeams | null>(null);
	let failed = $state<string | null>(null);
	let mode = $state<Mode>('abyss');
	let open = $state<string | null>(null); // the entry whose swap is shown
	let showPair = $state(false);

	$effect(() => {
		const current = uid;
		data = null;
		failed = null;
		api
			.playedTeams(current)
			.then((r) => {
				if (current !== uid) return;
				data = r;
				const first = tabs(r).find((t) => t.entries.length || t.error);
				if (first) mode = first.key;
			})
			.catch((e) => (failed = e instanceof ApiError ? e.message : 'Could not load your teams.'));
	});

	function tabs(d: PlayedTeams) {
		return [
			{
				key: 'abyss' as const,
				label: 'Spiral Abyss',
				hint: d.abyss ? `${d.abyss.max_floor} · ${d.abyss.stars}★` : '',
				entries: d.abyss?.teams ?? [],
				error: d.abyss_error
			},
			{
				key: 'theater' as const,
				label: 'Imaginarium Theater',
				hint: d.theater ? `Act ${d.theater.best_act} · ${d.theater.medals} medals` : '',
				entries: d.theater?.teams ?? [],
				error: d.theater_error
			},
			{
				key: 'onslaught' as const,
				label: 'Stygian Onslaught',
				hint: d.onslaught?.seconds ? `${d.onslaught.seconds}s` : '',
				entries: d.onslaught?.teams ?? [],
				error: d.onslaught_error
			}
		].filter((t) => t.entries.length || t.error);
	}

	const shown = $derived(data ? tabs(data) : []);
	const active = $derived(shown.find((t) => t.key === mode) ?? shown[0]);
	const key = (e: PlayedEntry) => e.team.members.map((m) => m.name).join() + e.where;
	const pair = $derived(mode === 'abyss' ? data?.abyss?.pair : null);
</script>

<section class="mt-6">
	<h2 class="text-xl">Teams from your endgame runs</h2>
	<p class="text-sm text-night-400">
		The teams you took into Spiral Abyss, Imaginarium Theater and Stygian Onslaught, as your Battle
		Chronicle recorded them (not necessarily the party you have on now), rated, with the swap from
		your own characters that helps most.
	</p>

	{#if failed}
		<div class="panel mt-3 p-4 text-sm text-lost">{failed}</div>
	{:else if !data}
		<div class="panel mt-3 h-40 animate-pulse"></div>
	{:else if !data.linked}
		<div class="panel mt-3 p-4 text-sm text-night-300">
			<a href="/link" class="text-gold-300 hover:underline">Link your HoYoverse account</a> to rate the
			teams you used in Spiral Abyss, Imaginarium Theater and Stygian Onslaught.
		</div>
	{:else if !data.available || !shown.length}
		<div class="panel mt-3 p-4 text-sm text-night-300">
			No endgame runs found yet. Your teams appear here after you play Spiral Abyss, Imaginarium
			Theater or Stygian Onslaught and sync.
		</div>
	{:else}
		{#if shown.length > 1}
			<div
				class="mt-3 grid gap-1 rounded-2xl border border-trim/40 bg-night-950/60 p-1"
				style="grid-template-columns: repeat({shown.length}, minmax(0, 1fr))"
				role="tablist"
				aria-label="Endgame mode"
			>
				{#each shown as t (t.key)}
					<button
						role="tab"
						aria-selected={active?.key === t.key}
						class="rounded-xl px-2 py-2 text-center transition {active?.key === t.key
							? 'bg-paper text-paper-ink shadow'
							: 'text-night-300 hover:text-night-100'}"
						onclick={() => (mode = t.key)}
					>
						<span class="block text-sm leading-tight font-bold">{t.label}</span>
						{#if t.hint}<span
								class="block text-[10px] {active?.key === t.key
									? 'text-paper-ink/70'
									: 'text-night-400'}">{t.hint}</span
							>{/if}
					</button>
				{/each}
			</div>
		{/if}

		{#if active?.error}
			<div class="panel mt-3 p-4 text-sm text-night-300">{active.error}</div>
		{/if}

		{#if pair}
			{@const ys = pair.yours.map((t) => t.score)}
			{@const bs = pair.best?.map((t) => t.score)}
			<div class="panel mt-3 flex flex-wrap items-center gap-3 p-4">
				<p class="min-w-0 flex-1 text-sm text-night-200">
					Floor {pair.floor} · Chamber {pair.chamber}: your halves scored
					<b class="text-night-100 tabular-nums">{ys[0]}</b> and
					<b class="text-night-100 tabular-nums">{ys[1]}</b>.
					{#if bs}
						The strongest pair your characters can make:
						<b class="text-gold-200 tabular-nums">{bs[0]}</b> and
						<b class="text-gold-200 tabular-nums">{bs[1]}</b>.
					{/if}
				</p>
				{#if pair.best}
					<button class="btn btn-ghost py-1.5" onclick={() => (showPair = !showPair)}>
						{showPair ? 'Hide' : 'Show'} that pair
					</button>
				{/if}
			</div>
			{#if showPair && pair.best}
				<div class="mt-3 grid gap-4 lg:grid-cols-2">
					<TeamCard team={pair.best[0]} title="Strongest pair · 1st half" compact />
					<TeamCard team={pair.best[1]} title="Strongest pair · 2nd half" compact />
				</div>
			{/if}
		{/if}

		<div class="mt-3 grid gap-4 lg:grid-cols-2">
			{#each active?.entries ?? [] as e (key(e))}
				<div class="flex flex-col gap-2">
					<TeamCard team={e.team} title={e.where} />
					{#if e.swap}
						<button
							class="flex items-center gap-2 rounded-xl border border-trim/15 bg-night-950/30 px-3 py-2 text-left text-sm hover:border-gold-400/30"
							onclick={() => (open = open === key(e) ? null : key(e))}
							aria-expanded={open === key(e)}
						>
							<span class="min-w-0 flex-1 text-night-200">
								Best swap: <b class="text-night-100">{e.swap.out}</b> →
								<b class="text-gold-200">{e.swap.in}</b>
								{#if e.team.grade !== e.swap.after.grade}<span class="text-night-400">
										({e.team.grade} → {e.swap.after.grade})</span
									>{/if}
							</span>
							<span class="font-display text-lg text-guaranteed tabular-nums">+{e.swap.delta}</span>
						</button>
						{#if open === key(e)}
							<TeamCard team={e.swap.after} title="With {e.swap.in}" />
						{/if}
					{:else if e.swap === null}
						<p class="px-1 text-xs text-night-400">
							No single swap from your characters makes this team better.
						</p>
					{/if}
				</div>
			{/each}
		</div>
		{#if active?.key === 'theater'}
			<p class="mt-2 text-xs text-night-400">
				Theater limits which elements and characters can enter, so there are no swap ideas here.
			</p>
		{/if}
	{/if}
</section>
