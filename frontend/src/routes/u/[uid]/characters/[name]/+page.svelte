<script lang="ts">
	import { page } from '$app/state';
	import { ApiError } from '$lib/api';
	import { elementColor } from '$lib/format';
	import Icon from '$lib/components/Icon.svelte';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import TeamsWith from '$lib/components/TeamsWith.svelte';
	import { keptRoster, readRoster } from '$lib/roster';
	import { morph } from '$lib/morph.svelte';
	import type { Character, Roster } from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	const name = $derived(decodeURIComponent(page.params.name ?? ''));
	// Going back to the roster, this portrait morphs into their tile.
	$effect(() => {
		morph.name = name;
	});
	let character = $state<Character | null>(null);
	let missing = $state(false);
	let error = $state<string | null>(null);

	const TABS = [
		{ key: 'build', label: 'Build' },
		{ key: 'teams', label: 'Teams' },
		{ key: 'artifacts', label: 'Artifacts' }
	] as const;
	const tab = $derived(
		TABS.find((t) => t.key === page.url.searchParams.get('tab'))?.key ?? 'build'
	);

	$effect(() => {
		const account = uid;
		const wanted = name;
		const find = (r: Roster | null) => r?.characters.find((c) => c.name === wanted) ?? null;
		character = find(keptRoster(account));
		missing = false;
		error = null;
		readRoster(account)
			.then((r) => {
				if (account !== uid || wanted !== name) return;
				character = find(r);
				missing = !character;
			})
			.catch((e) => {
				if (account !== uid || wanted !== name || character) return;
				if (e instanceof ApiError && e.status === 404) missing = true;
				else error = e instanceof ApiError ? e.message : 'Could not load this character.';
			});
	});

	const KEY_STATS = [
		['Max HP', 'HP'],
		['ATK', 'ATK'],
		['DEF', 'DEF'],
		['Elemental Mastery', 'EM'],
		['CRIT Rate', 'Crit Rate'],
		['CRIT DMG', 'Crit DMG'],
		['Energy Recharge', 'Energy Recharge']
	] as const;

	function dmgBonus(c: Character): [string, string] | null {
		const key = Object.keys(c.stats).find((k) => k.startsWith(c.element) && k.includes('DMG'));
		return key ? [key.replace(' DMG Bonus', ' DMG'), c.stats[key]] : null;
	}
	const severityDot: Record<string, string> = {
		high: 'bg-lost',
		medium: 'bg-gold-400',
		low: 'bg-night-400'
	};
	function cvTone(cv: number): string {
		if (cv >= 180) return 'text-r5';
		if (cv >= 130) return 'text-gold-300';
		if (cv >= 80) return 'text-night-200';
		return 'text-night-400';
	}
	const shownName = (n: string) =>
		n === 'Traveler' && character ? `${character.element} Traveler` : n;
</script>

<svelte:head><title>{name} · Paimon's Planner</title></svelte:head>

<a
	href="/u/{uid}/characters"
	class="btn btn-ghost inline-flex py-1.5 pr-4 pl-3 text-sm"
	data-sveltekit-noscroll
>
	<Icon name="chevronLeft" size={16} /> Characters
</a>

{#if error}
	<div class="panel mt-6 p-5 text-lost">{error}</div>
{:else if missing}
	<div class="panel mt-6 p-6 text-night-300">
		{name} isn't in your synced characters.
	</div>
{:else if !character}
	<div class="skeleton mt-6 h-40"></div>
	<div class="skeleton mt-4 h-64"></div>
{:else}
	{@const c = character}
	{@const bonus = dmgBonus(c)}
	<header class="mt-5 flex flex-wrap items-center gap-5">
		<div class="w-24 shrink-0 sm:w-28" style:view-transition-name="portrait">
			<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity} fluid />
		</div>
		<div class="min-w-0 flex-1">
			<h1 class="page-title">{shownName(c.name)}</h1>
			<p class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-night-300">
				<span class="text-r5" aria-label="{c.rarity} stars">{'★'.repeat(c.rarity)}</span>
				<span class="inline-flex items-center gap-1.5">
					<span class="h-2 w-2 rounded-full" style="background:{elementColor[c.element]}"></span>
					{c.element}
				</span>
				<span>· Lv {c.level} · C{c.constellation}</span>
			</p>
			{#if c.role}
				<p class="mt-2 flex flex-wrap gap-1.5">
					<span class="rounded-full bg-white/90 px-2.5 py-0.5 text-xs font-semibold text-night-950"
						>{c.role.name}</span
					>
					{#each c.role.also as a (a.key)}
						<span class="rounded-full border border-white/25 px-2.5 py-0.5 text-xs text-night-100"
							>also {a.name}</span
						>
					{/each}
					{#each c.role.tags.filter((t) => t.key !== 'off_field') as t (t.key)}
						<span class="rounded-full border border-white/15 px-2.5 py-0.5 text-xs text-night-300"
							>{t.name}</span
						>
					{/each}
				</p>
			{/if}
		</div>
	</header>

	<nav class="segmented mt-5 w-full sm:w-auto" aria-label="{c.name} sections">
		{#each TABS as t (t.key)}
			<a
				href="?tab={t.key}"
				class="flex-1 text-center sm:flex-none"
				data-sveltekit-noscroll
				data-sveltekit-replacestate
				aria-current={tab === t.key ? 'page' : undefined}>{t.label}</a
			>
		{/each}
	</nav>

	{#if tab === 'build'}
		<div class="mt-5 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
			<div class="space-y-4">
				<section class="panel p-5">
					<div class="flex items-center gap-4">
						{#if c.build.grade !== '-'}
							<span
								class="grid h-14 w-14 shrink-0 place-items-center rounded-2xl border border-gold-400/50 bg-gold-400/15 font-display text-3xl font-bold text-gold-400"
								>{c.build.grade}</span
							>
							<div class="flex-1">
								<div class="flex justify-between text-sm">
									<span class="font-semibold text-night-100">Build check</span>
									<span class="text-night-400 tabular-nums">{c.build.score} / 100</span>
								</div>
								<div class="mt-2 h-1.5 rounded-full bg-white/[0.12]">
									<div class="h-1.5 rounded-full bg-night-100" style="width:{c.build.score}%"></div>
								</div>
							</div>
						{:else}
							<p class="text-sm text-night-300">
								{c.build.status === 'early'
									? 'Still early: level them up before a full build check.'
									: 'Not built yet.'}
							</p>
						{/if}
					</div>
					<div class="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
						<div>
							<p class="text-xs text-night-400">Weapon</p>
							<p class="truncate font-semibold text-night-100">
								{c.weapon.name}
								<span class="font-normal text-night-400">R{c.weapon.refinement}</span>
							</p>
							<p class="text-xs text-night-400">Lv {c.weapon.level}</p>
						</div>
						<div>
							<p class="text-xs text-night-400">Talents</p>
							<p class="font-semibold text-night-100 tabular-nums">
								{[c.talent_levels.normal, c.talent_levels.skill, c.talent_levels.burst]
									.map((v) => v ?? '?')
									.join(' / ')}
							</p>
							<p class="text-xs text-night-400">attack / skill / burst</p>
						</div>
						<div>
							<p class="text-xs text-night-400">Sets</p>
							<p class="font-semibold text-night-100">
								{c.active_sets.length
									? c.active_sets.map((s) => `${s.pieces}pc ${s.name}`).join(', ')
									: c.artifacts.length
										? 'Mixed sets'
										: 'No artifacts'}
							</p>
						</div>
					</div>
				</section>

				{#if c.build.findings.length}
					<section class="panel p-5">
						<h2 class="text-base">What to fix</h2>
						<ol class="mt-3 space-y-2.5">
							{#each c.build.findings as f, i (i)}
								<li class="flex items-start gap-3 text-sm text-night-200">
									<span
										class="grid h-6 w-6 shrink-0 place-items-center rounded-full border border-white/20 bg-white/[0.06] text-xs font-semibold"
										>{i + 1}</span
									>
									<span class="pt-0.5">
										<span
											class="mr-1.5 inline-block h-1.5 w-1.5 rounded-full {severityDot[f.severity]}"
										></span>{f.message}
									</span>
								</li>
							{/each}
						</ol>
						{#if c.build.good.length}
							<ul class="mt-4 space-y-1 text-sm text-guaranteed">
								{#each c.build.good as g, i (i)}<li>✓ {g}</li>{/each}
							</ul>
						{/if}
					</section>
				{/if}

				<section class="panel p-5">
					<h2 class="text-base">Stats</h2>
					<div class="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
						{#each KEY_STATS as [key, label] (key)}
							{#if c.stats[key]}
								<div class="well px-3 py-2">
									<p class="text-xs text-night-400">{label}</p>
									<p class="font-semibold text-night-100 tabular-nums">{c.stats[key]}</p>
								</div>
							{/if}
						{/each}
						{#if bonus}
							<div class="well px-3 py-2">
								<p class="text-xs text-night-400">{bonus[0]}</p>
								<p class="font-semibold text-night-100 tabular-nums">{bonus[1]}</p>
							</div>
						{/if}
					</div>
				</section>
			</div>

			<div class="space-y-4">
				{#if c.role?.reasons.length}
					<section class="panel p-5">
						<h2 class="text-base">Why {c.role.name}</h2>
						<ul class="mt-3 space-y-1.5 text-sm text-night-200">
							{#each c.role.reasons as r, i (i)}<li>· {r}</li>{/each}
							{#if c.role.also.length}
								<li class="text-night-100">
									· Can also be played as {c.role.also.map((a) => a.name).join(' or ')}.
								</li>
							{/if}
							{#if c.role.ours}
								<li class="text-night-400">
									· Role set by us (how this character is usually played).
								</li>
							{/if}
						</ul>
					</section>
				{/if}
				<section class="panel p-5 text-sm">
					<h2 class="text-base">What they want</h2>
					<p class="mt-2 text-night-300">
						Scales on {c.build.profile.scaling.toUpperCase()} · Energy Recharge ~{c.build.profile
							.energy_recharge}%
					</p>
					<p class="mt-1 text-night-300">
						Sands {c.build.profile.sands.join(' / ')} · Goblet {c.build.profile.goblet.join(' / ')} ·
						Circlet {c.build.profile.circlet.join(' / ')}
					</p>
					{#if c.build.profile.sets.length}
						<p class="mt-1 text-night-300">Sets: {c.build.profile.sets.join(', ')}</p>
					{/if}
					<p class="mt-2 text-xs text-night-400">
						{c.build.profile.source === 'curated'
							? `Our profile${c.build.profile.confidence === 'medium' ? ' (still being reviewed)' : ''}`
							: 'Worked out from game data; no hand-written profile yet'}
					</p>
				</section>
			</div>
		</div>
	{:else if tab === 'teams'}
		<div class="panel mt-5 p-5 text-sm">
			<TeamsWith {uid} name={c.name} auto />
		</div>
	{:else}
		<section class="mt-5">
			<div class="flex flex-wrap items-baseline justify-between gap-2">
				<p class="text-sm text-night-300">
					Total crit value {c.total_crit_value.toFixed(0)} · 2 × Crit Rate + Crit DMG from substats
				</p>
				<a href="/u/{uid}/artifacts" class="text-sm text-gold-400 hover:text-gold-300"
					>Who should wear what →</a
				>
			</div>
			{#if c.artifacts.length}
				<ul class="mt-3 grid gap-3 sm:grid-cols-2">
					{#each c.artifacts as a (a.slot)}
						<li class="panel p-4 text-sm">
							<div class="flex items-baseline justify-between gap-2">
								<span class="truncate font-semibold text-night-100">{a.slot_name}</span>
								<span class="shrink-0 text-xs tabular-nums {cvTone(a.crit_value * 5)}"
									>+{a.level} · CV {a.crit_value}</span
								>
							</div>
							<p class="mt-0.5 text-xs text-night-400">{a.set}</p>
							<p class="mt-2 text-night-100">{a.main_stat.name} {a.main_stat.value}</p>
							<p class="mt-1 text-xs text-night-300">
								{#each a.sub_stats as s, i (i)}
									<span class="mr-2 whitespace-nowrap"
										>{s.name} {s.value}{s.rolls > 1 ? ` (${s.rolls})` : ''}</span
									>
								{/each}
							</p>
						</li>
					{/each}
				</ul>
			{:else}
				<p class="panel mt-3 p-4 text-sm text-night-300">No artifacts equipped.</p>
			{/if}
		</section>
	{/if}
{/if}
