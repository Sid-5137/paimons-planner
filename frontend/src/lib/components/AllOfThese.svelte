<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { pct, shortDate } from '$lib/format';
	import ItemIcon from './ItemIcon.svelte';
	import type { GoalsResult, PullComing, PullPlan } from '$lib/types';

	interface Props {
		uid: string;
		plan: PullPlan;
		budget: { primogems: number; fates: number; starglitter: number; daily: number };
		characterStart: { pity: number; guaranteed: boolean; radiance: number };
		weaponStart: { pity: number; guaranteed: boolean };
	}

	let { uid, plan, budget, characterStart, weaponStart }: Props = $props();

	interface Candidate {
		name: string;
		icon: string | null;
		rarity: number;
		when: string;
		deadline: string;
		phases: PullComing['phases'];
		now: boolean;
	}
	type Pick = { character: boolean; weapon: boolean; phase: number };

	// The 5★s on the banners now, then everyone coming.
	const candidates = $derived<Candidate[]>([
		...plan.now
			.filter((r) => r.rarity === 5)
			.map((r) => ({
				name: r.name,
				icon: r.icon,
				rarity: 5,
				when: `On the banner now · ends ${shortDate(r.ends)}`,
				deadline: r.ends,
				phases: [],
				now: true
			})),
		...plan.coming.map((c) => ({
			name: c.name,
			icon: c.icon,
			rarity: c.rarity ?? 5,
			when: c.when,
			deadline: c.deadline,
			phases: c.phases,
			now: false
		}))
	]);

	// Start with the 5★ the verdict is about and everyone coming (characters only).
	let picks = $state<Record<string, Pick>>({});
	$effect(() => {
		for (const c of candidates) {
			if (!(c.name in picks))
				picks[c.name] = {
					character: c.now ? c.name === plan.verdict.about : true,
					weapon: false,
					phase: 0
				};
		}
	});

	const deadlineOf = (c: Candidate, p: Pick) =>
		c.phases.length ? c.phases[Math.min(p.phase, c.phases.length - 1)].end : c.deadline;

	const goals = $derived(
		candidates.flatMap((c) => {
			const p = picks[c.name];
			if (!p) return [];
			const deadline = deadlineOf(c, p);
			return [
				...(p.character ? [{ name: c.name, kind: 'character' as const, deadline }] : []),
				...(p.weapon ? [{ name: c.name, kind: 'weapon' as const, deadline }] : [])
			];
		})
	);

	let result = $state<GoalsResult | null>(null);
	let error = $state<string | null>(null);
	let debounce: ReturnType<typeof setTimeout>;
	let latest = 0; // only the newest question's answer counts
	$effect(() => {
		const body = {
			character_start: { ...characterStart },
			weapon_start: { ...weaponStart },
			budget: {
				primogems: budget.primogems,
				fates: budget.fates,
				starglitter: budget.starglitter,
				daily_primogems: budget.daily
			},
			goals: goals.slice(0, 10)
		};
		const current = uid;
		clearTimeout(debounce);
		if (!body.goals.length) {
			latest++;
			result = null;
			return;
		}
		debounce = setTimeout(async () => {
			const mine = ++latest;
			try {
				const answer = await api.pullGoals(current, body);
				if (mine !== latest) return;
				result = answer;
				error = null;
			} catch (e) {
				if (mine === latest) error = e instanceof ApiError ? e.message : 'Could not work it out.';
			}
		}, 300);
		return () => clearTimeout(debounce);
	});

	const label = (g: { name: string; kind: string }) =>
		g.kind === 'weapon' ? `${g.name}'s weapon` : g.name;
	const tone = (p: number) =>
		p >= 0.75 ? 'text-guaranteed' : p >= 0.4 ? 'text-gold-200' : 'text-lost';
	// What skipping one goal does for the rest, biggest help first (only if it helps).
	const skips = $derived(
		result
			? result.skip
					.filter((s) => s.rest - result!.all >= 0.02)
					.sort((a, b) => b.rest - a.rest)
					.slice(0, 3)
			: []
	);
</script>

<div class="panel p-5">
	<h3 class="text-lg">Can I get all of these?</h3>
	<p class="text-xs text-night-400">
		Tick what you want. They're pulled for in date order from one budget: characters share pity,
		guarantee and Capturing Radiance; weapons share the weapon banner's pity (fate points start over
		on each banner). Income: {budget.daily} primogems a day{budget.daily === 90
			? ' (free-to-play)'
			: ''}.
	</p>

	<ul class="mt-3 flex flex-col divide-y divide-white/5">
		{#each candidates as c (c.name)}
			{@const p = picks[c.name]}
			{#if p}
				<li class="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5">
					<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity} size={40} />
					<div class="min-w-0 flex-1">
						<p class="truncate text-sm font-semibold text-night-100">{c.name}</p>
						<p class="truncate text-[11px] text-night-400">{c.when}</p>
					</div>
					<div class="flex flex-wrap items-center gap-2">
						{#if c.phases.length}
							<select
								class="input w-auto py-1 text-xs"
								aria-label="{c.name}'s banner"
								bind:value={picks[c.name].phase}
							>
								{#each c.phases as ph, i (ph.label)}<option value={i}>{ph.label}</option>{/each}
							</select>
						{/if}
						{#each [['character', 'Character'], ['weapon', 'Weapon']] as const as [key, text] (key)}
							<button
								type="button"
								class="rounded-full px-3 py-1.5 text-xs ring-1 transition {p[key]
									? 'bg-gold-400/20 text-gold-200 ring-gold-400/50'
									: 'text-night-300 ring-night-600 hover:text-night-100'}"
								aria-pressed={p[key]}
								onclick={() => (picks[c.name][key] = !p[key])}>{text}</button
							>
						{/each}
					</div>
				</li>
			{/if}
		{/each}
	</ul>

	{#if error}
		<p class="mt-3 text-sm text-lost">{error}</p>
	{:else if !goals.length}
		<p class="mt-3 text-sm text-night-400">Pick at least one character or weapon.</p>
	{:else if result}
		<ol class="mt-4 flex flex-col gap-2">
			{#each result.goals as g, i (`${g.kind}:${g.name}`)}
				<li class="flex items-baseline gap-3 text-sm">
					<span class="text-night-500 w-5 text-right text-xs tabular-nums">{i + 1}</span>
					<span class="min-w-0 flex-1 truncate text-night-200">
						{i ? '+ ' : ''}{label(g)}
						<span class="text-xs text-night-400"
							>by {shortDate(g.deadline)} · {g.pulls_by_then} pulls by then</span
						>
					</span>
					<b class="font-display tabular-nums {tone(g.all_so_far)}">{pct(g.all_so_far)}</b>
				</li>
			{/each}
		</ol>
		<div class="parchment mt-4 flex flex-wrap items-center gap-3 p-4">
			<p class="flex-1 text-sm text-night-200">
				{result.goals.length > 1 ? 'All of them' : 'Your chance'}
				<span class="block text-xs text-night-400"
					>About {result.expected_pulls} pulls on average; you'll have {result.pulls_available}.</span
				>
			</p>
			<span class="font-display text-3xl tabular-nums {tone(result.all)}">{pct(result.all)}</span>
		</div>
		{#if skips.length}
			<ul class="mt-3 space-y-1 text-xs text-night-300">
				{#each skips as s (`${s.kind}:${s.name}`)}
					<li>
						Skip {label(s)}: the rest
						<b class="tabular-nums {tone(s.rest)}">{pct(s.rest)}</b>
					</li>
				{/each}
			</ul>
		{/if}
	{:else}
		<div class="skeleton mt-4 h-24 rounded-2xl"></div>
	{/if}
</div>
