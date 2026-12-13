<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { pct, shortDate } from '$lib/format';
	import AllOfThese from './AllOfThese.svelte';
	import ItemIcon from './ItemIcon.svelte';
	import type { PullPlan } from '$lib/types';

	interface Props {
		uid: string;
		budget: { primogems: number; fates: number; starglitter: number; daily: number };
		characterStart: { pity: number; guaranteed: boolean; radiance: number };
		weaponStart: { pity: number; guaranteed: boolean };
	}

	let { uid, budget, characterStart, weaponStart }: Props = $props();

	let plan = $state<PullPlan | null>(null);
	let error = $state<string | null>(null);

	// Recomputed when the budget or starting state changes (debounced, like the planner).
	let debounce: ReturnType<typeof setTimeout>;
	let latest = 0; // only the newest question's answer counts
	$effect(() => {
		const body = {
			character_start: { ...characterStart },
			budget: {
				primogems: budget.primogems,
				fates: budget.fates,
				starglitter: budget.starglitter,
				daily_primogems: budget.daily
			}
		};
		const current = uid;
		clearTimeout(debounce);
		debounce = setTimeout(async () => {
			const mine = ++latest;
			try {
				const answer = await api.pullPlan(current, body);
				if (mine !== latest) return;
				plan = answer;
				error = null;
			} catch (e) {
				if (mine === latest)
					error = e instanceof ApiError ? e.message : 'Could not work out a pull plan.';
			}
		}, 300);
		return () => clearTimeout(debounce);
	});

	const KIND: Record<PullPlan['verdict']['kind'], { tag: string; tone: string }> = {
		pull: { tag: 'Pull', tone: 'text-guaranteed' },
		maybe: { tag: 'Your call', tone: 'text-gold-300' },
		choose: { tag: 'Choose', tone: 'text-gold-300' },
		save: { tag: 'Save', tone: 'text-night-200' },
		unknown: { tag: 'Odds only', tone: 'text-night-300' }
	};

	const fives = $derived(plan?.now.filter((r) => r.rarity === 5) ?? []);
	const elementColor = (e: string | null) => (e ? `var(--color-${e.toLowerCase()})` : undefined);

	function deltaText(d: number | null): string {
		if (d === null) return '–';
		return d > 0 ? `+${d}` : `${d}`;
	}
</script>

<section class="flex flex-col gap-4" aria-labelledby="pull-plan-title">
	{#if error}
		<p class="panel p-4 text-sm text-lost">{error}</p>
	{:else if !plan}
		<div class="skeleton h-40 rounded-3xl"></div>
	{:else}
		{@const v = plan.verdict}
		<div class="parchment p-5">
			<p class="eyebrow">
				What to pull · <span class={KIND[v.kind].tone}>{KIND[v.kind].tag}</span>
			</p>
			<h2 id="pull-plan-title" class="mt-1 text-2xl text-gold-200">{v.title}</h2>
			<ul class="mt-3 space-y-1.5 text-sm text-night-200">
				{#each v.lines as line (line)}<li>{line}</li>{/each}
			</ul>
			<p class="mt-3 text-xs text-night-400">
				Assuming {budget.daily} primogems a day{budget.daily === 90 ? ' (free-to-play)' : ''} on top of
				what you have now. Change it under "What you have".
			</p>
			{#if !plan.rated}
				<p class="mt-3 text-xs text-night-400">
					Link your HoYoverse account or look up your UID to see how each character fits your teams.
				</p>
			{/if}
		</div>

		<div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
			<div class="panel p-5">
				<h3 class="text-lg">On the banners now</h3>
				{#if plan.now.length}
					<ul class="mt-3 flex flex-col gap-3">
						{#each plan.now as r (r.name)}
							<li class="flex items-center gap-3">
								<ItemIcon name={r.name} icon={r.icon} rarity={r.rarity} size={44} />
								<div class="min-w-0 flex-1">
									<p class="truncate text-sm font-semibold text-night-100">
										{r.name}
										<span
											class="text-[11px] {r.rarity === 5 ? 'text-star5' : 'text-star4'}"
											aria-label="{r.rarity} stars">{'★'.repeat(r.rarity)}</span
										>
									</p>
									<p class="truncate text-xs text-night-400">
										{#if r.owned}You have them: another copy is a constellation
										{:else if r.delta !== null && r.after}
											{r.delta > 0
												? `Best team → ${r.after.score} (${r.after.label})`
												: 'No change to your best team'}
										{:else}{r.banner ?? 'Event wish'}{/if}
										{#if r.rarity === 5}
											· ends {shortDate(r.ends)}{/if}
									</p>
								</div>
								<div class="text-right">
									<p
										class="font-display text-xl tabular-nums {r.delta && r.delta > 0
											? 'text-gold-400'
											: 'text-night-300'}"
									>
										{deltaText(r.owned ? null : r.delta)}
									</p>
									{#if r.chance !== undefined}
										<p class="text-[10px] text-night-400">{pct(r.chance)} by the end</p>
									{/if}
								</div>
							</li>
						{/each}
					</ul>
					{#if plan.everyone && plan.everyone.delta > 0}
						<p class="mt-4 text-xs text-night-400">
							Getting everyone new here: best team +{plan.everyone.delta}{plan.everyone.used.length
								? `, using ${plan.everyone.used.join(' and ')}`
								: ''}.
						</p>
					{/if}
				{:else}
					<p class="mt-2 text-sm text-night-400">No character banner is open right now.</p>
				{/if}
			</div>

			<div class="panel p-5">
				<h3 class="text-lg">Coming</h3>
				<p class="text-xs text-night-400">
					Only from HoYoverse: announced banners, characters revealed on its HoYoLAB, and names you
					added to "Saving for".
				</p>
				{#if plan.coming.length}
					<ul class="mt-3 flex flex-col gap-4">
						{#each plan.coming as c (c.name)}
							<li class="flex items-start gap-3">
								<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity ?? 5} size={44} />
								<div class="min-w-0 flex-1">
									<p class="text-sm font-semibold text-night-100">
										{c.name}
										{#if c.element}<span class="text-xs" style:color={elementColor(c.element)}
												>{c.element}</span
											>{/if}
									</p>
									{#if c.title}<p class="truncate text-xs text-night-300">{c.title}</p>{/if}
									<p class="text-xs text-night-400">
										{c.when}{#if c.opens}
											· opens {shortDate(c.opens)}{/if}{#if c.source === 'revealed'}
											· pulls until {c.expected ? '~' : ''}{shortDate(c.deadline)}{/if}{#if c.url}
											· <a
												class="text-gold-300 hover:text-gold-200"
												href={c.url}
												target="_blank"
												rel="noopener noreferrer">official reveal ↗</a
											>{/if}
									</p>
									<div class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
										<span class="text-night-300"
											>If you save: <b class="text-guaranteed tabular-nums">{pct(c.if_you_save)}</b
											></span
										>
										{#each c.if_you_pull as p (p.name)}
											{#if fives.length}
												<span class="text-night-300"
													>After pulling {p.name}:
													<b
														class="tabular-nums {c.if_you_save - p.later >= 0.3
															? 'text-lost'
															: 'text-gold-200'}">{pct(p.later)}</b
													></span
												>
											{/if}
										{/each}
									</div>
								</div>
							</li>
						{/each}
					</ul>
				{:else}
					<p class="mt-3 text-sm text-night-400">
						Nothing announced or revealed yet. Add a name under "Saving for" to plan for it.
					</p>
				{/if}
			</div>
		</div>

		<AllOfThese {uid} {plan} {budget} {characterStart} {weaponStart} />

		{#if plan.best_for_teams.length}
			<div class="panel p-5">
				<h3 class="text-lg">Would lift your teams most</h3>
				<p class="text-xs text-night-400">
					5★ characters, built to about level 80, and when you can get them.
				</p>
				<ul class="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
					{#each plan.best_for_teams as b (b.name)}
						<li class="flex items-center gap-3">
							<ItemIcon name={b.name} icon={b.icon} rarity={b.rarity} size={40} />
							<div class="min-w-0 flex-1">
								<p class="truncate text-sm font-semibold text-night-100">{b.name}</p>
								<p class="truncate text-[11px] text-night-400">{b.when}</p>
							</div>
							<span class="font-display text-lg text-gold-400 tabular-nums">+{b.delta}</span>
						</li>
					{/each}
				</ul>
			</div>
		{/if}

		<ul class="space-y-1 text-[11px] text-night-500">
			{#each plan.notes as n (n)}<li>{n}</li>{/each}
		</ul>
	{/if}
</section>
