<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { elementColor } from '$lib/format';
	import ItemIcon from './ItemIcon.svelte';
	import type { FocusedTeam, StellarTeams } from '$lib/types';

	interface Props {
		uid: string;
	}
	let { uid }: Props = $props();

	let data = $state<StellarTeams | null>(null);
	let error = $state<string | null>(null);

	$effect(() => {
		const current = uid;
		api
			.stellarTeams(current)
			.then((d) => current === uid && (data = d))
			.catch((e) => (error = e instanceof ApiError ? e.message : 'Could not load Stellar teams.'));
	});

	const same = (a: FocusedTeam, b: FocusedTeam | null) =>
		!!b && a.members.map((m) => m.name).join() === b.members.map((m) => m.name).join();
</script>

{#snippet team(t: FocusedTeam, title: string)}
	<div class="rounded-xl bg-white/[0.03] p-3">
		<div class="flex items-baseline justify-between gap-2">
			<p class="text-xs font-semibold tracking-wider text-night-400 uppercase">{title}</p>
			<p class="font-display text-xl text-gold-200 tabular-nums">
				{t.score}
				{#if t.grade}<span class="text-xs text-night-300">{t.grade}</span>{/if}
			</p>
		</div>
		<ul class="mt-2 space-y-1.5">
			{#each t.members as m (m.name)}
				<li class="flex items-center gap-2.5">
					<ItemIcon name={m.name} icon={m.icon} rarity={m.rarity} size={34} round />
					<span class="min-w-0 flex-1">
						<span class="flex items-center gap-1.5 text-sm text-night-100">
							<span
								class="h-1.5 w-1.5 shrink-0 rounded-full"
								style="background:{elementColor[m.element ?? ''] ?? 'currentColor'}"
							></span>
							<span class="truncate">{m.name}</span>
							{#if m.level}<span class="text-[10px] text-night-400">Lv {m.level}</span>{/if}
						</span>
						<span class="block text-[11px] text-night-300"
							>{(t.jobs[m.name] ?? []).join(' · ')}</span
						>
					</span>
				</li>
			{/each}
		</ul>
		{#each t.cons.slice(0, 2) as c, i (i)}<p class="mt-1.5 text-[11px] text-night-400">
				· {c}
			</p>{/each}
	</div>
{/snippet}

<section class="mt-8">
	<h2 class="text-xl">Stellar teams</h2>
	<p class="text-sm text-night-400">
		Your best teams built around each Stellar reaction. They need the same Cryo, so each team
		focuses on one: Electro and Anemo in one team split it.
	</p>

	{#if error}
		<p class="panel mt-3 p-4 text-sm text-lost">{error}</p>
	{:else if !data}
		<div class="mt-3 grid gap-4 lg:grid-cols-2">
			<div class="panel h-72 animate-pulse"></div>
			<div class="panel h-72 animate-pulse"></div>
		</div>
	{:else}
		<div class="mt-3 grid gap-4 lg:grid-cols-2">
			{#each data.reactions as r (r.reaction)}
				<div class="panel p-4">
					<h3 class="font-display text-lg text-night-100">{r.shown}</h3>
					<ul class="mt-1 space-y-0.5 text-xs text-night-400">
						{#each r.needs as n, i (i)}<li>· {n}</li>{/each}
					</ul>
					<p class="mt-1 text-[11px] text-night-400">
						Converters: {r.converters
							.map((c) => (c === 'Traveler' ? 'Cryo Traveler' : c))
							.join(', ')}
					</p>

					{#if r.teams.length}
						<div class="mt-3 space-y-3">
							{@render team(
								r.teams[0],
								same(r.teams[0], r.yours) ? 'Best · your team now' : 'Best'
							)}
							{#if r.yours && !same(r.teams[0], r.yours)}
								{@render team(r.yours, 'Your team now')}
							{/if}
							{#if r.teams[1]}{@render team(r.teams[1], 'Another option')}{/if}
						</div>
					{:else}
						<p class="mt-3 text-sm text-night-300">
							You need a converter and the right elements built for this one.
						</p>
					{/if}

					{#if r.upgrades.length}
						<p class="mt-4 text-sm font-semibold text-night-100">Who would lift it most</p>
						<p class="text-[11px] text-night-400">
							If you pulled and built them for your Adventure Rank.
						</p>
						<ul class="mt-2 space-y-1.5">
							{#each r.upgrades as u (u.name)}
								<li class="flex items-center gap-2.5 rounded-lg bg-white/[0.03] px-2 py-1.5">
									<ItemIcon name={u.name} icon={u.icon} rarity={u.rarity} size={30} round />
									<span class="min-w-0 flex-1">
										<span class="block truncate text-sm text-night-100"
											>{u.name}
											<span class="text-[10px] text-night-400"
												>{'★'.repeat(u.rarity)} {u.element}{u.converter ? ' · converter' : ''}</span
											></span
										>
										<span class="block truncate text-[11px] text-night-400"
											>{u.after.members.map((m) => m.name).join(' + ')}</span
										>
									</span>
									<span class="font-display text-lg text-guaranteed tabular-nums">+{u.delta}</span>
								</li>
							{/each}
						</ul>
					{/if}
				</div>
			{/each}
		</div>
	{/if}
</section>
