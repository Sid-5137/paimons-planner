<script lang="ts">
	import { shortDate, timeLeft } from '$lib/format';
	import TeamCard from './TeamCard.svelte';
	import type { AbyssHalf, AbyssPeriod, EnemyCount } from '$lib/types';

	interface Props {
		current: AbyssPeriod | null;
		next: AbyssPeriod | null;
	}

	let { current, next }: Props = $props();
	let showNext = $state(false);
	const period = $derived(showNext && next ? next : (current ?? next));
	const floor12 = $derived(period?.floors.find((f) => f.floor === 12) ?? null);
	const lower = $derived(period?.floors.filter((f) => f.floor < 12) ?? []);

	function enemies(list: EnemyCount[]): string {
		return list.map((e) => (e.count > 1 ? `${e.name} ×${e.count}` : e.name)).join(', ');
	}

	const halves = $derived(
		period && floor12
			? [
					{
						title: 'First half',
						disorder: floor12.first_half,
						plan: period.plan.first,
						waves: floor12.chambers.map((c) => ({ c, list: c.first_half }))
					},
					{
						title: 'Second half',
						disorder: floor12.second_half,
						plan: period.plan.second,
						waves: floor12.chambers.map((c) => ({ c, list: c.second_half }))
					}
				]
			: []
	);

	function fitLine(h: AbyssHalf | null): string {
		if (!h) return '';
		return h.fit.length ? h.fit.join(' ') : 'None of your teams plays what this half boosts.';
	}
</script>

{#if !period}
	<div class="panel p-6 text-night-300">
		No Spiral Abyss schedule in the game data yet. It appears after the next data update.
	</div>
{:else}
	<div class="flex flex-wrap items-center gap-2">
		{#if current}
			<button
				class="rounded-full px-3 py-1 text-xs ring-1 {!showNext
					? 'bg-gold-400/20 text-gold-200 ring-gold-400/50'
					: 'text-night-300 ring-night-600'}"
				onclick={() => (showNext = false)}
			>
				This period · {timeLeft(current.days_left)}
			</button>
		{/if}
		{#if next}
			<button
				class="rounded-full px-3 py-1 text-xs ring-1 {showNext || !current
					? 'bg-gold-400/20 text-gold-200 ring-gold-400/50'
					: 'text-night-300 ring-night-600'}"
				onclick={() => (showNext = true)}
			>
				Next · from {shortDate(next.start)}
			</button>
		{/if}
	</div>

	{#if period.blessing}
		<div class="panel mt-4 p-4">
			<p class="text-xs tracking-wider text-night-400 uppercase">Blessing of the Abyssal Moon</p>
			<p class="font-display text-lg text-gold-200">{period.blessing}</p>
			{#each period.blessing_text as line, i (i)}<p class="mt-1 text-sm text-night-300">
					{line}
				</p>{/each}
		</div>
	{/if}

	{#if floor12}
		<h3 class="mt-6 text-lg">Floor 12: your two teams</h3>
		<p class="text-sm text-night-400">
			No character can be in both halves. We pick the pair where the weaker half is as strong as
			possible, with a bonus for using what each half boosts.
		</p>
		{#if period.plan.note}<p class="mt-2 text-sm text-gold-300">{period.plan.note}</p>{/if}
		<div class="mt-3 grid gap-4 lg:grid-cols-2">
			{#each halves as h (h.title)}
				<div class="flex flex-col gap-3">
					<div class="rounded-xl border border-gold-400/20 bg-white/[0.03] px-4 py-3">
						<p class="text-xs tracking-wider text-gold-300 uppercase">{h.title}</p>
						{#each h.disorder as line, i (i)}<p class="mt-1 text-sm text-night-200">
								{line}
							</p>{:else}<p class="mt-1 text-sm text-night-400">No special disorder.</p>{/each}
					</div>
					{#if h.plan}
						<TeamCard team={h.plan.team} title="Your team" />
						<p class="text-xs {h.plan.fit.length ? 'text-guaranteed' : 'text-night-400'}">
							{h.plan.fit.length ? '✦ ' : ''}{fitLine(h.plan)}
						</p>
					{:else}
						<div class="panel p-4 text-sm text-night-400">Not enough characters for this half.</div>
					{/if}
					<details class="rounded-xl bg-night-800/40 px-4 py-2 text-sm">
						<summary class="cursor-pointer text-night-300">Enemies</summary>
						<ul class="mt-2 space-y-1 pb-1">
							{#each h.waves as w (w.c.chamber)}
								<li class="text-night-300">
									<span class="text-night-400">Chamber {w.c.chamber} · Lv {w.c.enemy_level}:</span>
									{enemies(w.list) || 'not in the data yet'}
								</li>
							{/each}
						</ul>
					</details>
				</div>
			{/each}
		</div>
	{/if}

	{#if lower.length}
		<details class="panel mt-6 p-4">
			<summary class="cursor-pointer text-night-200">Floors 9 to 11: ley line disorders</summary>
			<ul class="mt-3 space-y-2 text-sm">
				{#each lower as f (f.floor)}
					<li>
						<span class="text-gold-300">Floor {f.floor}:</span>
						<span class="text-night-300">{f.disorders.join(' ') || 'none'}</span>
					</li>
				{/each}
			</ul>
		</details>
	{/if}
{/if}
