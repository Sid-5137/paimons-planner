<script lang="ts">
	import { elementColor } from '$lib/format';
	import ItemIcon from './ItemIcon.svelte';
	import { canTap } from '$lib/teamPicks';
	import type { RosterEntry } from '$lib/types';

	interface Props {
		roster: RosterEntry[];
		/** The names tapped so far, in order (at most 4). */
		picks: string[];
		/** The other Abyss team's characters: a character fights in only one half. */
		taken?: string[];
		/** Shown on a taken character instead of its level, e.g. "In Team 1". */
		takenLabel?: string;
	}
	let { roster, picks = $bindable(), taken = [], takenLabel = '' }: Props = $props();

	// Highest level first: the characters you're most likely playing; taken ones last.
	const choices = $derived(
		[...roster].sort(
			(a, b) =>
				Number(taken.includes(a.name)) - Number(taken.includes(b.name)) ||
				b.level - a.level ||
				b.rarity - a.rarity ||
				a.name.localeCompare(b.name)
		)
	);

	function toggle(name: string) {
		if (picks.includes(name)) picks = picks.filter((n) => n !== name);
		else if (picks.length < 4) picks = [...picks, name];
	}
</script>

<ul class="mt-3 grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-4">
	{#each choices as c (c.name)}
		{@const at = picks.indexOf(c.name)}
		{@const elsewhere = taken.includes(c.name)}
		<li>
			<button
				type="button"
				class="flex w-full items-center gap-2.5 rounded-xl px-2 py-1.5 text-left ring-1 transition {at >=
				0
					? 'bg-gold-400/10 ring-gold-400/50'
					: 'ring-trim/15 hover:bg-white/[0.04]'} disabled:opacity-40"
				aria-pressed={at >= 0}
				disabled={!canTap(c.name, picks, taken)}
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
						{elsewhere ? takenLabel : `Lv ${c.level}`}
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
