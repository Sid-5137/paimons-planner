<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import CurrentTeam from '$lib/components/CurrentTeam.svelte';
	import PlayedTeams from '$lib/components/PlayedTeams.svelte';
	import SecondTeam from '$lib/components/SecondTeam.svelte';
	import ReactionFocus from '$lib/components/ReactionFocus.svelte';
	import RateTeam from '$lib/components/RateTeam.svelte';
	import TeamBuilder from '$lib/components/TeamBuilder.svelte';
	import TeamCard from '$lib/components/TeamCard.svelte';
	import type { Addition, CatalogCharacter, TeamsResponse, WhatIf } from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	let data = $state<TeamsResponse | null>(null);
	let missing = $state(false);
	let error = $state<string | null>(null);
	let openAdd = $state<string | null>(null);
	// Each Abyss team refreshes when the other is saved: they never share a character.
	let saved1 = $state(0);
	let saved2 = $state(0);

	let catalog = $state<CatalogCharacter[]>([]);
	let pick1 = $state('');
	let pick2 = $state('');
	let trial = $state<WhatIf | null>(null);
	let trying = $state(false);

	// The page's four parts; the chosen one is in the address (?tab=best) so it can be linked.
	const TABS = [
		{ key: 'mine', label: 'My team' },
		{ key: 'best', label: 'Best' },
		{ key: 'build', label: 'Build' },
		{ key: 'pull', label: 'Pull' }
	] as const;
	const tab = $derived(TABS.find((t) => t.key === page.url.searchParams.get('tab'))?.key ?? 'mine');

	$effect(() => {
		const current = uid;
		data = null;
		missing = false;
		error = null;
		api
			.teams(current)
			.then((r) => {
				if (current === uid) data = r;
			})
			.catch((e) => {
				if (current !== uid) return;
				if (e instanceof ApiError && e.status === 404) missing = true;
				else error = e instanceof ApiError ? e.message : 'Could not load teams.';
			});
		api.catalogCharacters().then((c) => (catalog = c));
	});

	async function tryIt() {
		const names = [pick1, pick2].filter(Boolean);
		if (!names.length) return;
		trying = true;
		try {
			trial = await api.whatIf(uid, names);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not calculate.';
		} finally {
			trying = false;
		}
	}

	const best = $derived(data?.teams[0]?.score ?? 0);

	function deltaText(d: number): string {
		return d > 0 ? `+${d}` : `${d}`;
	}

	function verdict(a: Addition): string {
		if (a.delta >= 6) return 'Big upgrade for your teams'; // the pull plan's "worth pulling"
		if (a.delta > 0) return 'Small upgrade';
		if (a.delta === 0) return "Doesn't change your best team";
		return a.after.cons[0] ?? "Doesn't fit your current characters";
	}
</script>

<svelte:head><title>Teams · Paimon's Planner</title></svelte:head>

<div class="flex flex-wrap items-end justify-between gap-4">
	<div>
		<h1 class="page-title">Teams</h1>
		<p class="page-sub">
			From your characters as they're built today. An estimate, not a simulation.
		</p>
	</div>
	<nav class="segmented w-full sm:w-auto" aria-label="Teams sections">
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
</div>

{#if error}
	<div class="panel mt-6 p-5 text-lost">{error}</div>
{:else if missing}
	<div class="panel mt-6 p-8 text-center">
		<p class="font-display text-2xl text-night-100">Link your account first</p>
		<p class="mt-2 text-night-300">Teams are built from your synced characters.</p>
		<a href="/link" class="btn btn-gold mt-5">Link my account</a>
	</div>
{:else if !data}
	<div class="mt-6 grid gap-4 lg:grid-cols-2">
		{#each [0, 1, 2, 3] as i (i)}<div class="skeleton h-56"></div>{/each}
	</div>
{:else if tab === 'mine'}
	<CurrentTeam {uid} roster={data.roster} refresh={saved2} onsaved={() => saved1++} />
	<SecondTeam {uid} roster={data.roster} refresh={saved1} onsaved={() => saved2++} />
	<PlayedTeams {uid} />
{:else if tab === 'best'}
	<section class="mt-6">
		<h2 class="text-xl">Your best teams</h2>
		{#if data.teams.length}
			<div class="mt-3 grid gap-4 lg:grid-cols-2">
				{#each data.teams.slice(0, 4) as t, i (t.members.map((m) => m.name).join())}
					<TeamCard team={t} title={i === 0 ? 'Best right now' : `Option ${i + 1}`} />
				{/each}
			</div>
		{:else}
			<p class="mt-2 text-night-300">Level at least four characters to 20+ to get team ideas.</p>
		{/if}
	</section>
	{#if data.by_reaction?.length}
		<ReactionFocus {uid} reactions={data.by_reaction} />
	{/if}
{:else if tab === 'build'}
	{#if data.roster.length}<TeamBuilder {uid} roster={data.roster} />{/if}
	{#if catalog.length}<RateTeam {uid} {catalog} owned={data.roster.map((r) => r.name)} />{/if}

	{#if data.potential.teams.length}
		{@const pot = data.potential}
		<section class="mt-8">
			<h2 class="text-xl">If everyone were built</h2>
			<p class="text-sm text-night-400">
				Every character you own at level {pot.level_cap}{pot.adventure_rank
					? ` (the most AR ${pot.adventure_rank} allows)`
					: ''} with a good weapon, talents and artifacts: who's worth building.
			</p>
			{#if pot.build_next.length}
				<div class="panel mt-3 p-4">
					<p class="text-sm text-night-200">Build these first:</p>
					<div class="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
						{#each pot.build_next as b (b.name)}
							<div class="well flex items-center gap-2 px-2 py-2">
								<ItemIcon name={b.name} icon={b.icon} rarity={b.rarity} size={40} />
								<div class="min-w-0">
									<p class="truncate text-sm text-night-100">{b.name}</p>
									<p class="text-[11px] text-night-400 tabular-nums">
										Lv {b.level ?? 1} → {pot.level_cap} · {b.teams}
										{b.teams === 1 ? 'team' : 'teams'}
									</p>
								</div>
							</div>
						{/each}
					</div>
				</div>
			{/if}
			<div class="mt-3 grid gap-4 lg:grid-cols-3">
				{#each pot.teams as t, i (t.members.map((m) => m.name).join())}
					<TeamCard team={t} title="Once built · option {i + 1}" />
				{/each}
			</div>
		</section>
	{/if}
{:else}
	{#if data.current_banner.length}
		<section class="mt-6">
			<div class="flex flex-wrap items-baseline justify-between gap-2">
				<h2 class="text-xl">On the banner now</h2>
				<a class="text-sm text-gold-300 hover:text-gold-200" href="/u/{uid}/planner"
					>Should you pull? See your pull plan →</a
				>
			</div>
			<p class="text-sm text-night-400">
				How the characters you can pull right now, 5★ and 4★, fit your account.
			</p>
			<div class="mt-3 grid gap-4 lg:grid-cols-2">
				{#each data.current_banner as a (a.name)}
					<div class="panel p-4">
						<div class="flex items-center gap-3">
							<ItemIcon name={a.name} icon={a.icon} rarity={a.rarity} size={52} />
							<div class="min-w-0 flex-1">
								<p class="font-display text-lg text-night-100">
									{a.name}
									<span
										class="text-xs {a.rarity === 5 ? 'text-r5' : 'text-r4'}"
										aria-label="{a.rarity} stars">{'★'.repeat(a.rarity)}</span
									>
								</p>
								<p class="text-sm {a.delta > 0 ? 'text-guaranteed' : 'text-night-300'}">
									{verdict(a)}
								</p>
							</div>
							<span
								class="font-display text-2xl tabular-nums {a.delta > 0
									? 'text-gold-400'
									: a.delta < 0
										? 'text-lost'
										: 'text-night-300'}">{deltaText(a.delta)}</span
							>
						</div>
						<div class="mt-3">
							<TeamCard team={a.after} title="Best team with {a.name}" compact />
						</div>
					</div>
				{/each}
			</div>
			{#if data.banner_all}
				{@const all = data.banner_all}
				<div class="parchment mt-4 flex flex-wrap items-center gap-3 p-4">
					<p class="flex-1 text-sm text-night-200">
						If you got <b class="text-night-100">everyone</b> new on the banners ({all.names.join(
							', '
						)}):
						<span class="text-night-300"
							>best team goes {best} → {all.after.score}{all.used.length
								? `, using ${all.used.join(' and ')}`
								: ''}</span
						>
					</p>
					<span
						class="font-display text-2xl tabular-nums {all.delta > 0
							? 'text-gold-400'
							: 'text-lost'}">{deltaText(all.delta)}</span
					>
				</div>
			{/if}
			{#if data.banner_owned.length}
				<p class="mt-3 text-sm text-night-400">
					You already have {data.banner_owned.map((m) => m.name).join(', ')}: another copy is a
					constellation.
				</p>
			{/if}
		</section>
	{/if}

	{#if data.best_additions.length}
		<section class="mt-8">
			<h2 class="text-xl">5★ characters that would help you most</h2>
			<p class="text-sm text-night-400">If you pulled them and built them to about level 80.</p>
			<div class="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
				{#each data.best_additions as a (a.name)}
					<button
						class="panel tile flex items-center gap-3 p-3 text-left transition hover:border-trim"
						aria-expanded={openAdd === a.name}
						onclick={() => (openAdd = openAdd === a.name ? null : a.name)}
					>
						<ItemIcon name={a.name} icon={a.icon} rarity={a.rarity} size={44} />
						<div class="min-w-0 flex-1">
							<p class="truncate text-sm font-semibold text-night-100">{a.name}</p>
							<p class="truncate text-[11px] text-night-400">
								{a.replaces.length ? `replaces ${a.replaces.join(', ')}` : 'joins your best team'}
							</p>
						</div>
						<span class="font-display text-xl text-gold-400 tabular-nums">+{a.delta}</span>
					</button>
				{/each}
			</div>
			{#each data.best_additions as a (a.name)}
				{#if openAdd === a.name}
					<div class="mt-3"><TeamCard team={a.after} title="Best team with {a.name}" /></div>
				{/if}
			{/each}
		</section>
	{/if}

	<section class="panel mt-8 p-5">
		<h2 class="text-xl">Try any character</h2>
		<p class="text-sm text-night-400">Pick one or two and see your best team with them.</p>
		<div class="mt-3 flex flex-wrap items-end gap-3">
			{#each [0, 1] as i (i)}
				<label class="min-w-48 flex-1">
					<span class="label">{i === 0 ? 'Character' : 'And (optional)'}</span>
					<select
						class="input"
						value={i === 0 ? pick1 : pick2}
						onchange={(e) =>
							i === 0 ? (pick1 = e.currentTarget.value) : (pick2 = e.currentTarget.value)}
					>
						<option value="">— choose —</option>
						{#each [...catalog].sort((a, b) => a.name.localeCompare(b.name)) as c (c.name)}
							<option value={c.name}>{c.name} · {c.rarity}★ {c.element}</option>
						{/each}
					</select>
				</label>
			{/each}
			<button class="btn btn-gold" disabled={!pick1 || trying} onclick={tryIt}>
				{trying ? 'Thinking…' : 'Show my team'}
			</button>
		</div>
		{#if trial?.after}
			<div class="mt-4 grid gap-4 lg:grid-cols-2">
				{#if trial.before}<TeamCard team={trial.before} title="Your best team now" compact />{/if}
				<TeamCard
					team={trial.after}
					title="Best team with {[pick1, pick2].filter(Boolean).join(' + ')} ({deltaText(
						trial.delta
					)})"
				/>
			</div>
		{:else if trial}
			<p class="mt-3 text-sm text-night-300">Not enough built characters to build a team yet.</p>
		{/if}
	</section>
{/if}
