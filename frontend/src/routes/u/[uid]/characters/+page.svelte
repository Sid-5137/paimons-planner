<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import { elementColor, timeAgo } from '$lib/format';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import type { Character, Roster } from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	let roster = $state<Roster | null>(null);
	let missing = $state(false);
	let error = $state<string | null>(null);
	let element = $state<string>('');
	let q = $state('');
	let sort = $state<'level' | 'crit' | 'cons'>('level');
	let open = $state<string | null>(null);

	$effect(() => {
		const current = uid;
		roster = null;
		missing = false;
		error = null;
		api
			.characters(current)
			.then((r) => (roster = r))
			.catch((e) => {
				if (e instanceof ApiError && e.status === 404) missing = true;
				else error = e instanceof ApiError ? e.message : 'Could not load characters.';
			});
	});

	const elements = ['Pyro', 'Hydro', 'Anemo', 'Electro', 'Dendro', 'Cryo', 'Geo'];
	const shown = $derived.by(() => {
		let list = (roster?.characters ?? []).filter(
			(c) =>
				(!element || c.element === element) &&
				(!q || c.name.toLowerCase().includes(q.trim().toLowerCase()))
		);
		if (sort === 'crit') list = [...list].sort((a, b) => b.total_crit_value - a.total_crit_value);
		if (sort === 'cons') list = [...list].sort((a, b) => b.constellation - a.constellation);
		return list;
	});

	const KEY_STATS = [
		['Max HP', 'HP'],
		['ATK', 'ATK'],
		['DEF', 'DEF'],
		['Elemental Mastery', 'EM'],
		['CRIT Rate', 'CR'],
		['CRIT DMG', 'CD'],
		['Energy Recharge', 'ER']
	] as const;

	function dmgBonus(c: Character): [string, string] | null {
		const key = Object.keys(c.stats).find((k) => k.startsWith(c.element) && k.includes('DMG'));
		return key ? [key.replace(' DMG Bonus', ' DMG'), c.stats[key]] : null;
	}

	function talentText(c: Character): string {
		return c.talents
			.slice(0, 3)
			.map((t) => t.level)
			.join(' / ');
	}

	function cvTone(cv: number): string {
		if (cv >= 180) return 'text-r5';
		if (cv >= 130) return 'text-gold-200';
		if (cv >= 80) return 'text-night-200';
		return 'text-night-400';
	}
</script>

<svelte:head><title>Characters · Paimon's Planner</title></svelte:head>

<div class="flex flex-wrap items-end justify-between gap-4">
	<div>
		<h1 class="text-3xl sm:text-4xl">Your characters</h1>
		{#if roster}
			<p class="mt-1 text-sm text-night-400">
				{roster.characters.length} characters · from HoYoLAB · updated {timeAgo(roster.fetched_at)}
			</p>
		{/if}
	</div>
	<a href="/link" class="btn btn-ghost">Sync</a>
</div>

{#if error}
	<div class="panel mt-6 p-5 text-lost">{error}</div>
{:else if missing}
	<div class="panel mt-6 p-8 text-center">
		<p class="font-display text-2xl text-gold-200">No characters yet</p>
		<p class="mx-auto mt-2 max-w-md text-night-300">
			Link your HoYoverse account and we'll bring in every character with their level,
			constellations, talents, weapon and artifacts.
		</p>
		<a href="/link" class="btn btn-gold mt-5">Link my account</a>
	</div>
{:else if !roster}
	<div class="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
		{#each [0, 1, 2, 3, 4, 5] as i (i)}<div class="panel h-44 animate-pulse"></div>{/each}
	</div>
{:else}
	<div class="panel mt-6 flex flex-wrap items-center gap-3 p-4">
		<div class="flex flex-wrap gap-1.5">
			<button
				class="chip px-3 py-1 {element === '' ? 'bg-gold-400/20 text-gold-200' : 'text-night-300'}"
				onclick={() => (element = '')}>All</button
			>
			{#each elements as el (el)}
				<button
					class="chip px-3 py-1 ring-1 {element === el ? 'bg-night-700' : 'ring-transparent'}"
					style="color:{elementColor[el]};--tw-ring-color:{elementColor[el]}"
					onclick={() => (element = element === el ? '' : el)}>{el}</button
				>
			{/each}
		</div>
		<input class="input max-w-52 py-1.5 text-sm" placeholder="Search" bind:value={q} />
		<select class="input w-auto py-1.5 text-sm" bind:value={sort} aria-label="Sort">
			<option value="level">Sort: rarity & level</option>
			<option value="crit">Sort: artifact crit value</option>
			<option value="cons">Sort: constellations</option>
		</select>
	</div>

	<div class="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
		{#each shown as c (c.id)}
			{@const bonus = dmgBonus(c)}
			<article class="panel flex flex-col overflow-hidden">
				<button
					class="flex items-center gap-3 p-4 text-left"
					onclick={() => (open = open === c.id ? null : c.id)}
					aria-expanded={open === c.id}
				>
					<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity} size={56} />
					<div class="min-w-0 flex-1">
						<p class="flex items-center gap-2 truncate font-display text-lg text-gold-200">
							<span
								class="h-2.5 w-2.5 shrink-0 rounded-full"
								style="background:{elementColor[c.element]}"
							></span>
							{c.name}
						</p>
						<p class="text-xs text-night-300">
							Lv {c.level} · C{c.constellation} · Talents {talentText(c)}
						</p>
						<p class="mt-0.5 truncate text-xs text-night-400">
							{c.weapon.name} · Lv {c.weapon.level} · R{c.weapon.refinement}
						</p>
					</div>
					<div class="text-right">
						<p class="font-display text-xl tabular-nums {cvTone(c.total_crit_value)}">
							{c.total_crit_value.toFixed(0)}
						</p>
						<p class="text-[10px] text-night-400">crit value</p>
					</div>
				</button>

				<div class="flex flex-wrap gap-1.5 px-4 pb-3">
					{#each c.active_sets as s (s.name)}
						<span class="chip bg-night-700/80 text-night-200">{s.pieces}pc {s.name}</span>
					{:else}
						<span class="chip bg-night-800 text-night-400">
							{c.artifacts.length ? 'Mixed sets' : 'No artifacts'}
						</span>
					{/each}
				</div>

				{#if open === c.id}
					<div class="border-t border-gold-400/10 bg-night-900/40 p-4 text-xs">
						<div class="grid grid-cols-4 gap-2">
							{#each KEY_STATS as [key, label] (key)}
								{#if c.stats[key]}
									<div class="rounded-lg bg-night-800/70 px-2 py-1.5">
										<p class="text-night-400">{label}</p>
										<p class="font-semibold text-night-200 tabular-nums">{c.stats[key]}</p>
									</div>
								{/if}
							{/each}
							{#if bonus}
								<div class="rounded-lg bg-night-800/70 px-2 py-1.5">
									<p class="text-night-400">{bonus[0]}</p>
									<p class="font-semibold text-night-200 tabular-nums">{bonus[1]}</p>
								</div>
							{/if}
						</div>
						<ul class="mt-3 space-y-2">
							{#each c.artifacts as a (a.slot)}
								<li class="rounded-lg bg-night-800/50 px-3 py-2">
									<div class="flex items-baseline justify-between gap-2">
										<span class="truncate text-night-200">
											{a.slot_name} ·
											<span class="text-gold-200">{a.main_stat.name} {a.main_stat.value}</span>
										</span>
										<span class="shrink-0 tabular-nums {cvTone(a.crit_value * 5)}">
											+{a.level} · CV {a.crit_value}
										</span>
									</div>
									<p class="mt-1 text-night-400">
										{#each a.sub_stats as s, i (i)}
											<span class="mr-2 whitespace-nowrap"
												>{s.name} {s.value}{s.rolls > 1 ? ` (${s.rolls})` : ''}</span
											>
										{/each}
									</p>
								</li>
							{/each}
						</ul>
					</div>
				{/if}
			</article>
		{/each}
	</div>
	<p class="mt-6 text-center text-xs text-night-400">
		Crit value = 2 × Crit Rate + Crit DMG from artifact substats. Build advice comes next.
	</p>
{/if}
