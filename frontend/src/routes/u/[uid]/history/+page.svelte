<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import { outcomeLabel, outcomeTone } from '$lib/format';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import type { TrackId, WishRow } from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	const PAGE = 50;

	let track = $state<TrackId | ''>((page.url.searchParams.get('track') as TrackId) ?? '');
	let minRank = $state(4);
	let q = $state('');
	let rows = $state<WishRow[]>([]);
	let total = $state(0);
	let loading = $state(true);
	let error = $state<string | null>(null);

	const tracks: { id: TrackId | ''; label: string }[] = [
		{ id: '', label: 'All banners' },
		{ id: 'character', label: 'Character Event' },
		{ id: 'weapon', label: 'Weapon Event' },
		{ id: 'chronicled', label: 'Chronicled' },
		{ id: 'standard', label: 'Standard' },
		{ id: 'beginner', label: "Beginners'" }
	];
	const trackShort: Record<TrackId, string> = {
		character: 'Character',
		weapon: 'Weapon',
		chronicled: 'Chronicled',
		standard: 'Standard',
		beginner: "Beginners'"
	};

	let latest = 0; // only the newest request's answer counts

	async function load(reset: boolean) {
		const mine = ++latest;
		loading = true;
		error = null;
		try {
			const res = await api.wishes(uid, {
				track,
				min_rank: minRank,
				q: q.trim() || undefined,
				limit: PAGE,
				offset: reset ? 0 : rows.length
			});
			if (mine !== latest) return;
			rows = reset ? res.items : [...rows, ...res.items];
			total = res.total;
		} catch (e) {
			if (mine === latest) error = e instanceof ApiError ? e.message : 'Could not load wishes.';
		} finally {
			if (mine === latest) loading = false;
		}
	}

	// Reload whenever a filter changes (search is debounced).
	let debounce: ReturnType<typeof setTimeout>;
	$effect(() => {
		void [uid, track, minRank, q];
		clearTimeout(debounce);
		debounce = setTimeout(() => load(true), 200);
		return () => clearTimeout(debounce);
	});

	const rankStyle: Record<number, string> = {
		5: 'bg-linear-to-r from-r5/20 to-transparent',
		4: 'bg-linear-to-r from-r4/15 to-transparent',
		3: ''
	};
	const toneText = {
		good: 'text-won',
		bad: 'text-lost',
		sure: 'text-guaranteed',
		neutral: 'text-night-300'
	};
</script>

<svelte:head><title>Wish history · Paimon's Planner</title></svelte:head>

<h1 class="page-title">Wish history</h1>
<p class="mt-1 text-sm text-night-400">Newest first. Pity is the pull count for that rarity.</p>

<div class="panel mt-6 flex flex-wrap items-end gap-3 p-4">
	<label class="min-w-44 flex-1">
		<span class="label">Banner</span>
		<select class="input" bind:value={track}>
			{#each tracks as t (t.id)}<option value={t.id}>{t.label}</option>{/each}
		</select>
	</label>
	<div>
		<span class="label">Rarity</span>
		<div class="inline-flex rounded-xl border border-white/10 bg-night-950/60 p-1">
			{#each [[5, '5★'], [4, '4★+'], [3, 'All']] as [value, label] (value)}
				<button
					class="rounded-lg px-3 py-1.5 text-sm {minRank === value
						? 'bg-gold-400/20 text-gold-200'
						: 'text-night-300'}"
					onclick={() => (minRank = value as number)}>{label}</button
				>
			{/each}
		</div>
	</div>
	<label class="min-w-44 flex-1">
		<span class="label">Search</span>
		<input class="input" placeholder="Character or weapon" bind:value={q} />
	</label>
</div>

{#if error}
	<div class="panel mt-4 p-4 text-sm text-lost">{error}</div>
{/if}

<div class="panel mt-4 overflow-hidden">
	<div class="flex items-center justify-between px-5 py-3 text-xs text-night-400">
		<span>{total.toLocaleString()} {total === 1 ? 'wish' : 'wishes'}</span>
	</div>
	<ul class="divide-y divide-night-700/60">
		{#each rows as w (w.id)}
			{@const tone = outcomeTone(w.outcome)}
			<li class="flex items-center gap-3 px-4 py-2.5 sm:px-5 {rankStyle[w.rank]}">
				<ItemIcon name={w.name} icon={w.icon} rarity={w.rank} size={40} />
				<div class="min-w-0 flex-1">
					<p
						class="truncate font-medium {w.rank === 5
							? 'text-r5'
							: w.rank === 4
								? 'text-r4'
								: 'text-night-200'}"
					>
						{w.name}
					</p>
					<p class="truncate text-xs text-night-400">
						{'★'.repeat(w.rank)} · {trackShort[w.track]} · {w.time}
					</p>
				</div>
				{#if w.outcome && w.outcome !== 'none'}
					<span class="hidden text-xs sm:block {toneText[tone]}"
						>{outcomeLabel(w.outcome, w.track)}</span
					>
				{/if}
				{#if w.pity !== null}
					<span
						class="w-12 shrink-0 text-right font-display text-lg tabular-nums {w.rank === 5
							? 'text-gold-200'
							: 'text-night-300'}">{w.pity}</span
					>
				{:else}
					<span class="w-12 shrink-0"></span>
				{/if}
			</li>
		{:else}
			{#if !loading}
				<li class="px-5 py-10 text-center text-sm text-night-400">
					No wishes match these filters.
				</li>
			{/if}
		{/each}
	</ul>
	{#if rows.length < total}
		<div class="border-t border-night-700/60 p-4 text-center">
			<button class="btn btn-ghost" disabled={loading} onclick={() => load(false)}>
				{loading ? 'Loading…' : `Show more (${total - rows.length} left)`}
			</button>
		</div>
	{/if}
</div>
