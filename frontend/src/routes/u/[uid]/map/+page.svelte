<script lang="ts">
	import { page } from '$app/state';
	import { onDestroy, onMount } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { api, ApiError } from '$lib/api';
	import Icon from '$lib/components/Icon.svelte';
	import {
		decodeSpots,
		doneBecause,
		hoyolabLink,
		labelName,
		spotTitle,
		tally,
		type DoneRules,
		type Spot
	} from '$lib/map';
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
	// "Tick all on screen" only when zoomed in on an area, and never for hundreds at once.
	const BULK_ZOOM = -1.5;
	const BULK_MAX = 150;

	interface Prefs {
		map?: number;
		shown?: Record<string, number[]>;
		leftOnly?: boolean;
		hideDone?: boolean; // the toggle's old name
		collapsed?: boolean;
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
	let leftOnly = $state(prefs.leftOnly ?? prefs.hideDone ?? true);
	let collapsed = $state(prefs.collapsed ?? false);
	let sheetOpen = $state(false);
	let selected = $state<DrawnSpot | null>(null);
	let note = $state<{ note: string; image: string } | null>(null);
	let noteFor = $state<number | null>(null);
	let saving = $state(false);
	let markError = $state<string | null>(null);
	let search = $state('');
	const expanded = new SvelteSet<string>(['shrines']);
	let onScreen = $state<DrawnSpot[]>([]);
	let zoom = $state(-4);
	let bulkAsk = $state(false);
	let undo = $state<{ ids: number[]; mapId: number } | null>(null);
	let bulkError = $state<string | null>(null);
	let undoTimer: ReturnType<typeof setTimeout> | undefined;
	let el: HTMLDivElement;
	let panelEl = $state<HTMLElement | null>(null);
	let chipsEl = $state<HTMLElement | null>(null);
	let view: TeyvatMap | null = null;
	let destroyed = false;

	const byLabel = $derived(
		spots ? decodeSpots(spots.points, spots.stride) : new Map<number, Spot[]>()
	);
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
	const rules = $derived<DoneRules>({
		mapId: info?.id ?? 0,
		ticked: done,
		exploredMap: account?.left.map ?? 0,
		exploredAreas: new Set(account?.left.areas ?? []),
		allFound: new Set(account?.left.all_found ?? [])
	});
	const isDone = (s: Spot) => doneBecause(s, layerOf.get(s.label), rules) !== null;

	// What the canvas draws: search finds first, then the quick layers bottom-up, so shrines
	// end up on top.
	const drawList = $derived.by(() => {
		const order = [...extras];
		for (const g of [...layers].reverse()) order.push(...g.labels.map((l) => l.id));
		const out: DrawnSpot[] = [];
		for (const id of order) {
			if (!shown.has(id)) continue;
			const label = labels.get(id);
			const layer = layerOf.get(id);
			const ring = RINGS[layer?.key ?? ''] ?? EXTRA_RING;
			const big = layer?.key === 'shrines';
			for (const s of byLabel.get(id) ?? []) {
				const finished = doneBecause(s, layer, rules) !== null;
				if (finished && leftOnly && selected?.id !== s.id) continue;
				out.push({ ...s, icon: label?.icon ?? '', ring, done: finished, big });
			}
		}
		return out;
	});
	const leftTotal = $derived(drawList.filter((s) => !s.done).length);

	$effect(() => {
		// Read both first: while the map is still loading, `view?.` would skip them and the
		// effect would never run again.
		const list = drawList;
		const pick = selected?.id ?? null;
		view?.setSpots(list, pick);
		onScreen = view?.onScreen(covered()) ?? [];
	});

	// What floats over the map (the desktop panel, the phone's chips) hides spots beneath it:
	// those don't count as "on screen".
	function covered() {
		const box = el?.getBoundingClientRect();
		const visible = (n: HTMLElement | null) => n && n.offsetParent !== null;
		return {
			left: box && visible(panelEl) ? panelEl!.getBoundingClientRect().right - box.left : 0,
			top: box && visible(chipsEl) ? chipsEl!.getBoundingClientRect().bottom - box.top : 0
		};
	}

	// Spots on screen that aren't ticked yet ("Tick all on screen").
	const bulk = $derived(onScreen.filter((s) => !done.has(s.id)));
	const bulkByLayer = $derived.by(() => {
		const out = new Map<string, number>();
		for (const s of bulk) {
			const name = layerOf.get(s.label)?.name ?? labels.get(s.label)?.name ?? 'Other';
			out.set(name, (out.get(name) ?? 0) + 1);
		}
		return [...out];
	});
	const canBulk = $derived(
		!selected && zoom >= BULK_ZOOM && bulk.length > 0 && bulk.length <= BULK_MAX
	);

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

	function toggleLeftOnly() {
		leftOnly = !leftOnly;
		prefs.leftOnly = leftOnly;
		savePrefs();
	}

	function setCollapsed(value: boolean) {
		collapsed = value;
		prefs.collapsed = value;
		savePrefs();
	}

	// A link can open the map at a spot: …/map#at=x,y,zoom (map coordinates, as HoYoLAB's).
	function linkedView(): MapView | null {
		const m = /#at=(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/.exec(location.hash);
		return m ? { x: Number(m[1]), y: Number(m[2]), zoom: Number(m[3]) } : null;
	}

	async function openMap(next: MapInfo, at: MapView | null = null) {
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
			view = mod.createMap(el, next, at ?? prefs.views?.[next.id] ?? null, {
				pick,
				moved: (v) => {
					zoom = v.zoom;
					onScreen = view?.onScreen(covered()) ?? [];
					prefs.views = { ...(prefs.views ?? {}), [next.id]: v };
					savePrefs();
				}
			});
			zoom = view.view().zoom;
			view.setSpots(drawList, null);
			onScreen = view.onScreen(covered());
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
		bulkAsk = false;
		sheetOpen = false;
		if (!spot || !info) return;
		if (noteFor === spot.id) return;
		note = null;
		noteFor = spot.id;
		api
			.mapSpotNote(info.id, spot.id)
			.then((n) => {
				if (noteFor === spot.id) note = n;
			})
			.catch(() => {
				if (noteFor === spot.id) note = { note: '', image: '' };
			});
	}

	async function mark(mapId: number, ids: number[], value: boolean) {
		for (const id of ids) {
			if (value) done.add(id);
			else done.delete(id);
		}
		try {
			const r = await api.markSpots(uid, mapId, ids, value);
			if (account) account.done = r.done;
		} catch (e) {
			for (const id of ids) {
				if (value) done.delete(id);
				else done.add(id);
			}
			throw e;
		}
	}

	async function toggleDone() {
		if (!selected || !info || saving) return;
		const id = selected.id;
		const was = done.has(id);
		saving = true;
		markError = null;
		try {
			await mark(info.id, [id], !was);
			if (selected?.id === id) selected = { ...selected, done: !was };
		} catch (e) {
			markError = e instanceof ApiError ? e.message : 'Could not save that. Try again.';
		} finally {
			saving = false;
		}
	}

	async function tickAllOnScreen() {
		if (!info) return;
		const ids = bulk.map((s) => s.id);
		bulkAsk = false;
		try {
			await mark(info.id, ids, true);
			undo = { ids, mapId: info.id };
			clearTimeout(undoTimer);
			undoTimer = setTimeout(() => (undo = null), 8000);
		} catch (e) {
			bulkError = e instanceof ApiError ? e.message : 'Could not save that. Try again.';
			setTimeout(() => (bulkError = null), 8000);
		}
	}

	async function undoTick() {
		if (!undo) return;
		const { ids, mapId } = undo;
		undo = null;
		clearTimeout(undoTimer);
		await mark(mapId, ids, false).catch(() => {});
	}

	function onKey(e: KeyboardEvent) {
		if (e.key !== 'Escape') return;
		if (bulkAsk) bulkAsk = false;
		else if (selected) selected = null;
		else sheetOpen = false;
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
			if (first) await openMap(first, linkedView());
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not load the map.';
			loading = false;
		}
	});

	onDestroy(() => {
		destroyed = true;
		clearTimeout(undoTimer);
		view?.destroy();
	});

	const selectedLabel = $derived(selected ? labels.get(selected.label) : undefined);
	const selectedLayer = $derived(selected ? layerOf.get(selected.label) : undefined);
	const regions = $derived(account?.progress?.regions ?? []);
	const explainLeft = $derived.by(() => {
		if (!account?.linked)
			return 'Hides what you ticked. Link your HoYoverse account and regions you have fully explored hide themselves too.';
		const names = account.left.names;
		const parts = ['what you ticked'];
		if (names.length) parts.push(`${names.join(', ')} (100% explored)`);
		if (account.left.all_found.length) parts.push('oculi you have all found');
		return `Hides ${parts.join(', ')}.${names.length ? '' : ' Regions you finish exploring hide themselves too.'}`;
	});
	const fmt = (n: number) => n.toLocaleString();
</script>

<svelte:head><title>Map · Paimon's Planner</title></svelte:head>
<svelte:window onkeydown={onKey} />

{#snippet count(left: number, total: number)}
	<span class="shrink-0 text-xs whitespace-nowrap text-night-400 tabular-nums">
		{#if leftOnly && left < total}<span class="text-night-100">{fmt(left)}</span
			>{' left'}{:else}{fmt(total)}{/if}
	</span>
{/snippet}

{#snippet toggle(on: boolean, label: string, onclick: () => void)}
	<button
		class="flex items-center gap-2.5 text-left text-sm font-medium text-night-100"
		{onclick}
		aria-pressed={on}
	>
		<span
			class="relative h-5 w-9 shrink-0 rounded-full transition {on
				? 'bg-gold-500'
				: 'bg-night-600'}"
		>
			<span
				class="absolute top-0.5 h-4 w-4 rounded-full bg-night-100 transition-all {on
					? 'left-[1.125rem]'
					: 'left-0.5'}"
			></span>
		</span>
		{label}
	</button>
{/snippet}

{#snippet mapPicker()}
	{#if catalog && catalog.maps.length > 1}
		<label class="min-w-0 flex-1">
			<span class="sr-only">Map</span>
			<select
				class="input py-1.5 text-sm"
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
{/snippet}

{#snippet controls(where: string)}
	<div class="rounded-xl border border-trim/15 bg-night-950/30 p-3">
		{@render toggle(leftOnly, "Only what's left", toggleLeftOnly)}
		<p class="mt-1.5 text-xs leading-relaxed text-night-400">{explainLeft}</p>
	</div>

	<div class="mt-4 space-y-1.5">
		{#each layers as g (g.layer.key)}
			{@const ids = g.labels.map((l) => l.id)}
			{@const on = ids.filter((id) => shown.has(id)).length}
			{@const t = tally(ids, byLabel, isDone)}
			{@const open = expanded.has(g.layer.key)}
			<div class="rounded-xl {open ? 'bg-night-950/30' : ''}">
				<div class="flex items-center gap-2 px-2 py-1.5">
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
						class="flex min-w-0 flex-1 items-center gap-2 py-0.5 text-left"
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
						{@render count(t.left, t.total)}
						<Icon
							name="chevronDown"
							size={15}
							class="text-night-400 transition {open ? 'rotate-180' : ''}"
						/>
					</button>
				</div>
				{#if open}
					<ul class="px-1.5 pb-1.5">
						{#each g.labels as l (l.id)}
							{@const lt = tally([l.id], byLabel, isDone)}
							{@const yours = have[String(l.id)]}
							{@const complete = rules.allFound.has(l.id)}
							<li>
								<label
									class="flex cursor-pointer items-center gap-2.5 rounded-lg px-1.5 py-1 hover:bg-white/[0.04]"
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
										{#if complete}
											<span class="block text-[11px] text-guaranteed">All found</span>
										{:else if yours !== undefined}
											<span class="block text-[11px] text-night-400"
												>Battle Chronicle: {fmt(yours)}
												{g.layer.done.toLowerCase()}</span
											>
										{/if}
									</span>
									{@render count(lt.left, lt.total)}
								</label>
							</li>
						{/each}
					</ul>
				{/if}
			</div>
		{/each}
	</div>

	<div class="mt-4">
		<div class="relative">
			<Icon
				name="search"
				size={16}
				class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-night-400"
			/>
			<input
				id="map-search-{where}"
				class="input py-2 pl-9 text-sm"
				placeholder="Find more: Calla Lily, Seelie…"
				aria-label="Find more on the map"
				autocomplete="off"
				bind:value={search}
			/>
		</div>
		{#if results.length}
			<ul class="mt-1.5 space-y-0.5">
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
							{#if shown.has(l.id)}<Icon name="check" size={15} class="text-gold-300" />{/if}
						</button>
					</li>
				{/each}
			</ul>
		{:else if search.trim().length >= 2}
			<p class="mt-2 text-xs text-night-400">Nothing by that name on this map.</p>
		{/if}
		{#if extras.length}
			<div class="mt-2 flex flex-wrap gap-1.5">
				{#each extras as id (id)}
					{@const l = labels.get(id)!}
					<button
						class="flex items-center gap-1.5 rounded-full border border-trim/15 bg-night-950/35 py-1 pr-2 pl-1.5 text-xs text-night-200 hover:border-trim/55"
						onclick={() => setShown([id], false)}
						title="Hide {l.name}"
					>
						{#if l.icon}<img
								src={l.icon}
								alt=""
								class="h-4 w-4 object-contain"
								referrerpolicy="no-referrer"
							/>{/if}
						{l.name}
						<Icon name="close" size={12} class="text-night-400" />
					</button>
				{/each}
			</div>
		{/if}
	</div>

	<details class="group mt-4 rounded-xl border border-trim/15 px-3 py-2.5">
		<summary
			class="flex list-none items-center justify-between text-sm font-semibold text-night-100"
		>
			Your exploration
			<Icon name="chevronDown" size={15} class="text-night-400 transition group-open:rotate-180" />
		</summary>
		{#if regions.length}
			<ul class="mt-3 space-y-2.5">
				{#each regions.filter((r) => !r.parent) as r (r.id)}
					{@const subs = regions.filter((x) => x.parent === r.id)}
					<li>
						<details>
							<summary class="list-none">
								<div class="flex items-baseline justify-between gap-2 text-sm">
									<span class="text-night-200">{r.name}</span>
									<span
										class="text-xs tabular-nums {r.explored >= 100
											? 'text-guaranteed'
											: 'text-night-400'}">{r.explored}%</span
									>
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
			<p class="mt-2.5 text-[11px] text-night-400">
				From your Battle Chronicle. Tap a region for its areas.
			</p>
		{:else if account?.progress_error}
			<p class="mt-2 text-sm text-night-300">{account.progress_error}</p>
		{:else if account && !account.linked}
			<p class="mt-2 text-sm text-night-300">
				<a href="/link" class="text-gold-300 hover:underline">Link your HoYoverse account</a> to see how
				much of each region you've explored.
			</p>
		{:else}
			<p class="mt-2 text-sm text-night-400">Your exploration appears after the next sync.</p>
		{/if}
	</details>

	<p class="mt-4 text-[11px] leading-relaxed text-night-400">
		Map, spots and icons: the
		<a
			href={catalog?.source}
			target="_blank"
			rel="noopener noreferrer"
			class="text-night-300 underline">HoYoLAB Interactive Map</a
		>
		by HoYoverse. HoYoverse doesn't tell apps which chest you opened, so your ticks fill that in.
	</p>
{/snippet}

<div class="teyvat relative min-h-0 flex-1 overflow-hidden">
	<div bind:this={el} class="absolute inset-0 z-0"></div>

	<!-- Desktop: a floating panel over the map, folded away with one click. -->
	{#if !collapsed}
		<aside
			bind:this={panelEl}
			class="panel absolute top-4 bottom-4 left-4 z-20 hidden w-[21rem] flex-col overflow-hidden bg-night-850/95 lg:flex"
			aria-label="Map layers"
		>
			<div class="flex items-center gap-2 border-b border-trim/15 px-4 py-3">
				<h1 class="mr-1 text-lg">Map</h1>
				{@render mapPicker()}
				<button
					class="ml-auto rounded-lg p-1.5 text-night-400 hover:bg-white/[0.05] hover:text-night-100"
					onclick={() => setCollapsed(true)}
					aria-label="Fold the panel away"
					title="Fold away"
				>
					<Icon name="chevronRight" size={18} class="rotate-180" />
				</button>
			</div>
			<div class="min-h-0 flex-1 overflow-y-auto px-4 py-3">
				{#if catalog}
					{@render controls('side')}
				{:else}
					<div class="space-y-2">
						<div class="skeleton h-10"></div>
						<div class="skeleton h-10"></div>
					</div>
				{/if}
			</div>
		</aside>
	{:else}
		<button
			class="absolute top-4 left-4 z-20 hidden items-center gap-2.5 rounded-xl border border-trim/45 bg-night-850/95 px-3.5 py-2 text-sm font-semibold text-night-100 shadow-lg backdrop-blur lg:flex"
			onclick={() => setCollapsed(false)}
		>
			<Icon name="layers" size={17} class="text-gold-300" />
			Map{#if info}<span class="font-normal text-night-400">· {info.name}</span>{/if}
			{#if leftOnly}<span class="font-normal text-night-300">· {fmt(leftTotal)} left</span>{/if}
		</button>
	{/if}

	<!-- Phones: quick toggles along the top; everything else in a sheet. -->
	<div
		bind:this={chipsEl}
		class="no-scrollbar absolute inset-x-0 top-0 z-10 flex gap-2 overflow-x-auto px-3 pt-3 pb-2 lg:hidden"
	>
		<button
			class="flex shrink-0 items-center gap-1.5 rounded-full border border-trim/45 bg-night-850/95 px-3 py-1.5 text-sm font-semibold text-night-100 shadow-lg"
			onclick={() => (sheetOpen = true)}
		>
			<Icon name="layers" size={16} class="text-gold-300" /> Layers
		</button>
		<button
			class="flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm shadow-lg {leftOnly
				? 'border-paper bg-paper font-bold text-paper-ink'
				: 'border-trim/45 bg-night-850/95 text-night-300'}"
			onclick={toggleLeftOnly}
			aria-pressed={leftOnly}
		>
			{#if leftOnly}<Icon name="check" size={14} />{/if} Only what's left
		</button>
		{#each layers as g (g.layer.key)}
			{@const ids = g.labels.map((l) => l.id)}
			{@const on = ids.some((id) => shown.has(id))}
			<button
				class="flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm shadow-lg {on
					? 'border-trim/40 bg-night-800/95 text-night-100'
					: 'border-trim/40 bg-night-850/90 text-night-400'}"
				onclick={() => setShown(ids, !on)}
				aria-pressed={on}
			>
				<span
					class="h-2 w-2 rounded-full {on ? '' : 'opacity-40'}"
					style="background: {RINGS[g.layer.key] ?? EXTRA_RING}"
				></span>
				{g.layer.name}
			</button>
		{/each}
	</div>

	{#if sheetOpen}
		<button
			class="absolute inset-0 z-30 bg-black/50 lg:hidden"
			aria-label="Close layers"
			onclick={() => (sheetOpen = false)}
		></button>
		<div
			class="rise absolute inset-x-0 bottom-0 z-40 flex max-h-[85%] flex-col rounded-t-2xl border-t border-trim/50 bg-night-850 shadow-2xl lg:hidden"
			role="dialog"
			aria-label="Map layers"
		>
			<div class="flex items-center gap-2 border-b border-trim/15 px-4 py-3">
				<h1 class="mr-1 text-lg">Map</h1>
				{@render mapPicker()}
				<button
					class="ml-auto rounded-lg p-1.5 text-night-400 hover:text-night-100"
					onclick={() => (sheetOpen = false)}
					aria-label="Close"
				>
					<Icon name="close" size={18} />
				</button>
			</div>
			<div class="min-h-0 flex-1 overflow-y-auto px-4 py-3 pb-6">
				{#if catalog}{@render controls('sheet')}{/if}
			</div>
		</div>
	{/if}

	{#if loading}
		<div class="absolute inset-0 z-10 grid place-items-center bg-night-900/60">
			<p class="flex items-center gap-2 text-sm text-night-300">
				<Icon name="map" size={18} class="animate-pulse text-gold-300" /> Unfolding the map…
			</p>
		</div>
	{:else if error && !spots}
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

	<!-- Tick everything on screen (an area you know you've cleared), with undo. -->
	{#if canBulk && !undo}
		<div class="absolute bottom-4 left-1/2 z-10 -translate-x-1/2 lg:bottom-6">
			{#if bulkAsk}
				<div
					class="panel rise w-[min(20rem,calc(100vw-2rem))] p-4"
					role="dialog"
					aria-label="Tick all"
				>
					<p class="text-sm font-semibold text-night-100">
						Tick the {fmt(bulk.length)} spot{bulk.length === 1 ? '' : 's'} on screen as done?
					</p>
					<p class="mt-1 text-xs text-night-400">
						{bulkByLayer.map(([name, n]) => `${name} ${n}`).join(' · ')}
					</p>
					<div class="mt-3 flex gap-2">
						<button class="btn btn-gold py-1.5" onclick={tickAllOnScreen}>Tick them</button>
						<button class="btn btn-ghost py-1.5" onclick={() => (bulkAsk = false)}>Cancel</button>
					</div>
				</div>
			{:else}
				<button
					class="flex items-center gap-2 rounded-full border border-trim/45 bg-night-850/95 px-4 py-2 text-sm font-medium whitespace-nowrap text-night-100 shadow-lg backdrop-blur hover:border-gold-400/40"
					onclick={() => (bulkAsk = true)}
				>
					<Icon name="check" size={16} class="text-guaranteed" />
					Tick all {fmt(bulk.length)} on screen
				</button>
			{/if}
		</div>
	{/if}
	{#if bulkError}
		<p
			class="rise absolute bottom-20 left-1/2 z-10 w-max max-w-[calc(100vw-2rem)] -translate-x-1/2 rounded-2xl border border-trim/45 bg-night-850/95 px-4 py-2 text-sm text-lost shadow-lg"
			role="alert"
		>
			{bulkError}
		</p>
	{/if}
	{#if undo}
		<div
			class="rise absolute bottom-4 left-1/2 z-10 flex -translate-x-1/2 items-center gap-3 rounded-full border border-trim/45 bg-night-850/95 py-2 pr-2 pl-4 text-sm whitespace-nowrap text-night-100 shadow-lg lg:bottom-6"
		>
			{fmt(undo.ids.length)} ticked
			<button
				class="rounded-full bg-white/10 px-3 py-1 font-semibold hover:bg-white/15"
				onclick={undoTick}>Undo</button
			>
		</div>
	{/if}

	{#if selected && info}
		<div
			class="panel rise absolute right-2 bottom-2 left-2 z-20 max-h-[70%] overflow-y-auto p-4 sm:right-auto sm:left-4 sm:w-[22rem] lg:top-4 lg:right-4 lg:bottom-auto lg:left-auto"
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

			{#if !done.has(selected.id) && selected.done}
				<p class="mt-3 text-xs text-guaranteed">
					Your Battle Chronicle shows this as done ({doneBecause(selected, selectedLayer, rules) ===
					'all_found'
						? 'you found them all'
						: 'its region is 100% explored'}).
				</p>
			{/if}

			<div class="mt-4 flex flex-wrap items-center gap-2">
				<button
					class="btn {done.has(selected.id) ? 'btn-ghost' : 'btn-gold'} py-2"
					onclick={toggleDone}
					disabled={saving}
					aria-pressed={done.has(selected.id)}
				>
					<Icon name="check" size={16} />
					{done.has(selected.id)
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

<style>
	.teyvat :global(.leaflet-container) {
		background: #171c36;
		font-family: inherit;
	}
	/* Leaflet's fix for hairline gaps between tiles in Chromium, which only covers <img>
	   tiles; ours are canvases, and a gap would show the sea through the land. Each zoom
	   level is its own stacking context, so tiles blend only with each other. */
	.teyvat :global(canvas.leaflet-tile) {
		mix-blend-mode: plus-lighter;
	}
	.teyvat :global(.leaflet-bar) {
		border: 1px solid rgb(211 188 142 / 0.45);
		box-shadow: 0 8px 24px -12px rgb(0 0 0 / 0.8);
	}
	.teyvat :global(.leaflet-bar a) {
		background: rgb(23 28 54 / 0.95);
		color: var(--color-night-100);
		border-bottom-color: rgb(211 188 142 / 0.2);
	}
	.teyvat :global(.leaflet-bar a:hover) {
		background: var(--color-night-700);
	}
	.teyvat :global(.leaflet-bar a.leaflet-disabled) {
		background: rgb(23 28 54 / 0.85);
		color: var(--color-night-400);
		opacity: 0.6;
	}
	/* Phones zoom with two fingers; the buttons would sit under the spot card. */
	@media (max-width: 1023px) {
		.teyvat :global(.leaflet-control-zoom) {
			display: none;
		}
	}
	.no-scrollbar {
		scrollbar-width: none;
	}
	.no-scrollbar::-webkit-scrollbar {
		display: none;
	}
</style>
