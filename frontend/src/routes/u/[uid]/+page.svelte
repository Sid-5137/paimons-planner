<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError, waitForRun } from '$lib/api';
	import { luckPhrase, pct, timeAgo } from '$lib/format';
	import { session } from '$lib/session.svelte';
	import TrackCard from '$lib/components/TrackCard.svelte';
	import TodayCard from '$lib/components/TodayCard.svelte';
	import ResinPlan from '$lib/components/ResinPlan.svelte';
	import Icon from '$lib/components/Icon.svelte';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import type {
		BalanceView,
		CurrentTeam,
		FarmingPlan,
		LiveStatus,
		Overview,
		TrackView
	} from '$lib/types';

	const uid = $derived(page.params.uid ?? '');
	let data = $state<Overview | null>(null);
	let error = $state<string | null>(null);
	/** Something that went wrong while the dashboard itself is fine. */
	let notice = $state<string | null>(null);
	let live = $state<LiveStatus | null>(null);
	let primos = $state<BalanceView | null>(null);
	let farm = $state<FarmingPlan | null>(null);
	let team = $state<CurrentTeam | null>(null);

	function loadFarm(current: string) {
		api
			.farming(current)
			.then((f) => {
				if (current === uid) farm = f;
			})
			.catch(() => {
				if (current === uid) farm = null; // no synced characters yet
			});
	}

	$effect(() => {
		const current = uid;
		session.select(current);
		data = null;
		error = notice = null;
		// Answers for an account that's no longer on screen are dropped.
		const here =
			<T,>(show: (value: T) => void) =>
			(value: T) => {
				if (current === uid) show(value);
			};
		api
			.overview(current)
			.then(here((o) => (data = o)))
			.catch(
				here((e) => (error = e instanceof ApiError ? e.message : 'Could not load your data.'))
			);
		live = null;
		primos = null;
		// The saved copies at once, then HoYoLAB's latest.
		for (const refresh of [false, true]) {
			api
				.status(current, refresh)
				.then(
					here((st) => {
						if (!refresh && live) return;
						live = st.available ? st : null;
						if (refresh) loadFarm(current); // again: the resin may have just changed
					})
				)
				.catch(() => {});
			api
				.balance(current, refresh)
				.then(
					here((b) => {
						if (refresh || !primos) primos = b.primogems;
					})
				)
				.catch(() => {});
		}
		farm = null;
		loadFarm(current);
		team = null;
		api
			.currentTeam(current)
			.then(here((t) => (team = t.team ? t : null)))
			.catch(() => {});
	});

	let syncing = $state(false);
	let syncStage = $state<string | null>(null);

	async function syncNow() {
		if (!data?.link_id) return;
		syncing = true;
		notice = null;
		try {
			const { id } = await api.syncLink(data.link_id);
			const final = await waitForRun(id, (s) => (syncStage = s.stage));
			if (final.status === 'error') notice = final.error?.message ?? 'Sync failed.';
			data = await api.overview(uid);
			api.status(uid).then((st) => (live = st.available ? st : null));
			// The sync just read the primogem log; show the new balance.
			api.balance(uid, false).then((b) => (primos = b.primogems));
			loadFarm(uid);
			await session.refresh();
			syncStage = final.error && final.status === 'done' ? final.error.message : null;
		} catch (e) {
			notice = e instanceof ApiError ? e.message : 'Sync failed.';
			syncStage = null;
		} finally {
			syncing = false;
		}
	}

	async function update(fn: () => Promise<Overview>) {
		try {
			data = await fn();
		} catch (e) {
			notice = e instanceof ApiError ? e.message : 'Could not save.';
		}
	}

	// Banner cards. Beginners' Wish is left out (the owner asked for it; it's a one-time
	// 20-pull banner), but its pulls still count in the totals below.
	const visible = $derived(
		(data?.tracks ?? []).filter(
			(t) =>
				t.track !== 'beginner' &&
				(t.track === 'character' ||
					t.track === 'weapon' ||
					t.total_pulls > 0 ||
					(t.track === 'chronicled' && t.banners.length > 0))
		)
	);
	const char = $derived(data?.tracks.find((t) => t.track === 'character') as TrackView | undefined);
	const allFives = $derived(
		(data?.tracks ?? []).reduce((n, t) => n + (t.stats?.five_count ?? 0), 0)
	);
	const allPulls = $derived((data?.tracks ?? []).reduce((n, t) => n + t.total_pulls, 0));
</script>

<svelte:head><title>Dashboard · Paimon's Planner</title></svelte:head>

{#if error}
	<div class="panel p-6 text-lost">
		{error}
		<a href="/import" class="ml-2 text-gold-400 underline">Import wishes</a>
	</div>
{:else if !data}
	<div class="grid gap-5 lg:grid-cols-2">
		{#each [0, 1] as i (i)}
			<div class="panel h-96 animate-pulse"></div>
		{/each}
	</div>
{:else}
	{#if notice}
		<div class="panel mb-5 flex items-start gap-3 p-4 text-sm text-lost" role="alert">
			<p class="flex-1">{notice}</p>
			<button
				class="-m-2 grid h-11 w-11 place-items-center text-night-400 hover:text-night-100"
				aria-label="Dismiss"
				onclick={() => (notice = null)}>✕</button
			>
		</div>
	{/if}
	<section class="mb-8 flex flex-wrap items-end justify-between gap-4">
		<div class="min-w-0">
			<p class="eyebrow">{data.region_label} · UID {data.uid}</p>
			<h1 class="page-title mt-1.5">
				{session.profile?.username ? `Welcome back, ${session.profile.username}` : 'Your dashboard'}
			</h1>
			<p class="page-sub">
				{allPulls.toLocaleString()} wishes · updated {timeAgo(data.last_import_at)}
			</p>
			{#if data.full_history_detected}
				<p
					class="mt-3 inline-flex items-center gap-1.5 rounded-full bg-guaranteed/10 px-3 py-1 text-xs text-guaranteed ring-1 ring-guaranteed/25"
				>
					<Icon name="check" size={14} /> Full wish history (new account), so every number is exact
				</p>
			{/if}
		</div>
		{#if data.link_id}
			<div class="flex flex-col items-end gap-1">
				<button class="btn btn-gold" disabled={syncing} onclick={syncNow}>
					<Icon name="refresh" size={16} class={syncing ? 'animate-spin' : ''} />
					{syncing ? 'Syncing…' : 'Sync now'}
				</button>
				{#if syncStage}<span class="text-xs text-night-400">{syncStage}</span>{/if}
			</div>
		{:else}
			<a href="/link" class="btn btn-ghost"
				><Icon name="link" size={16} /> Link account to auto-update</a
			>
		{/if}
	</section>

	{#if live}
		<TodayCard status={live} primogems={primos} />
	{/if}
	{#if team?.team}
		<a
			href="/u/{uid}/teams"
			class="panel mb-6 flex items-center gap-4 px-5 py-3 transition hover:border-white/25"
		>
			<span class="flex -space-x-2">
				{#each team.team.members as m (m.name)}
					<span class="rounded-full ring-2 ring-night-900/70">
						<ItemIcon name={m.name} icon={m.icon} rarity={m.rarity} size={36} round />
					</span>
				{/each}
			</span>
			<span class="min-w-0 flex-1">
				<span class="block text-xs text-night-400">Your team</span>
				<span class="block truncate text-sm font-semibold text-night-100"
					>{team.team.label}{team.team.grade ? ` · ${team.team.grade}` : ''}</span
				>
			</span>
			<span class="font-display text-2xl font-bold text-gold-400 tabular-nums"
				>{team.team.score}</span
			>
		</a>
	{/if}
	{#if farm}
		<ResinPlan plan={farm} />
	{/if}

	{#if char?.stats && char.stats.five_count > 0}
		<section class="parchment mb-6 grid grid-cols-2 gap-4 px-6 py-5 sm:grid-cols-4">
			<div>
				<p class="text-xs font-semibold tracking-wider text-ink-soft uppercase">5★ found</p>
				<p class="font-display text-3xl">{allFives}</p>
			</div>
			<div>
				<p class="text-xs font-semibold tracking-wider text-ink-soft uppercase">
					Avg. pity (char.)
				</p>
				<p class="font-display text-3xl">{char.stats.avg_pity5?.toFixed(1) ?? '—'}</p>
			</div>
			<div>
				<p class="text-xs font-semibold tracking-wider text-ink-soft uppercase">50/50 record</p>
				<p class="font-display text-3xl">
					{char.stats.fifty_fifty_won}–{char.stats.fifty_fifty_lost}
				</p>
			</div>
			<div>
				<p class="text-xs font-semibold tracking-wider text-ink-soft uppercase">Luck</p>
				<p class="text-sm leading-snug font-semibold">{luckPhrase(char.stats.pity_luck)}</p>
				{#if char.stats.fifty_fifty_luck !== null}
					<p class="text-xs text-ink-soft">
						50/50s: luckier than {pct(char.stats.fifty_fifty_luck)}
					</p>
				{/if}
			</div>
		</section>
	{/if}

	<h2 class="mb-3 text-lg">Banners</h2>
	<div class="grid gap-4 lg:grid-cols-2">
		{#each visible as t (t.track)}
			<TrackCard
				{t}
				uid={data.uid}
				onTarget={(bannerId, target) => update(() => api.setTarget(data!.uid, bannerId, target))}
				onOverride={(body) => update(() => api.setTrack(data!.uid, t.track, body))}
			/>
		{/each}
	</div>

	<p class="mt-8 text-center text-xs text-night-400">
		Pity rules are community-verified, not official. <a
			href="/u/{data.uid}/planner"
			class="text-gold-400 underline">Plan your next pulls →</a
		>
	</p>
{/if}
