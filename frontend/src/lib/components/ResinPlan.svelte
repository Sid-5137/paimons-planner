<script lang="ts">
	import ItemIcon from './ItemIcon.svelte';
	import type { FarmKind, FarmTask, FarmingPlan } from '$lib/types';

	interface Props {
		plan: FarmingPlan;
	}

	let { plan }: Props = $props();

	const KIND: Record<FarmKind, { label: string; tone: string }> = {
		boss: { label: 'Boss', tone: 'bg-lost/15 text-lost' },
		weekly: { label: 'Weekly boss', tone: 'bg-r4/15 text-r4' },
		talent: { label: 'Talents', tone: 'bg-gold-400/15 text-gold-200' },
		weapon: { label: 'Weapon', tone: 'bg-hydro/15 text-hydro' },
		artifacts: { label: 'Artifacts', tone: 'bg-r5/15 text-r5' },
		exp: { label: 'Character EXP', tone: 'bg-guaranteed/15 text-guaranteed' }
	};

	const doNow = $derived(plan.tasks.filter((t) => t.runs > 0));
	const alsoToday = $derived(plan.tasks.filter((t) => t.runs === 0).slice(0, 3));
	const spent = $derived(plan.budget - plan.left_over);

	function who(t: FarmTask): string {
		const first = t.characters[0];
		const more = t.characters.length - 1;
		return `${first.name}: ${first.why}${more > 0 ? ` (+${more} more)` : ''}`;
	}
</script>

<section class="panel mb-6 p-5">
	<div class="flex flex-wrap items-baseline justify-between gap-2">
		<div>
			<h2 class="text-lg">Spend your resin</h2>
			<p class="text-xs text-night-400">
				{plan.today} · {plan.resin !== null
					? `${plan.resin}/${plan.max_resin} resin now`
					: "planning for a day's 180 resin (turn on Real-Time Notes to use yours)"}
			</p>
		</div>
		{#if doNow.length}
			<p class="text-xs text-night-300 tabular-nums">
				Plan uses {spent} of {plan.budget}{plan.left_over ? ` · ${plan.left_over} left` : ''}
			</p>
		{/if}
	</div>

	{#if doNow.length}
		<ol class="mt-4 space-y-2">
			{#each doNow as t, i (t.key)}
				<li class="flex items-center gap-3 rounded-xl bg-white/[0.03] px-3 py-2.5">
					<span
						class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gold-400/20 font-display text-gold-200"
						>{i + 1}</span
					>
					<div class="min-w-0 flex-1">
						<p class="text-sm text-night-100">
							<span class="chip mr-1 {KIND[t.kind].tone}">{KIND[t.kind].label}</span>
							<b class="font-semibold">{t.title}</b>
							<span class="text-night-400">· {t.where}</span>
						</p>
						<p class="mt-0.5 truncate text-xs text-night-300">{who(t)}</p>
					</div>
					<div class="hidden shrink-0 -space-x-2 sm:flex">
						{#each t.characters.slice(0, 3) as c (c.name)}
							<div class="rounded-full ring-2 ring-night-800">
								<ItemIcon name={c.name} icon={c.icon} rarity={5} size={28} />
							</div>
						{/each}
					</div>
					<span class="shrink-0 text-right text-xs text-night-300 tabular-nums">
						<b class="text-sm text-gold-200">×{t.runs}</b><br />{t.runs * t.resin} resin
					</span>
				</li>
			{/each}
		</ol>
	{:else if plan.resin !== null && plan.resin < 20}
		<p class="mt-3 text-sm text-night-300">Not enough resin for a run yet. Check back later.</p>
	{:else}
		<p class="mt-3 text-sm text-night-300">
			Nothing urgent to farm today for the characters you use.
		</p>
	{/if}

	{#if alsoToday.length}
		<details class="mt-3 text-sm">
			<summary class="cursor-pointer text-night-300">Also open today</summary>
			<ul class="mt-2 space-y-1">
				{#each alsoToday as t (t.key)}
					<li class="text-night-300">
						<span class="chip mr-1 {KIND[t.kind].tone}">{KIND[t.kind].label}</span>
						{t.title} · <span class="text-night-400">{who(t)}</span>
					</li>
				{/each}
			</ul>
		</details>
	{/if}

	{#if plan.later.length}
		<div class="mt-4 border-t border-white/[0.06] pt-3">
			<p class="text-xs tracking-wider text-night-400 uppercase">Coming up this week</p>
			<ul class="mt-2 space-y-1 text-sm">
				{#each plan.later.slice(0, 4) as t (t.key)}
					<li class="text-night-300">
						<b class="text-night-200">{t.next_day ?? 'Later'}:</b>
						{t.title} <span class="text-night-400">· {who(t)}</span>
					</li>
				{/each}
			</ul>
		</div>
	{/if}
</section>
