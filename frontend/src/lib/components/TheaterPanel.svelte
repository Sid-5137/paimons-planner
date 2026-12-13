<script lang="ts">
	import { elementColor, shortDate, timeLeft } from '$lib/format';
	import ItemIcon from './ItemIcon.svelte';
	import TeamCard from './TeamCard.svelte';
	import type { TheaterDifficulty, TheaterPerson, TheaterSeason } from '$lib/types';

	interface Props {
		current: TheaterSeason | null;
		next: TheaterSeason | null;
		openingBonus: string | null;
	}

	let { current, next, openingBonus }: Props = $props();
	let showNext = $state(false);
	const season = $derived(showNext && next ? next : (current ?? next));
	// The hardest difficulty you can enter now, and the first one you can't.
	const reached = $derived(season?.difficulties.filter((d) => d.ok).at(-1) ?? null);
	const goal = $derived(season?.difficulties.find((d) => !d.ok) ?? null);

	function short(d: TheaterDifficulty): number {
		return Math.max(0, d.needed - d.have);
	}

	function tag(p: TheaterPerson, guest: boolean): string {
		if (p.trial) return 'trial';
		if (p.owned) return p.level ? `yours · Lv ${p.level}` : 'yours';
		return guest ? 'borrow from a friend' : 'trial';
	}
</script>

{#if !season}
	<div class="panel p-6 text-night-300">
		No Imaginarium Theater season in the game data yet. It appears after the next data update.
	</div>
{:else}
	<div class="flex flex-wrap items-center gap-2">
		{#if current}
			<button
				class="rounded-full px-3 py-1 text-xs ring-1 {!showNext
					? 'bg-paper font-bold text-paper-ink ring-paper'
					: 'text-night-300 ring-trim/30'}"
				onclick={() => (showNext = false)}
			>
				This season · {timeLeft(current.days_left)}
			</button>
		{/if}
		{#if next}
			<button
				class="rounded-full px-3 py-1 text-xs ring-1 {showNext || !current
					? 'bg-paper font-bold text-paper-ink ring-paper'
					: 'text-night-300 ring-trim/30'}"
				onclick={() => (showNext = true)}
			>
				Next · from {shortDate(next.start)}
			</button>
		{/if}
	</div>

	<div class="panel mt-4 p-5">
		<div class="flex flex-wrap items-center gap-2">
			<span class="text-sm text-night-300">Elements this season:</span>
			{#each season.elements as e (e)}
				<span class="chip bg-night-700/80 text-night-100">
					<span
						class="h-2 w-2 rotate-45"
						style="background:{elementColor[e]};box-shadow:0 0 6px {elementColor[e]}"
					></span>{e}
				</span>
			{/each}
		</div>
		<p class="mt-3 text-sm text-night-200">
			{#if reached}
				You can enter <b class="text-gold-200">{reached.name}</b> with
				{season.difficulties.find((d) => d.name === reached.name)?.have} characters.
			{:else}
				You can't enter any difficulty yet.
			{/if}
			{#if goal}
				For <b class="text-gold-200">{goal.name}</b> you need {goal.needed} at Lv {goal.min_level}+
				({short(goal)} short).
			{/if}
		</p>

		<ol class="mt-4 space-y-3">
			{#each season.difficulties as d (d.name)}
				<li class="rounded-xl bg-night-950/30 px-4 py-3">
					<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
						<span class="w-20 font-display text-lg {d.ok ? 'text-guaranteed' : 'text-night-200'}"
							>{d.name}</span
						>
						<span class="text-xs text-night-400"
							>{d.acts} acts · {d.needed} characters at Lv {d.min_level}+</span
						>
						<span
							class="ml-auto text-sm tabular-nums {d.ok ? 'text-guaranteed' : 'text-night-300'}"
						>
							{d.ok ? '✓ ready' : `${d.have} / ${d.needed}`}
						</span>
					</div>
					<div class="mt-2 h-1.5 overflow-hidden rounded-full bg-night-700">
						<div
							class="h-full rounded-full {d.ok ? 'bg-guaranteed' : 'bg-gold-400'}"
							style="width:{Math.min(100, (d.have / d.needed) * 100)}%"
						></div>
					</div>
					{#if !d.ok}
						<p class="mt-2 text-xs text-night-300">
							{#if d.level_up.length}
								Level to {d.min_level}:
								{d.level_up
									.map((x) => `${x.name} (${x.level})`)
									.join(', ')}{#if d.level_up.length < short(d)}, and {short(d) - d.level_up.length} more
									{season.elements.join('/')} characters you don't have yet (or borrow from friends){/if}.
							{:else}
								You need {short(d)} more {season.elements.join('/')} characters (or borrow from friends).
							{/if}
						</p>
					{/if}
				</li>
			{/each}
		</ol>
		<p class="mt-3 text-xs text-night-400">
			Counts include the six Opening Characters (the game lends a trial if you don't own one) and
			Special Guest Stars you own. Friends' Supporting Cast can fill gaps too.
		</p>
	</div>

	<div class="mt-4 grid gap-4 lg:grid-cols-2">
		{#each [{ title: 'Opening Characters', people: season.opening, guest: false }, { title: 'Special Guest Stars', people: season.special_guests, guest: true }] as group (group.title)}
			<section class="panel p-4">
				<h3 class="text-base">{group.title}</h3>
				<p class="text-xs text-night-400">
					{group.guest
						? 'Allowed whatever their element, with double the stat bonus.'
						: `Always available.${openingBonus ? ` Owning one gives ${openingBonus}.` : ''}`}
				</p>
				<div class="mt-3 grid grid-cols-3 gap-2 sm:grid-cols-6 lg:grid-cols-3 xl:grid-cols-6">
					{#each group.people as p (p.name)}
						<div class="flex flex-col items-center gap-1 text-center">
							<ItemIcon name={p.name} icon={p.icon} rarity={p.rarity} size={44} />
							<span class="line-clamp-1 w-full text-[11px] text-night-100">{p.name}</span>
							<span
								class="text-[10px] leading-tight {p.owned && !p.trial
									? 'text-guaranteed'
									: p.trial
										? 'text-hydro'
										: 'text-gold-400'}">{tag(p, group.guest)}</span
							>
						</div>
					{/each}
				</div>
			</section>
		{/each}
	</div>

	<h3 class="mt-6 text-lg">Teams for this season</h3>
	<p class="text-sm text-night-400">
		Characters tire after each act, so these teams share no one. Built from the {season.cast_count}
		characters you can bring.
	</p>
	{#if season.teams.length}
		<div class="mt-3 grid gap-4 lg:grid-cols-3">
			{#each season.teams as t, i (t.members.map((m) => m.name).join())}
				<TeamCard team={t} title="Team {i + 1}" />
			{/each}
		</div>
	{:else}
		<p class="mt-2 text-sm text-night-300">Not enough characters for a full team yet.</p>
	{/if}
{/if}
