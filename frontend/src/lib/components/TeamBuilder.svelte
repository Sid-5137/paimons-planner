<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import ItemIcon from './ItemIcon.svelte';
	import TeamCard from './TeamCard.svelte';
	import type { CustomTeams, RosterEntry } from '$lib/types';

	interface Props {
		uid: string;
		roster: RosterEntry[];
	}

	let { uid, roster }: Props = $props();

	// null = the default pick (everyone built enough to use); an array once the player changes it.
	let picked = $state<string[] | null>(null);
	let around = $state('');
	// Roles the team must have (the server checks each character's role tags).
	let needs = $state<string[]>([]);
	const NEEDS = [
		{ key: 'healer', label: 'Healer' },
		{ key: 'shielder', label: 'Shielder' },
		{ key: 'buffer', label: 'Buffer' },
		{ key: 'battery', label: 'Battery' }
	];
	let result = $state<CustomTeams | null>(null);
	let loading = $state(false);
	let error = $state<string | null>(null);

	const readyNames = $derived(roster.filter((r) => r.ready).map((r) => r.name));
	const chosen = $derived(picked ?? readyNames);
	const chosenSet = $derived(new Set(chosen));

	const presets = $derived([
		{ label: 'Built', names: readyNames },
		{ label: 'Lv 60+', names: roster.filter((r) => r.level >= 60).map((r) => r.name) },
		{ label: 'Lv 70+', names: roster.filter((r) => r.level >= 70).map((r) => r.name) },
		{ label: 'Everyone', names: roster.map((r) => r.name) }
	]);

	const storageKey = $derived(`pp.teamPick.${uid}`);

	// Restore this browser's last pick for the account (names no longer owned are dropped).
	$effect(() => {
		const key = storageKey;
		const owned = new Set(roster.map((r) => r.name));
		let saved: { picked?: string[]; around?: string; needs?: string[] } | null = null;
		try {
			saved = JSON.parse(localStorage.getItem(key) ?? 'null');
		} catch {
			saved = null;
		}
		picked = saved?.picked ? saved.picked.filter((n) => owned.has(n)) : null;
		around = saved?.around && owned.has(saved.around) ? saved.around : '';
		needs = (saved?.needs ?? []).filter((n) => NEEDS.some((x) => x.key === n));
	});

	function remember() {
		try {
			localStorage.setItem(storageKey, JSON.stringify({ picked, around, needs }));
		} catch {
			/* private mode: the pick just isn't remembered */
		}
	}

	function setPick(names: string[]) {
		picked = [...names];
		if (around && !names.includes(around)) around = '';
		remember();
	}

	function toggleNeed(key: string) {
		needs = needs.includes(key) ? needs.filter((n) => n !== key) : [...needs, key];
		remember();
	}

	function toggle(name: string) {
		setPick(chosenSet.has(name) ? chosen.filter((n) => n !== name) : [...chosen, name]);
	}

	function samePick(names: string[]): boolean {
		return names.length === chosen.length && names.every((n) => chosenSet.has(n));
	}

	// Recompute teams whenever the pick changes (debounced so quick taps make one request).
	let timer: ReturnType<typeof setTimeout>;
	$effect(() => {
		const names = [...chosen];
		const center = around;
		const wanted = [...needs];
		const account = uid;
		clearTimeout(timer);
		error = null;
		if (names.length < 4) {
			result = null;
			loading = false;
			return;
		}
		loading = true;
		timer = setTimeout(async () => {
			try {
				result = await api.customTeams(account, names, center ? [center] : [], wanted);
			} catch (e) {
				error = e instanceof ApiError ? e.message : 'Could not build teams.';
			} finally {
				loading = false;
			}
		}, 350);
		return () => clearTimeout(timer);
	});

	const gradeClass: Record<string, string> = {
		S: 'text-r5',
		A: 'text-gold-200',
		B: 'text-night-200',
		C: 'text-lost',
		D: 'text-lost'
	};
</script>

<section class="panel mt-8 p-5">
	<h2 class="text-xl">Team from your characters</h2>
	<p class="text-sm text-night-400">
		Your characters with their levels and build grades. We start with everyone you've levelled and
		geared; tap to leave someone out or bring them in. The teams below use only who you picked.
	</p>

	<div class="mt-4 flex flex-wrap items-center gap-2">
		{#each presets as p (p.label)}
			<button
				class="rounded-full px-3 py-1 text-xs ring-1 transition {samePick(p.names)
					? 'bg-gold-400/20 text-gold-200 ring-gold-400/50'
					: 'text-night-300 ring-night-600 hover:text-night-100'}"
				onclick={() => setPick(p.names)}
			>
				{p.label} <span class="tabular-nums opacity-70">{p.names.length}</span>
			</button>
		{/each}
		<span class="ml-auto text-xs text-night-400 tabular-nums">
			{chosen.length} of {roster.length} picked
		</span>
	</div>

	<div class="mt-3 grid grid-cols-4 gap-2 sm:grid-cols-6 lg:grid-cols-8">
		{#each roster as r (r.name)}
			{@const on = chosenSet.has(r.name)}
			<button
				class="relative flex flex-col items-center gap-1 rounded-xl p-2 text-center transition {on
					? 'bg-night-700/70 ring-1 ring-gold-400/40'
					: 'opacity-40 grayscale hover:opacity-75'}"
				aria-pressed={on}
				title={on ? `Leave ${r.name} out` : `Use ${r.name}`}
				onclick={() => toggle(r.name)}
			>
				<ItemIcon name={r.name} icon={r.icon} rarity={r.rarity} size={48} />
				<span class="line-clamp-1 w-full text-[11px] leading-tight text-night-100">{r.name}</span>
				<span class="text-[10px] leading-none text-night-400 tabular-nums">
					Lv {r.level}{#if r.grade !== '-'}{' · '}<b class={gradeClass[r.grade]}>{r.grade}</b>{/if}
				</span>
				{#if around === r.name}
					<span
						class="absolute top-1 right-1 flex h-5 w-5 items-center justify-center rounded-full bg-gold-400 text-[10px] text-night-950"
						aria-label="Built around">★</span
					>
				{/if}
			</button>
		{/each}
	</div>

	<div class="mt-4 flex flex-wrap items-end gap-3">
		<label class="min-w-48">
			<span class="label">Build around (optional)</span>
			<select
				class="input"
				value={around}
				onchange={(e) => {
					around = e.currentTarget.value;
					remember();
				}}
			>
				<option value="">— anyone —</option>
				{#each roster.filter((r) => chosenSet.has(r.name)) as r (r.name)}
					<option value={r.name}>{r.name} · Lv {r.level}</option>
				{/each}
			</select>
		</label>
		<div>
			<span class="label">Team must have</span>
			<div class="flex flex-wrap gap-1.5">
				{#each NEEDS as n (n.key)}
					<button
						class="rounded-full px-3 py-1.5 text-xs ring-1 transition {needs.includes(n.key)
							? 'bg-gold-400/20 text-gold-200 ring-gold-400/50'
							: 'text-night-300 ring-night-600 hover:text-night-100'}"
						aria-pressed={needs.includes(n.key)}
						onclick={() => toggleNeed(n.key)}>{n.label}</button
					>
				{/each}
			</div>
		</div>
		{#if loading}<span class="pb-2 text-xs text-night-400">Building teams…</span>{/if}
	</div>

	{#if error}
		<p class="mt-3 text-sm text-lost">{error}</p>
	{:else if chosen.length < 4}
		<p class="mt-4 text-sm text-night-300">
			Pick at least 4 characters ({4 - chosen.length} more).
		</p>
	{:else if result}
		{#if result.pool_capped}
			<p class="mt-3 text-xs text-night-400">
				That's a lot of characters: teams use your 18 strongest picks.
			</p>
		{/if}
		{#if result.teams.length}
			<div class="mt-4 grid gap-4 lg:grid-cols-3 {loading ? 'opacity-60' : ''}">
				{#each result.teams as t, i (t.members.map((m) => m.name).join())}
					<TeamCard
						team={t}
						title={i === 0 ? 'Best with your pick' : `Option ${i + 1}`}
						highlight={around ? [around] : []}
					/>
				{/each}
			</div>
		{:else}
			<p class="mt-4 text-sm text-night-300">
				{needs.length
					? `None of your picked characters can be the ${needs.join(' and ')} that team needs.`
					: 'No team fits those picks.'}
			</p>
		{/if}
	{/if}
</section>
