<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import TeamCard from './TeamCard.svelte';
	import TeamPicker from './TeamPicker.svelte';
	import TeamSwaps from './TeamSwaps.svelte';
	import { usablePicks } from '$lib/teamPicks';
	import type { CurrentTeam, RosterEntry } from '$lib/types';

	interface Props {
		uid: string;
		roster: RosterEntry[];
		/** Changes when Team 2 is saved: its characters can't be picked or swapped in here. */
		refresh?: number;
		onsaved?: () => void;
	}
	let { uid, roster, refresh = 0, onsaved }: Props = $props();

	let data = $state<CurrentTeam | null>(null);
	let editing = $state(false);
	let picks = $state<string[]>([]);
	let busy = $state(false);
	let error = $state<string | null>(null);
	let asked = 0; // answers to an older request (or from before a save) are dropped
	const owned = $derived(roster.map((r) => r.name));

	function open() {
		editing = true;
		error = null;
		picks = usablePicks(data?.names ?? [], owned, data?.second ?? []);
	}

	$effect(() => {
		const current = uid;
		void refresh;
		const n = ++asked;
		api
			.currentTeam(current)
			.then((d) => {
				if (n !== asked) return;
				data = d;
				error = null;
				// An open picker keeps its taps, minus any Team 2 now has.
				if (editing) picks = usablePicks(picks, owned, d.second ?? []);
				else editing = !d.names;
			})
			.catch((e) => {
				if (n === asked) error = e instanceof ApiError ? e.message : 'Could not load your team.';
			});
	});

	async function save() {
		++asked;
		busy = true;
		error = null;
		try {
			data = await api.setCurrentTeam(uid, picks);
			editing = false;
			onsaved?.();
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not save your team.';
		} finally {
			busy = false;
		}
	}
</script>

<section class="mt-6">
	<div class="flex flex-wrap items-end justify-between gap-3">
		<div>
			<h2 class="text-xl">Team 1 · first half</h2>
			<p class="text-sm text-night-400">
				HoYoLAB doesn't share the party you have on in the game, so pick it here once. We rate it
				and find the swap from your characters that helps most.
			</p>
		</div>
		{#if data?.team && !editing}
			<button class="btn btn-ghost" onclick={open}>Change team</button>
		{/if}
	</div>

	{#if error}<p class="mt-3 text-sm text-lost">{error}</p>{/if}

	{#if !data && !error}
		<div class="panel mt-3 h-40 animate-pulse"></div>
	{:else if editing}
		<div class="panel mt-3 p-4">
			<p class="text-sm text-night-200">
				Tap the 4 characters in your party <span class="text-night-400">({picks.length}/4)</span>
			</p>
			<TeamPicker {roster} bind:picks taken={data?.second ?? []} takenLabel="In Team 2" />
			<div class="mt-4 flex flex-wrap gap-2">
				<button class="btn btn-gold" disabled={picks.length !== 4 || busy} onclick={save}>
					{busy ? 'Saving…' : 'Save my team'}
				</button>
				{#if data?.team}
					<button class="btn btn-ghost" onclick={() => ((editing = false), (error = null))}
						>Cancel</button
					>
				{/if}
			</div>
		</div>
	{:else if data?.team}
		<div class="mt-3 grid gap-4 lg:grid-cols-2">
			<TeamCard team={data.team} title="Team 1" />
			<div class="space-y-3">
				<TeamSwaps swaps={data.swaps ?? []} />
			</div>
		</div>
	{:else if data?.names}
		<p class="panel mt-3 p-4 text-sm text-night-300">
			Your saved team ({data.names.join(', ')}) can't be rated until your characters sync again.
		</p>
	{/if}
</section>
