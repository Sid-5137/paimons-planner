<script lang="ts">
	import { page } from '$app/state';
	import { onDestroy, onMount } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { api, ApiError } from '$lib/api';
	import Icon from '$lib/components/Icon.svelte';
	import { decodeSpots, hoyolabLink, labelName, spotTitle, tally, type Spot } from '$lib/map';
	import type { DrawnSpot, MapView, TeyvatMap } from '$lib/teyvat';
	import type { AccountMap, MapCatalog, MapInfo, MapLabel, MapLayer, MapSpots } from '$lib/types';

	const PREFS_KEY = 'pp.map';
	// Ring (and zoomed-out dot) colour per quick layer; anything found with search is green.
	const RINGS: Record<string, string> = {
		shrines: '#f3d58f',
		chests: '#d99a4c',
		chest_puzzles: '#9b7bd4',
		oculi: '#6fd1b2',
		travel: '#4fc3f2'
	};
	const EXTRA_RING = '#a8d14b';

	interface Prefs {
		map?: number;
		shown?: Record<string, number[]>;
		hideDone?: boolean;
		views?: Record<string, MapView>;
	}

	function readPrefs(): Prefs {
		try {
			return JSON.parse(localStorage.getItem(PREFS_KEY) ?? '{}') as Prefs;
		} catch {
			return {}; // storage blocked: defaults
		}
	}
	const prefs = readPrefs();
	function savePrefs() {
		try {
			localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
		} catch {
			/* not remembered, that's fine */
		}
	}

	const uid = $derived(page.params.uid ?? '');
	let catalog = $state<MapCatalog | null>(null);
	let info = $state<MapInfo | null>(null);
	let spots = $state<MapSpots | null>(null);
	let account = $state<AccountMap | null>(null);
	let error = $state<string | null>(null);
	let loading = $state(true);
	const shown = new SvelteSet<number>();
	const done = new SvelteSet<number>();
	let hideDone = $state(prefs.hideDone ?? true);
	let selected = $state<DrawnSpot | null>(null);
	let note = $state<{ note: string; image: string } | null>(null);
	let noteFor = $state<number | null>(null);
	let saving = $state(false);
	let markError = $state<string | null>(null);
	let search = $state('');
	let panelOpen = $state(false);
	const expanded = new SvelteSet<string>(['shrines']);
	let el: HTMLDivElement;
	let view: TeyvatMap | null = null;
	let destroyed = false;

	const byLabel = $derived(spots ? decodeSpots(spots.points) : new Map<number, Spot[]>());
	const labels = $derived(new Map((spots?.labels ?? []).map((l) => [l.id, l])));
	const layerOf = $derived.by(() => {
		const out = new Map<number, MapLayer>();
		for (const layer of catalog?.layers ?? []) for (const l of layer.labels) out.set(l.id, layer);
		return out;
	});
	// Each quick layer with only the categories this map has.
	const layers = $derived(
		(catalog?.layers ?? [])
			.map((layer) => ({
				layer,
				labels: layer.labels.map((l) => labels.get(l.id)).filter((l): l is MapLabel => !!l)
			}))
			.filter((g) => g.labels.length)
	);
	const extras = $derived([...shown].filter((id) => !layerOf.has(id) && labels.has(id)));
	const results = $derived.by(() => {
		const q = search.trim().toLowerCase();
		if (q.length < 2 || !spots) return [];
		return spots.labels
			.filter((l) => l.parent && l.count && l.name.toLowerCase().includes(q))
			.slice(0, 10);
	});
	const have = $derived(account?.progress?.have ?? {});

	// What the canvas draws: search finds first, then the quick layers bottom-up, so shrines
	// end up on top.
	const drawList = $derived.by(() => {
		const order = [...extras];
		for (const g of [...layers].reverse()) order.push(...g.labels.map((l) => l.id));
		const out: DrawnSpot[] = [];
		for (const id of order) {
			if (!shown.has(id)) continue;
			const label = labels.get(id);
			const key = layerOf.get(id)?.key ?? '';
			const ring = RINGS[key] ?? EXTRA_RING;
			const big = key === 'shrines';
			for (const s of byLabel.get(id) ?? []) {
				const ticked = done.has(s.id);
				if (ticked && hideDone && selected?.id !== s.id) continue;
				out.push({ ...s, icon: label?.icon ?? '', ring, done: ticked, big });
			}
		}
		return out;
	});

	$effect(() => {
		// Read both first: while the map is still loading, `view?.` would skip them and the
		// effect would never run again.
		const list = drawList;
		const pick = selected?.id ?? null;
		view?.setSpots(list, pick);
	});

	function rememberShown() {
		if (!info) return;
		prefs.shown = { ...(prefs.shown ?? {}), [info.id]: [...shown] };
		savePrefs();
	}

	function setShown(ids: number[], on: boolean) {
		for (const id of ids) {
			if (on) shown.add(id);
			else shown.delete(id);
		}
		rememberShown();
	}

	function toggleHideDone() {
		hideDone = !hideDone;
		prefs.hideDone = hideDone;
		savePrefs();
	}

	async function openMap(next: MapInfo) {
		if (view) {
			prefs.views = { ...(prefs.views ?? {}), [info!.id]: view.view() };
			view.destroy();
			view = null;
		}
		info = next;
		prefs.map = next.id;
		savePrefs();
		selected = null;
		spots = null;
		loading = true;
		error = null;
		try {
			const [data, mod] = await Promise.all([api.mapSpots(next.id), import('$lib/teyvat')]);
			if (destroyed || info?.id !== next.id) return;
			spots = data;
			shown.clear();
			const saved = prefs.shown?.[next.id];
			const defaults = (catalog?.layers ?? [])
				.filter((l) => l.show)
				.flatMap((l) => l.labels.map((x) => x.id));
			for (const id of saved ?? defaults) shown.add(id);
			syncDone();
			view = mod.createMap(el, next, prefs.views?.[next.id] ?? null, {
				pick,
				moved: (v) => {
					prefs.views = { ...(prefs.views ?? {}), [next.id]: v };
					savePrefs();
				}
			});
			view.setSpots(drawList, null);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not load the map.';
		} finally {
			loading = false;
		}
	}

	function syncDone() {
		done.clear();
		for (const id of account?.done[String(info?.id)] ?? []) done.add(id);
	}

	function pick(spot: DrawnSpot | null) {
		selected = spot;
		markError = null;
		panelOpen = false;
		if (!spot || !info) return;
		if (noteFor === spot.id) return;
		note = null;
		noteFor = spot.id;
		const mapId = info.id;
		api
			.mapSpotNote(mapId, spot.id)
			.then((n) => {
				if (noteFor === spot.id) note = n;
			})
			.catch(() => {
				if (noteFor === spot.id) note = { note: '', image: '' };
			});
	}

	async function toggleDone() {
		if (!selected || !info || saving) return;
		const id = selected.id;
		const was = done.has(id);
		if (was) done.delete(id);
		else done.add(id);
		selected = { ...selected, done: !was };
		saving = true;
		markError = null;
		try {
			const r = await api.markSpots(uid, info.id, [id], !was);
			if (account) account.done = r.done;
		} catch (e) {
			if (was) done.add(id);
			else done.delete(id);
			if (selected?.id === id) selected = { ...selected, done: was };
			markError = e instanceof ApiError ? e.message : 'Could not save that. Try again.';
		} finally {
			saving = false;
		}
	}

	function onKey(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			if (selected) selected = null;
			else panelOpen = false;
		}
	}

	// Ticks and exploration follow the account (switching accounts keeps this page). The map
	// doesn't wait for them: a stale Battle Chronicle is refreshed first, which can take a second.
	$effect(() => {
		const current = uid;
		account = null;
		done.clear();
		api
			.accountMap(current)
			.then((acc) => {
				if (current !== uid) return;
				account = acc;
				syncDone();
			})
			.catch(() => {});
	});

	onMount(async () => {
		try {
			const cat = await api.mapCatalog();
			catalog = cat;
			const first = cat.maps.find((m) => m.id === prefs.map) ?? cat.maps[0];
			if (first) await openMap(first);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not load the map.';
			loading = false;
		}
	});

	onDestroy(() => {
		destroyed = true;
		view?.destroy();
	});

	const selectedLabel = $derived(selected ? labels.get(selected.label) : undefined);
	const selectedLayer = $derived(selected ? layerOf.get(selected.label) : undefined);
	const regions = $derived(account?.progress?.regions ?? []);
	const fmt = (n: number) => n.toLocaleString();
</script>

<svelte:head><title>Map · Paimon's Planner</title></svelte:head>
<svelte:window onkeydown={onKey} />

<div class="flex flex-wrap items-end gap-3">
	<div class="min-w-0 flex-1">
		<h1 class="page-title">Map</h1>
		<p class="page-sub">
			Shrines of Depths, chests and oculi on the map of Teyvat. Tick off what you've done.
		</p>
	</div>
	{#if catalog && catalog.maps.length > 1}
		<label class="w-full sm:w-auto">
			<span class="sr-only">Map</span>
			<select
				class="input py-2"
				value={info?.id}
				onchange={(e) => {
					const next = catalog?.maps.find((m) => m.id === Number(e.currentTarget.value));
					if (next) openMap(next);
				}}
			>
				{#each catalog.maps as m (m.id)}
					<option value={m.id}>{m.name}</option>
				{/each}
			</select>
		</label>
	{/if}
</div>

{#snippet count(ticked: number, total: number)}
	<span class="shrink-0 text-xs whitespace-nowrap text-night-400 tabular-nums">
		{#if ticked}<span class="text-guaranteed">{fmt(ticked)}</span>{' / '}{/if}{fmt(total)}
	</span>
{/snippet}

{#snippet layerList()}
	<div class="flex items-center justify-between gap-3">
		<p class="eyebrow">On the map</p>
		<button
			class="flex items-center gap-2 text-xs text-night-300 hover:text-night-100"
			onclick={toggleHideDone}
			aria-pressed={hideDone}
		>
			<span
				class="relative h-4 w-7 rounded-full transition {hideDone ? 'bg-gold-500' : 'bg-night-600'}"
			>
				<span
					class="absolute top-0.5 h-3 w-3 rounded-full bg-night-100 transition-all {hideDone
						? 'left-3.5'
						: 'left-0.5'}"
				></span>
			</span>
			Hide ticked
		</button>
	</div>

	<div class="mt-3 space-y-2">
		{#each layers as g (g.layer.key)}
			{@const ids = g.labels.map((l) => l.id)}
			{@const on = ids.filter((id) => shown.has(id)).length}
			{@const t = tally(ids, byLabel, done)}
			{@const open = expanded.has(g.layer.key)}
			<div class="well rounded-xl">
				<div class="flex items-center gap-2 px-2.5 py-2">
					<input
						type="checkbox"
						class="h-4 w-4 accent-[var(--color-gold-400)]"
						checked={on === ids.length}
						{@attach (n: HTMLInputElement) => {
							n.indeterminate = on > 0 && on < ids.length;
						}}
						onchange={(e) => setShown(ids, e.currentTarget.checked)}
						aria-label="Show {g.layer.name}"
					/>
					<button
						class="flex min-w-0 flex-1 items-center gap-2 text-left"
						onclick={() => (open ? expanded.delete(g.layer.key) : expanded.add(g.layer.key))}
						aria-expanded={open}
					>
						<span
							class="h-2.5 w-2.5 shrink-0 rounded-full"
							style="background: {RINGS[g.layer.key] ?? EXTRA_RING}"
						></span>
						<span class="min-w-0 flex-1 truncate text-sm font-semibold text-night-100"
							>{g.layer.name}</span
						>
						{@render count(t.done, t.total)}
						<Icon
							name="chevronDown"
							size={15}
							class="text-night-400 transition {open ? 'rotate-180' : ''}"
						/>
					</button>
				</div>
				{#if open}
					<ul class="border-t border-white/[0.05] px-1.5 py-1.5">
						{#each g.labels as l (l.id)}
							{@const lt = tally([l.id], byLabel, done)}
							{@const yours = have[String(l.id)]}
							<li>
								<label
									class="flex cursor-pointer items-center gap-2.5 rounded-lg px-1.5 py-1.5 hover:bg-white/[0.03]"
								>
									<input
										type="checkbox"
										class="h-3.5 w-3.5 accent-[var(--color-gold-400)]"
										checked={shown.has(l.id)}
										onchange={(e) => setShown([l.id], e.currentTarget.checked)}
									/>
									{#if l.icon}
										<img
											src={l.icon}
											alt=""
											class="h-6 w-6 object-contain"
											loading="lazy"
											referrerpolicy="no-referrer"
										/>
									{/if}
									<span class="min-w-0 flex-1">
										<span class="block truncate text-sm text-night-200"
											>{labelName(l, g.layer)}</span
										>
										{#if yours !== undefined}
											<span class="block text-[11px] text-night-400"
												>Battle Chronicle: {fmt(yours)}
												{g.layer.done.toLowerCase()}</span
											>
										{/if}
									</span>
									{@render count(lt.done, lt.total)}
								</label>
							</li>
						{/each}
					</ul>
				{/if}
			</div>
		{/each}
	</div>

	<div class="mt-5">
		<label class="label" for="map-search">Find something else</label>
		<div class="relative mt-1.5">
			<Icon
				name="search"
				size={16}
				class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-night-400"
			/>
			<input
				id="map-search"
				class="input py-2 pl-9"
				placeholder="e.g. Calla Lily, Seelie, Teleport"
				autocomplete="off"
				bind:value={search}
			/>
		</div>
		{#if results.length}
			<ul class="mt-2 space-y-0.5">
				{#each results as l (l.id)}
					<li>
						<button
							class="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left hover:bg-white/[0.04]"
							onclick={() => {
								setShown([l.id], !shown.has(l.id));
								search = '';
							}}
						>
							{#if l.icon}<img
									src={l.icon}
									alt=""
									class="h-6 w-6 object-contain"
									referrerpolicy="no-referrer"
								/>{/if}
							<span class="min-w-0 flex-1 truncate text-sm text-night-200">{l.name}</span>
							<span class="text-xs text-night-400">{labels.get(l.parent)?.name ?? ''}</span>
							<span class="text-xs text-night-400 tabular-nums">{fmt(l.count)}</span>
							{#if shown.has(l.id)}<Icon name="check" size={15} class="text-gold-300" />{/if}
						</button>
					</li>
				{/each}
			</ul>
		{:else if search.trim().length >= 2}
			<p class="mt-2 text-xs text-night-400">Nothing by that name on this map.</p>
		{/if}
		{#if extras.length}
			<div class="mt-3 flex flex-wrap gap-1.5">
				{#each extras as id (id)}
					{@const l = labels.get(id)!}
					<button
						class="flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] py-1 pr-2 pl-1.5 text-xs text-night-200 hover:border-white/20"
						onclick={() => setShown([id], false)}
						title="Hide {l.name}"
					>
						{#if l.icon}<img
								src={l.icon}
								alt=""
								class="h-4 w-4 object-contain"
								referrerpolicy="no-referrer"
							/>{/if}
						{l.name} · {fmt(l.count)}
						<Icon name="close" size={12} class="text-night-400" />
					</button>
				{/each}
			</div>
		{/if}
	</div>

	<div class="mt-6">
		<p class="eyebrow">Your exploration</p>
		{#if regions.length}
			<ul class="mt-2 space-y-2.5">
				{#each regions.filter((r) => !r.parent) as r (r.id)}
					{@const subs = regions.filter((x) => x.parent === r.id)}
					<li>
						<details class="group">
							<summary class="list-none">
								<div class="flex items-baseline justify-between gap-2 text-sm">
									<span class="text-night-200">{r.name}</span>
									<span class="text-xs text-night-400 tabular-nums">{r.explored}%</span>
								</div>
								<div class="mt-1 h-1.5 overflow-hidden rounded-full bg-night-700">
									<div
										class="h-full rounded-full {r.explored >= 100
											? 'bg-guaranteed'
											: 'bg-gold-400'}"
										style="width: {Math.min(100, r.explored)}%"
									></div>
								</div>
							</summary>
							<ul class="mt-2 space-y-1 pl-3 text-xs text-night-400">
								{#each [...subs.map( (s) => ({ name: s.name, explored: s.explored }) ), ...r.areas] as a, i (i)}
									<li class="flex justify-between gap-2">
										<span>{a.name}</span>
										<span class="tabular-nums {a.explored >= 100 ? 'text-guaranteed' : ''}"
											>{a.explored}%</span
										>
									</li>
								{/each}
							</ul>
						</details>
					</li>
				{/each}
			</ul>
			<p class="mt-2 text-[11px] text-night-400">
				From your Battle Chronicle. Tap a region for its areas.
			</p>
		{:else if account?.progress_error}
			<p class="mt-2 text-sm text-night-300">{account.progress_error}</p>
		{:else if account && !account.linked}
			<p class="mt-2 text-sm text-night-300">
				<a href="/link" class="text-gold-300 hover:underline">Link your HoYoverse account</a> to see how
				much of each region you've explored and how many chests you've opened.
			</p>
		{:else}
			<p class="mt-2 text-sm text-night-400">Your exploration appears after the next sync.</p>
		{/if}
	</div>

	<p class="mt-6 text-[11px] leading-relaxed text-night-400">
		Map, spots and icons: the
		<a
			href={catalog?.source}
			target="_blank"
			rel="noopener noreferrer"
			class="text-night-300 underline">HoYoLAB Interactive Map</a
		>
		by HoYoverse. HoYoverse doesn't share which chests you've opened, so ticks are your own and stay with
		this account.
	</p>
{/snippet}

<div class="relative mt-5 lg:grid lg:grid-cols-[19rem_1fr] lg:gap-5">
	<aside
		class="panel absolute inset-x-2 top-2 bottom-2 z-20 overflow-y-auto p-4 {panelOpen
			? 'block'
			: 'hidden'} lg:static lg:block lg:h-[calc(100vh-11.5rem)] lg:min-h-[34rem]"
		aria-label="Map layers"
	>
		<div class="mb-3 flex justify-end lg:hidden">
			<button class="btn btn-ghost py-1.5" onclick={() => (panelOpen = false)}>
				<Icon name="close" size={16} /> Close
			</button>
		</div>
		{#if catalog}
			{@render layerList()}
		{:else}
			<div class="space-y-2">
				<div class="skeleton h-10"></div>
				<div class="skeleton h-10"></div>
				<div class="skeleton h-10"></div>
			</div>
		{/if}
	</aside>

	<div
		class="teyvat relative h-[calc(100svh-21rem)] min-h-[22rem] overflow-hidden rounded-[var(--radius-card)] border border-white/[0.07] lg:h-[calc(100vh-11.5rem)] lg:min-h-[34rem]"
	>
		<div bind:this={el} class="absolute inset-0 z-0"></div>

		{#if !panelOpen}
			<button
				class="absolute top-3 left-3 z-10 flex items-center gap-2 rounded-xl border border-white/10 bg-night-900/90 px-3 py-2 text-sm font-semibold text-night-100 shadow-lg lg:hidden"
				onclick={() => (panelOpen = true)}
			>
				<Icon name="layers" size={17} class="text-gold-300" /> Layers
			</button>
		{/if}

		{#if loading}
			<div class="absolute inset-0 z-10 grid place-items-center bg-night-900/60">
				<p class="flex items-center gap-2 text-sm text-night-300">
					<Icon name="map" size={18} class="animate-pulse text-gold-300" /> Unfolding the map…
				</p>
			</div>
		{:else if error}
			<div class="absolute inset-0 z-10 grid place-items-center bg-night-900/80 p-6 text-center">
				<div>
					<p class="text-night-100">{error}</p>
					<a
						href={catalog?.source ?? 'https://act.hoyolab.com/ys/app/interactive-map/index.html'}
						target="_blank"
						rel="noopener noreferrer"
						class="btn btn-ghost mt-4">Open HoYoLAB's map</a
					>
				</div>
			</div>
		{/if}

		{#if selected && info}
			<div
				class="panel rise absolute right-3 bottom-3 left-3 z-10 max-h-[70%] overflow-y-auto p-4 sm:right-auto sm:w-[22rem]"
				role="dialog"
				aria-label="Spot details"
			>
				<div class="flex items-start gap-3">
					{#if selected.icon}
						<img
							src={selected.icon}
							alt=""
							class="h-9 w-9 shrink-0 object-contain"
							referrerpolicy="no-referrer"
						/>
					{/if}
					<div class="min-w-0 flex-1">
						<p class="font-display text-base font-semibold text-night-100">
							{selectedLabel ? spotTitle(selectedLabel, selectedLayer) : 'Spot'}
						</p>
						{#if selected.floor}
							<p class="text-xs text-night-400">
								Underground · {spots?.floors[String(selected.floor)] ?? 'lower level'}
							</p>
						{/if}
					</div>
					<button
						class="-mt-1 -mr-1 rounded-lg p-1.5 text-night-400 hover:bg-white/[0.05] hover:text-night-100"
						onclick={() => (selected = null)}
						aria-label="Close"
					>
						<Icon name="close" size={16} />
					</button>
				</div>

				{#if note === null}
					<div class="skeleton mt-3 h-4 w-2/3"></div>
				{:else}
					{#if note.note}<p class="mt-3 text-sm text-night-200">{note.note}</p>{/if}
					{#if note.image}
						<img
							src={note.image}
							alt="Where to find it"
							class="mt-3 max-h-48 w-full rounded-lg object-cover"
							loading="lazy"
							referrerpolicy="no-referrer"
						/>
					{/if}
				{/if}

				<div class="mt-4 flex flex-wrap items-center gap-2">
					<button
						class="btn {selected.done ? 'btn-ghost' : 'btn-gold'} py-2"
						onclick={toggleDone}
						disabled={saving}
						aria-pressed={selected.done}
					>
						<Icon name="check" size={16} />
						{selected.done
							? `${selectedLayer?.done ?? 'Done'} · undo`
							: `Mark ${(selectedLayer?.done ?? 'done').toLowerCase()}`}
					</button>
					<a
						href={catalog ? hoyolabLink(catalog.source, info.id, selected) : '#'}
						target="_blank"
						rel="noopener noreferrer"
						class="btn btn-ghost py-2">HoYoLAB <span aria-hidden="true">↗</span></a
					>
				</div>
				{#if markError}<p class="mt-2 text-xs text-lost">{markError}</p>{/if}
			</div>
		{/if}
	</div>
</div>

<style>
	.teyvat :global(.leaflet-container) {
		background: #1b2130;
		font-family: inherit;
	}
	.teyvat :global(.leaflet-bar) {
		border: 1px solid rgb(255 255 255 / 0.1);
		box-shadow: 0 8px 24px -12px rgb(0 0 0 / 0.8);
	}
	.teyvat :global(.leaflet-bar a) {
		background: rgb(16 19 28 / 0.92);
		color: var(--color-night-100);
		border-bottom-color: rgb(255 255 255 / 0.08);
	}
	.teyvat :global(.leaflet-bar a:hover) {
		background: var(--color-night-700);
	}
	.teyvat :global(.leaflet-bar a.leaflet-disabled) {
		background: rgb(16 19 28 / 0.85);
		color: var(--color-night-400);
		opacity: 0.6;
	}
</style>
