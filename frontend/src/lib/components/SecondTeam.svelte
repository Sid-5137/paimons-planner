<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import TeamCard from './TeamCard.svelte';
	import TeamPicker from './TeamPicker.svelte';
	import TeamSwaps from './TeamSwaps.svelte';
	import { usablePicks } from '$lib/teamPicks';
	import type { RosterEntry, SecondTeam, TeamOption } from '$lib/types';

	interface Props {
		uid: string;
		roster: RosterEntry[];
		/** Changes when Team 1 is saved: Team 2 then leaves its new characters out. */
		refresh?: number;
		onsaved?: () => void;
	}
	let { uid, roster, refresh = 0, onsaved }: Props = $props();

	const NEEDED = 8; // two teams of four, and a character fights in only one

	let data = $state<SecondTeam | null>(null);
	let editing = $state(false);
	let picks = $state<string[]>([]);
	let busy = $state<string | null>(null); // which button's save is running
	let error = $state<string | null>(null);
	let asked = 0; // answers to an older request (or from before a save) are dropped
	const owned = $derived(roster.map((r) => r.name));

	function open(from: string[]) {
		editing = true;
		error = null;
		picks = usablePicks(from, owned, data?.first ?? []);
	}

	$effect(() => {
		const current = uid;
		void refresh;
		const n = ++asked;
		api
			.secondTeam(current)
			.then((d) => {
				if (n !== asked) return;
				data = d;
				error = null;
				// An open picker keeps its taps, minus any Team 1 now has.
				if (editing) picks = usablePicks(picks, owned, d.first ?? []);
			})
			.catch((e) => {
				if (n === asked) error = e instanceof ApiError ? e.message : 'Could not load Team 2.';
			});
	});

	const names = (o: TeamOption) => o.team.members.map((m) => m.name);
	const short = $derived(data ? Math.max(0, NEEDED - data.built) : 0);

	async function save(team: string[], key: string) {
		++asked;
		busy = key;
		error = null;
		try {
			data = await api.setSecondTeam(uid, team);
			editing = false;
			picks = team;
			onsaved?.();
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not save Team 2.';
		} finally {
			busy = null;
		}
	}
</script>

<section class="mt-8">
	<div class="flex flex-wrap items-end justify-between gap-3">
		<div>
			<h2 class="text-xl">Team 2 · second half</h2>
			<p class="text-sm text-night-400">
				Spiral Abyss floor 12 takes two teams, and a character can only be in one of them.
			</p>
		</div>
		{#if data?.names && data.first && !editing}
			<button class="btn btn-ghost" onclick={() => open(data?.names ?? [])}>Change team</button>
		{/if}
	</div>

	{#if error}<p class="mt-3 text-sm text-lost">{error}</p>{/if}

	{#if !data && !error}
		<div class="panel mt-3 h-40 animate-pulse"></div>
	{:else if data}
		{#if short > 0}
			<p class="mt-3 text-sm text-night-300">
				You have {data.built} built {data.built === 1 ? 'character' : 'characters'}; Spiral Abyss
				needs 8 different ones. Build {short} more.
			</p>
		{/if}
		{#if data.half?.text.length}
			<p class="mt-2 text-xs text-night-400">
				<span class="label">This period's second half</span>
				{data.half.text.join(' ')}
			</p>
		{/if}

		{#if !data.first}
			<p class="panel mt-3 p-4 text-sm text-night-300">
				Pick Team 1 first, so Team 2 can leave its characters out.
			</p>
		{:else if editing}
			<div class="panel mt-3 p-4">
				<p class="text-sm text-night-200">
					Tap Team 2's 4 characters <span class="text-night-400">({picks.length}/4)</span>
				</p>
				<TeamPicker {roster} bind:picks taken={data.first} takenLabel="In Team 1" />
				<div class="mt-4 flex flex-wrap gap-2">
					<button
						class="btn btn-gold"
						disabled={picks.length !== 4 || !!busy}
						onclick={() => save(picks, 'pick')}
					>
						{busy === 'pick' ? 'Saving…' : 'Save Team 2'}
					</button>
					<button class="btn btn-ghost" onclick={() => ((editing = false), (error = null))}
						>Cancel</button
					>
				</div>
			</div>
		{:else if data.team}
			<div class="mt-3 grid gap-4 lg:grid-cols-2">
				<TeamCard team={data.team} title="Team 2" />
				<div class="space-y-3">
					{#if data.fit?.length}
						<ul class="diamonds text-sm text-night-300">
							{#each data.fit as f (f)}<li>{f}</li>{/each}
						</ul>
					{/if}
					<TeamSwaps swaps={data.swaps ?? []} />
					{#if data.better}
						{@const better = names(data.better)}
						<div class="rounded-xl border border-trim/15 bg-night-950/30 p-3">
							<p class="flex items-center gap-2 text-sm text-night-200">
								<span class="min-w-0 flex-1"
									>A stronger Team 2 from your characters:
									<b class="text-gold-200">{better.join(', ')}</b></span
								>
								<span class="font-display text-lg text-guaranteed tabular-nums"
									>+{data.better.delta}</span
								>
							</p>
							<button
								class="btn btn-ghost mt-2"
								disabled={!!busy}
								onclick={() => save(better, 'better')}
							>
								{busy === 'better' ? 'Saving…' : 'Use it'}
							</button>
						</div>
					{/if}
				</div>
			</div>
		{:else if data.names}
			<p class="panel mt-3 p-4 text-sm text-night-300">
				Your saved Team 2 ({data.names.join(', ')}) can't be rated until your characters sync again.
			</p>
		{:else}
			<div class="mt-3 flex flex-wrap items-center justify-between gap-2">
				<p class="text-sm font-semibold text-night-100">Best Team 2 from your other characters</p>
				<button class="btn btn-ghost" onclick={() => open([])}>Pick my own</button>
			</div>
			{#if data.options.length}
				<div class="mt-3 grid gap-4 lg:grid-cols-2">
					{#each data.options as o, i (names(o).join())}
						<div class="flex flex-col gap-2">
							<TeamCard team={o.team} title={i === 0 ? 'Best Team 2' : `Option ${i + 1}`} />
							{#if o.fit.length}
								<p class="text-xs text-night-400">{o.fit.join(' · ')}</p>
							{/if}
							<button
								class="btn {i === 0 ? 'btn-gold' : 'btn-ghost'} self-start"
								disabled={!!busy}
								onclick={() => save(names(o), `option-${i}`)}
							>
								{busy === `option-${i}` ? 'Saving…' : 'Use as Team 2'}
							</button>
						</div>
					{/each}
				</div>
			{:else}
				<p class="panel mt-3 p-4 text-sm text-night-300">
					Not enough built characters outside Team 1 yet.
				</p>
			{/if}
		{/if}
	{/if}
</section>
