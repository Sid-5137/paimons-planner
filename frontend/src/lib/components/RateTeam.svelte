<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import TeamCard from './TeamCard.svelte';
	import type { CatalogCharacter, RatedTeam } from '$lib/types';

	interface Props {
		uid: string;
		catalog: CatalogCharacter[];
		owned: string[];
	}
	let { uid, catalog, owned }: Props = $props();

	let picks = $state(['', '', '', '']);
	let result = $state<RatedTeam | null>(null);
	let error = $state<string | null>(null);
	let busy = $state(false);

	// Your characters first, then everyone else (rated as if built).
	const options = $derived.by(() => {
		const mine = new Set(owned);
		return [...catalog].sort(
			(a, b) => Number(mine.has(b.name)) - Number(mine.has(a.name)) || a.name.localeCompare(b.name)
		);
	});
	const ownedSet = $derived(new Set(owned));
	const ready = $derived(picks.every(Boolean) && new Set(picks).size === 4);

	async function rate() {
		if (!ready) return;
		busy = true;
		error = null;
		try {
			result = await api.rateTeam(uid, picks);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not rate that team.';
		} finally {
			busy = false;
		}
	}
</script>

<section class="panel mt-8 p-5">
	<h2 class="text-xl">Rate any team</h2>
	<p class="text-sm text-night-400">
		Pick four characters, for example a team you're planning. Ones you don't own count as if built.
	</p>
	<div class="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
		{#each picks as _, i (i)}
			<label>
				<span class="label">Character {i + 1}</span>
				<select class="input" bind:value={picks[i]}>
					<option value="">— choose —</option>
					{#each options as c (c.name)}
						<option value={c.name} disabled={picks.includes(c.name) && picks[i] !== c.name}>
							{c.name} · {c.element}{ownedSet.has(c.name) ? '' : ' (not owned)'}
						</option>
					{/each}
				</select>
			</label>
		{/each}
	</div>
	<button class="btn btn-gold mt-4" disabled={!ready || busy} onclick={rate}>
		{busy ? 'Rating…' : 'Rate this team'}
	</button>
	{#if error}<p class="mt-3 text-sm text-lost">{error}</p>{/if}

	{#if result}
		<div class="mt-4 grid gap-4 lg:grid-cols-2">
			<TeamCard team={result.team} title="Your pick" />
			<div class="space-y-3">
				{#if result.swaps.length}
					<p class="text-sm font-semibold text-night-100">Swaps that would help</p>
					{#each result.swaps as s (s.out + s.in)}
						<div class="rounded-xl border border-white/[0.07] bg-white/[0.03] p-3">
							<p class="flex items-center gap-2 text-sm text-night-200">
								<span class="min-w-0 flex-1"
									><b class="text-night-100">{s.out}</b> → <b class="text-gold-200">{s.in}</b>
									<span class="text-night-400">({s.after.label})</span></span
								>
								<span class="font-display text-lg text-guaranteed tabular-nums">+{s.delta}</span>
							</p>
						</div>
					{/each}
				{:else}
					<p class="text-sm text-night-300">
						No single swap from your characters makes this team better.
					</p>
				{/if}
			</div>
		</div>
	{/if}
</section>
