<script lang="ts">
	import Icon from '$lib/components/Icon.svelte';
	import CharacterTabs from '$lib/components/CharacterTabs.svelte';
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import { elementColor, timeAgo } from '$lib/format';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import TeamsWith from '$lib/components/TeamsWith.svelte';
	import type { Character, Roster } from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	let roster = $state<Roster | null>(null);
	let missing = $state(false);
	let error = $state<string | null>(null);
	let element = $state<string>('');
	let role = $state<string>('');
	let q = $state('');
	let sort = $state<'level' | 'needs' | 'crit' | 'cons'>('level');
	let open = $state<string | null>(null);
	let refreshing = $state(false);

	async function refreshShowcase() {
		refreshing = true;
		try {
			await api.lookupUid(uid);
			roster = await api.characters(uid);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not refresh the showcase.';
		} finally {
			refreshing = false;
		}
	}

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
				(!role || c.role?.role === role || !!c.role?.also.some((a) => a.key === role)) &&
				(!q || c.name.toLowerCase().includes(q.trim().toLowerCase()))
		);
		if (sort === 'needs') list = [...list].sort((a, b) => rankForWork(a) - rankForWork(b));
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
		const t = c.talent_levels;
		return [t.normal, t.skill, t.burst].map((v) => v ?? '?').join(' / ');
	}

	// Graded characters with the lowest score first; early/unbuilt ones last.
	function rankForWork(c: Character): number {
		return c.build.grade === '-' ? 1000 + (90 - c.level) : c.build.score;
	}

	const gradeClass: Record<string, string> = {
		S: 'bg-linear-to-b from-r5 to-r5-deep text-night-950',
		A: 'bg-gold-400/15 text-gold-300 ring-1 ring-gold-400/35',
		B: 'bg-r4/15 text-r4 ring-1 ring-r4/30',
		C: 'bg-lost/15 text-lost ring-1 ring-lost/30',
		D: 'bg-lost/25 text-lost ring-1 ring-lost/40'
	};
	const severityDot: Record<string, string> = {
		high: 'bg-lost',
		medium: 'bg-gold-400',
		low: 'bg-night-400'
	};
	// Main DPS, Sub-DPS, Support (app/recommend/roles.py on the server).
	const ROLE_GROUPS = [
		{ key: 'dps', name: 'Main DPS', hint: 'On the field dealing most of the damage' },
		{ key: 'sub_dps', name: 'Sub-DPS', hint: 'Damage from off the field or in short bursts' },
		{ key: 'support', name: 'Support', hint: 'Heal, shield, buff or debuff for the team' }
	] as const;
	const TAG_STYLE: Record<string, string> = {
		healer: 'bg-guaranteed/15 text-guaranteed',
		shielder: 'bg-geo/15 text-geo',
		buffer: 'bg-gold-400/15 text-gold-300',
		debuffer: 'bg-r4/15 text-r4',
		battery: 'bg-electro/15 text-electro',
		converter: 'bg-hydro/15 text-hydro',
		off_field: 'bg-white/[0.06] text-night-300'
	};
	const ROLE_STYLE: Record<string, string> = {
		dps: 'bg-pyro/15 text-pyro ring-1 ring-pyro/30',
		sub_dps: 'bg-anemo/15 text-anemo ring-1 ring-anemo/30',
		support: 'bg-hydro/15 text-hydro ring-1 ring-hydro/30'
	};
	// Each group: the characters whose main role it is, then those who can also play it.
	const byRole = $derived.by(() => {
		const built = (roster?.characters ?? [])
			.filter((c) => c.role && c.level > 1)
			.sort((a, b) => b.level - a.level || b.rarity - a.rarity);
		return Object.fromEntries(
			ROLE_GROUPS.map((g) => [
				g.key,
				[
					...built.filter((c) => c.role.role === g.key).map((c) => ({ c, also: false })),
					...built
						.filter((c) => c.role.also.some((a) => a.key === g.key))
						.map((c) => ({ c, also: true }))
				]
			])
		) as Record<string, { c: Character; also: boolean }[]>;
	});
	const ROLE_PREVIEW = 5;
	let rolesOpen = $state<Record<string, boolean>>({});
	function jumpTo(c: Character) {
		role = '';
		element = '';
		q = '';
		open = c.id;
		setTimeout(() =>
			document
				.getElementById(`char-${c.id}`)
				?.scrollIntoView({ behavior: 'smooth', block: 'center' })
		);
	}
	const iconFor = (name: string) => roster?.characters.find((c) => c.name === name);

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
		<h1 class="page-title">Your characters</h1>
		{#if roster}
			<p class="mt-1 text-sm text-night-400">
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
		<a href="/link" class="text-gold-400 underline">Link your account</a> to see all of them, plus wishes
		and resin.
	</p>
{/if}
<CharacterTabs {uid} />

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
	{#if roster.next_steps.length}
		<section class="parchment mt-6 p-5">
			<h2 class="text-lg">Your next upgrades</h2>
			<p class="text-xs text-ink-soft">
				The fixes worth the most right now, favouring the characters you use most.
			</p>
			<ol class="mt-3 grid gap-2 sm:grid-cols-2">
				{#each roster.next_steps as step, i (i)}
					{@const ch = iconFor(step.character)}
					<li class="flex items-center gap-3 rounded-xl bg-parchment-deep/60 px-3 py-2">
						<span
							class="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-gold-400/15 font-display text-xs font-semibold text-gold-300"
							>{i + 1}</span
						>
						{#if ch}<ItemIcon
								name={ch.name}
								icon={ch.icon}
								rarity={ch.rarity}
								size={36}
								round
							/>{/if}
						<span class="text-sm text-ink">{step.message}</span>
					</li>
				{/each}
			</ol>
		</section>
	{/if}

	<section class="mt-6">
		<h2 class="text-lg">Roles</h2>
		<p class="text-xs text-night-400">
			How each character is played, read from their own kit (attack infusions, summons, heals,
			shields, buffs). Tap one to see why. Characters still at level 1 are left out.
		</p>
		<div class="mt-3 grid gap-3 lg:grid-cols-3">
			{#each ROLE_GROUPS as g (g.key)}
				<div class="panel p-3">
					<div class="flex items-baseline justify-between gap-2">
						<p class="font-display font-semibold text-night-100">
							<span class="rounded-md px-1.5 py-0.5 text-xs {ROLE_STYLE[g.key]}">{g.name}</span>
						</p>
						<span class="text-xs text-night-400 tabular-nums">{byRole[g.key].length}</span>
					</div>
					<p class="mt-1 text-[11px] text-night-400">{g.hint}</p>
					<ul class="mt-2 grid grid-cols-2 gap-1 sm:grid-cols-3 lg:grid-cols-1">
						{#each rolesOpen[g.key] ? byRole[g.key] : byRole[g.key].slice(0, ROLE_PREVIEW) as { c, also } (c.id)}
							<li>
								<button
									class="flex w-full items-center gap-2.5 rounded-lg px-1.5 py-1 text-left hover:bg-white/[0.04]"
									onclick={() => jumpTo(c)}
								>
									<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity} size={32} round />
									<span class="min-w-0 flex-1">
										<span
											class="block truncate text-sm {also ? 'text-night-300' : 'text-night-100'}"
											>{c.name}</span
										>
										<span class="block truncate text-[10px] text-night-400"
											>{also
												? `Lv ${c.level} · also, mainly ${c.role.name}`
												: [
														`Lv ${c.level}`,
														...c.role.tags.filter((t) => t.key !== 'off_field').map((t) => t.name)
													].join(' · ')}</span
										>
									</span>
									{#if c.build.grade !== '-'}
										<span class="text-xs font-semibold text-night-300">{c.build.grade}</span>
									{/if}
								</button>
							</li>
						{:else}
							<li class="px-1.5 py-1 text-xs text-night-400">Nobody yet.</li>
						{/each}
					</ul>
					{#if byRole[g.key].length > ROLE_PREVIEW}
						<button
							class="mt-1 px-1.5 text-xs text-gold-400 hover:text-gold-300"
							aria-expanded={!!rolesOpen[g.key]}
							onclick={() => (rolesOpen[g.key] = !rolesOpen[g.key])}
						>
							{rolesOpen[g.key] ? 'Show fewer' : `Show all ${byRole[g.key].length}`}
						</button>
					{/if}
				</div>
			{/each}
		</div>
	</section>

	<div class="mt-6 flex flex-wrap items-center gap-2">
		<div class="segmented flex-wrap">
			<button aria-pressed={role === ''} onclick={() => (role = '')}>Any role</button>
			{#each ROLE_GROUPS as g (g.key)}
				<button aria-pressed={role === g.key} onclick={() => (role = role === g.key ? '' : g.key)}
					>{g.name}</button
				>
			{/each}
		</div>
		<div class="segmented flex-wrap">
			<button aria-pressed={element === ''} onclick={() => (element = '')}>All</button>
			{#each elements as el (el)}
				<button
					class="inline-flex items-center gap-1.5"
					aria-pressed={element === el}
					onclick={() => (element = element === el ? '' : el)}
				>
					<span class="h-2 w-2 rounded-full" style="background:{elementColor[el]}"></span>
					{el}
				</button>
			{/each}
		</div>
		<label class="relative min-w-40 flex-1 sm:max-w-56">
			<Icon
				name="search"
				size={16}
				class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-night-400"
			/>
			<input
				class="input py-2 pl-9 text-sm"
				placeholder="Search"
				aria-label="Search"
				bind:value={q}
			/>
		</label>
		<select class="input w-auto py-2 text-sm" bind:value={sort} aria-label="Sort">
			<option value="level">Sort: rarity & level</option>
			<option value="crit">Sort: artifact crit value</option>
			<option value="cons">Sort: constellations</option>
		</select>
	</div>

	<div class="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
		{#each shown as c (c.id)}
			{@const bonus = dmgBonus(c)}
			<article id="char-{c.id}" class="panel flex flex-col overflow-hidden">
				<button
					class="flex items-center gap-3 p-4 text-left"
					onclick={() => (open = open === c.id ? null : c.id)}
					aria-expanded={open === c.id}
				>
					<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity} size={56} />
					<div class="min-w-0 flex-1">
						<p
							class="flex items-center gap-2 truncate font-display text-lg font-semibold text-night-100"
						>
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
						{#if c.role}
							<p class="mt-1.5 flex flex-wrap gap-1">
								<span
									class="rounded-md px-1.5 py-0.5 text-[10px] font-semibold {ROLE_STYLE[
										c.role.role
									]}">{c.role.name}</span
								>
								{#each c.role.also as a (a.key)}
									<span
										class="rounded-md px-1.5 py-0.5 text-[10px] text-night-300 ring-1 ring-white/10"
										>also {a.name}</span
									>
								{/each}
								{#each c.role.tags.filter((t) => t.key !== 'off_field') as t (t.key)}
									<span class="rounded-md px-1.5 py-0.5 text-[10px] {TAG_STYLE[t.key] ?? ''}"
										>{t.name}</span
									>
								{/each}
							</p>
						{/if}
					</div>
					<div class="flex flex-col items-center">
						{#if c.build.grade !== '-'}
							<span
								class="flex h-10 w-10 items-center justify-center rounded-xl font-display text-xl {gradeClass[
									c.build.grade
								]}">{c.build.grade}</span
							>
							<span class="mt-0.5 text-[10px] text-night-400">build</span>
						{:else}
							<span class="chip bg-night-800 text-night-400">
								{c.build.status === 'early' ? 'Early' : 'Not built'}
							</span>
						{/if}
					</div>
				</button>

				{#if c.build.grade !== '-' && c.build.findings.length}
					<p class="flex items-start gap-2 px-4 pb-2 text-xs text-night-200">
						<span
							class="mt-1 h-1.5 w-1.5 shrink-0 rounded-full {severityDot[
								c.build.findings[0].severity
							]}"
						></span>
						{c.build.findings[0].message}
					</p>
				{/if}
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
					<div class="border-t border-white/[0.06] bg-night-900/40 p-4 text-xs">
						{#if c.build.findings.length}
							<p class="mb-1.5 font-semibold tracking-wider text-night-400 uppercase">
								What to fix
							</p>
							<ul class="mb-3 space-y-1.5">
								{#each c.build.findings as f, i (i)}
									<li class="flex items-start gap-2 text-night-200">
										<span class="mt-1 h-1.5 w-1.5 shrink-0 rounded-full {severityDot[f.severity]}"
										></span>
										{f.message}
									</li>
								{/each}
							</ul>
						{/if}
						<TeamsWith {uid} name={c.name} />
						{#if c.role?.reasons.length}
							<p class="mb-1.5 font-semibold tracking-wider text-night-400 uppercase">
								Why {c.role.name}
							</p>
							<ul class="mb-3 space-y-1 text-night-200">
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
						{/if}
						{#if c.build.good.length}
							<ul class="mb-3 space-y-1 text-guaranteed">
								{#each c.build.good as g, i (i)}<li>✓ {g}</li>{/each}
							</ul>
						{/if}
						<div class="mb-3 rounded-lg bg-white/[0.03] px-3 py-2 text-night-300">
							<p>
								<span class="text-gold-200">{c.role?.name ?? c.build.profile.role}</span>
								· scales on {c.build.profile.scaling.toUpperCase()} · Energy Recharge ~{c.build
									.profile.energy_recharge}%
							</p>
							<p class="mt-1">
								Sands {c.build.profile.sands.join(' / ')} · Goblet {c.build.profile.goblet.join(
									' / '
								)} · Circlet {c.build.profile.circlet.join(' / ')}
							</p>
							{#if c.build.profile.sets.length}
								<p class="mt-1">Sets: {c.build.profile.sets.join(', ')}</p>
							{/if}
							<p class="mt-1 text-[10px] text-night-400">
								{c.build.profile.source === 'curated'
									? `Our profile${c.build.profile.confidence === 'medium' ? ' (still being reviewed)' : ''}`
									: 'Worked out from game data; no hand-written profile yet'}
								· total artifact crit value {c.total_crit_value.toFixed(0)}
							</p>
						</div>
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
								<li class="rounded-lg bg-white/[0.03] px-3 py-2">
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
		Grades come from our own checks: level, weapon, talents, artifact main stats, set bonus, Energy
		Recharge and crit balance. Crit value = 2 × Crit Rate + Crit DMG from substats.
	</p>
{/if}
