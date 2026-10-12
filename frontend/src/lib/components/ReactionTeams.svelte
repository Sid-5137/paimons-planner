<script lang="ts">
	import Icon from './Icon.svelte';
	import TeamCard from './TeamCard.svelte';
	import type { ReactionTeam } from '$lib/types';

	interface Props {
		teams: ReactionTeam[];
	}
	let { teams }: Props = $props();

	let picked = $state<string | null>(null);
	const active = $derived(teams.find((t) => t.reaction === picked) ?? teams[0]);
</script>

{#if teams.length}
	<section class="mt-8">
		<h2 class="text-xl">Best team for each reaction</h2>
		<p class="text-sm text-night-400">
			Your strongest team built around each reaction your characters can make, best first. Lunar and
			Stellar reactions (✦) can crit and have whole sets and kits built on them, so they weigh most.
		</p>
		<div
			class="no-scrollbar mt-3 flex gap-2 overflow-x-auto pb-1"
			role="tablist"
			aria-label="Reaction"
		>
			{#each teams as t (t.reaction)}
				{@const on = active?.reaction === t.reaction}
				<button
					role="tab"
					aria-selected={on}
					class="flex shrink-0 items-center gap-2 rounded-full border px-3 py-1.5 text-sm transition {on
						? 'border-gold-400/50 bg-gold-400/15 text-gold-200'
						: 'border-white/10 bg-white/[0.03] text-night-300 hover:text-night-100'}"
					onclick={() => (picked = t.reaction)}
				>
					{#if t.special}<Icon name="sparkle" size={14} class="text-gold-300" />{/if}
					<span class="font-semibold">{t.reaction}</span>
					<span class="text-xs tabular-nums {on ? 'text-gold-300' : 'text-night-400'}"
						>{t.team.score} · {t.team.grade}</span
					>
				</button>
			{/each}
		</div>
		{#if active}
			<div class="mt-3 max-w-2xl">
				<TeamCard team={active.team} title="Best {active.reaction} team" />
			</div>
		{/if}
	</section>
{/if}

<style>
	.no-scrollbar {
		scrollbar-width: none;
	}
	.no-scrollbar::-webkit-scrollbar {
		display: none;
	}
</style>
