<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { elementColor } from '$lib/format';
	import ItemIcon from './ItemIcon.svelte';
	import TeamCard from './TeamCard.svelte';
	import type { CurrentTeam, RosterEntry } from '$lib/types';

	interface Props {
		uid: string;
		roster: RosterEntry[];
	}
	let { uid, roster }: Props = $props();

	let data = $state<CurrentTeam | null>(null);
	let editing = $state(false);
	let picks = $state<string[]>([]);
	let busy = $state(false);
	let error = $state<string | null>(null);

	$effect(() => {
		const current = uid;
		api
			.currentTeam(current)
			.then((d) => {
				if (current !== uid) return;
				data = d;
				editing = !d.names;
				picks = d.names ?? [];
			})
			.catch((e) => (error = e instanceof ApiError ? e.message : 'Could not load your team.'));
	});

	// Highest level first: the characters you're most likely playing.
	const choices = $derived(
		[...roster].sort(
			(a, b) => b.level - a.level || b.rarity - a.rarity || a.name.localeCompare(b.name)
		)
	);

	function toggle(name: string) {
		if (picks.includes(name)) picks = picks.filter((n) => n !== name);
		else if (picks.length < 4) picks = [...picks, name];
	}

	async function save() {
		busy = true;
		error = null;
		try {
			data = await api.setCurrentTeam(uid, picks);
			editing = false;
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
			<h2 class="text-xl">Your team now</h2>
			<p class="text-sm text-night-400">
				HoYoLAB doesn't share the party you have on in the game, so pick it here once. We rate it
				and find the swap from your characters that helps most.
			</p>
		</div>
		{#if data?.team && !editing}
			<button class="btn btn-ghost" onclick={() => ((editing = true), (picks = data?.names ?? []))}
				>Change team</button
			>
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
			<ul class="mt-3 grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-4">
				{#each choices as c (c.name)}
					{@const at = picks.indexOf(c.name)}
					<li>
						<button
							type="button"
							class="flex w-full items-center gap-2.5 rounded-xl px-2 py-1.5 text-left ring-1 transition {at >=
							0
								? 'bg-gold-400/10 ring-gold-400/50'
								: 'ring-trim/15 hover:bg-white/[0.04]'} disabled:opacity-40"
							aria-pressed={at >= 0}
							disabled={at < 0 && picks.length >= 4}
							onclick={() => toggle(c.name)}
						>
							<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity} size={32} round />
							<span class="min-w-0 flex-1">
								<span class="block truncate text-sm text-night-100">{c.name}</span>
								<span class="flex items-center gap-1 text-[10px] text-night-400">
									<span
										class="h-1.5 w-1.5 rotate-45"
										style="background:{elementColor[c.element]};box-shadow:0 0 6px {elementColor[
											c.element
										]}"
									></span>
									Lv {c.level}
								</span>
							</span>
							{#if at >= 0}
								<span
									class="grid h-5 w-5 place-items-center rounded-full bg-gold-400 text-[10px] font-bold text-paper-ink"
									>{at + 1}</span
								>
							{/if}
						</button>
					</li>
				{/each}
			</ul>
			<div class="mt-4 flex flex-wrap gap-2">
				<button class="btn btn-gold" disabled={picks.length !== 4 || busy} onclick={save}>
					{busy ? 'Saving…' : 'Save my team'}
				</button>
				{#if data?.team}
					<button class="btn btn-ghost" onclick={() => (editing = false)}>Cancel</button>
				{/if}
			</div>
		</div>
	{:else if data?.team}
		<div class="mt-3 grid gap-4 lg:grid-cols-2">
			<TeamCard team={data.team} title="Your team now" />
			<div class="space-y-3">
				{#if data.swaps?.length}
					<p class="text-sm font-semibold text-night-100">Swaps that would help</p>
					{#each data.swaps as s (s.out + s.in)}
						<div class="rounded-xl border border-trim/15 bg-night-950/30 p-3">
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
	{:else if data?.names}
		<p class="panel mt-3 p-4 text-sm text-night-300">
			Your saved team ({data.names.join(', ')}) can't be rated until your characters sync again.
		</p>
	{/if}
</section>
