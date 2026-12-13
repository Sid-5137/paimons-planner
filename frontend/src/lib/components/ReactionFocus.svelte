<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { elementColor } from '$lib/format';
	import ItemIcon from './ItemIcon.svelte';
	import { fade } from 'svelte/transition';
	import type { FocusedReaction, FocusedTeam, ReactionTeam } from '$lib/types';

	interface Props {
		uid: string;
		/** Reactions your characters can make (best team score first). */
		reactions: ReactionTeam[];
	}
	let { uid, reactions }: Props = $props();

	let picked = $state<string | null>(null);
	let data = $state<FocusedReaction | null>(null);
	let error = $state<string | null>(null);
	let loading = $state(false);

	const choice = $derived(picked ?? reactions[0]?.key ?? null);

	$effect(() => {
		const key = choice;
		const account = uid;
		if (!key) return;
		loading = true;
		error = null;
		api
			.focusTeams(account, key)
			.then((d) => {
				if (key === choice && account === uid) data = d;
			})
			.catch((e) => (error = e instanceof ApiError ? e.message : 'Could not load those teams.'))
			.finally(() => (loading = false));
	});

	const same = (a: FocusedTeam, b: FocusedTeam | null) =>
		!!b && a.members.map((m) => m.name).join() === b.members.map((m) => m.name).join();
	const shownName = (n: string) => (n === 'Traveler' ? 'Cryo Traveler' : n);
</script>

{#snippet team(t: FocusedTeam, title: string)}
	<div class="panel p-4">
		<div class="flex items-baseline justify-between gap-2">
			<p class="text-xs font-semibold tracking-wider text-night-400 uppercase">{title}</p>
			<p class="font-display text-2xl font-bold text-gold-400 tabular-nums">
				{t.score}
				{#if t.grade}<span
						class="ml-1 rounded-full border border-white/25 px-2 py-0.5 align-middle font-sans text-[11px] font-semibold text-night-100"
						>Grade {t.grade}</span
					>{/if}
			</p>
		</div>
		<ul class="mt-3 grid gap-2.5 sm:grid-cols-2">
			{#each t.members as m (m.name)}
				<li class="flex items-center gap-3">
					<ItemIcon name={m.name} icon={m.icon} rarity={m.rarity} size={44} />
					<span class="min-w-0 flex-1">
						<span class="flex items-center gap-1.5 text-sm font-semibold text-night-100">
							<span
								class="h-1.5 w-1.5 shrink-0 rounded-full"
								style="background:{elementColor[m.element ?? ''] ?? 'currentColor'}"
							></span>
							<span class="truncate">{shownName(m.name)}</span>
							{#if m.level}<span class="text-[11px] font-normal text-night-400">Lv {m.level}</span
								>{/if}
						</span>
						<span class="block text-xs text-night-300">{(t.jobs[m.name] ?? []).join(' · ')}</span>
					</span>
				</li>
			{/each}
		</ul>
		{#each t.cons.slice(0, 2) as c, i (i)}<p class="mt-2 text-xs text-night-400">· {c}</p>{/each}
	</div>
{/snippet}

<section class="mt-8">
	<h2 class="text-xl">Best by reaction</h2>
	<p class="text-sm text-night-400">
		Pick a reaction to see your best team built around it. Teams do more focused on one reaction.
	</p>

	<div class="no-scrollbar mt-3 flex gap-2 overflow-x-auto pb-1" role="group" aria-label="Reaction">
		{#each reactions as r (r.key)}
			<button
				type="button"
				class="flex min-h-10 shrink-0 items-center gap-2 rounded-full border px-4 text-sm font-semibold transition {choice ===
				r.key
					? 'border-white/60 bg-white/90 text-night-950'
					: 'border-white/[0.14] bg-white/[0.06] text-night-100 shadow-[inset_0_1px_0_rgba(255,255,255,0.22)] hover:bg-white/[0.1]'}"
				aria-pressed={choice === r.key}
				onclick={() => (picked = r.key)}
			>
				{r.reaction}
				<span class="text-xs tabular-nums opacity-70">{r.team.score}</span>
			</button>
		{/each}
	</div>

	{#if error}
		<p class="panel mt-3 p-4 text-sm text-lost">{error}</p>
	{:else if !data}
		<div class="skeleton mt-3 h-64"></div>
	{:else}
		{#key data.reaction}
			<div
				class="mt-3 grid grid-cols-1 gap-4 transition-opacity lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] {loading
					? 'opacity-60'
					: ''}"
				in:fade={{ duration: 260 }}
			>
				<div class="space-y-3">
					<ul class="space-y-0.5 px-1 text-sm text-night-300">
						{#each data.needs as n, i (i)}<li>· {n}</li>{/each}
					</ul>
					{#if data.teams.length}
						{@render team(
							data.teams[0],
							same(data.teams[0], data.yours) ? 'Best · your team now' : 'Best'
						)}
						{#if data.yours && !same(data.teams[0], data.yours)}
							{@render team(data.yours, 'Your team now')}
						{/if}
						{#if data.teams[1]}
							<div class="well flex items-center gap-3 px-4 py-3">
								<span class="min-w-0 flex-1 text-sm">
									<span class="block text-xs text-night-400">Another option</span>
									<span class="block truncate text-night-100"
										>{data.teams[1].members.map((m) => shownName(m.name)).join(' · ')}</span
									>
								</span>
								<span class="font-display text-lg font-bold text-night-100 tabular-nums"
									>{data.teams[1].score}</span
								>
							</div>
						{/if}
					{:else}
						<p class="panel p-4 text-sm text-night-300">
							You don't have the characters built for this one yet.
						</p>
					{/if}
				</div>

				<div class="space-y-3">
					{#if data.converters.length}
						<p class="px-1 text-xs text-night-400">
							Converters: {data.converters.map(shownName).join(', ')}
						</p>
					{/if}
					{#if data.upgrades.length}
						<div class="panel p-4">
							<p class="text-sm font-semibold text-night-100">Who would lift it most</p>
							<p class="text-xs text-night-400">
								If you pulled and built them for your Adventure Rank.
							</p>
							<ul class="mt-3 space-y-2">
								{#each data.upgrades as u (u.name)}
									<li class="well flex items-center gap-3 px-3 py-2">
										<ItemIcon name={u.name} icon={u.icon} rarity={u.rarity} size={36} />
										<span class="min-w-0 flex-1">
											<span class="block truncate text-sm font-semibold text-night-100"
												>{u.name}</span
											>
											<span class="block truncate text-[11px] text-night-400"
												>{u.converter ? 'Converter · ' : ''}{u.after.members
													.map((m) => shownName(m.name))
													.join(' + ')}</span
											>
										</span>
										<span class="font-display text-lg font-bold text-gold-400 tabular-nums"
											>+{u.delta}</span
										>
									</li>
								{/each}
							</ul>
						</div>
					{/if}
				</div>
			</div>
		{/key}
	{/if}
</section>
