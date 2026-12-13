<script lang="ts">
	import type { Snippet } from 'svelte';
	import ItemIcon from './ItemIcon.svelte';
	import { elementColor } from '$lib/format';

	/**
	 * A character card in the style of the game's menus: the portrait on its rarity colour in a
	 * thin gold frame, an element diamond in the corner and a cream strip below (a name or a
	 * level). `badge` fills the top-right corner.
	 */
	interface Props {
		name: string;
		icon?: string | null;
		rarity?: number | null;
		element?: string | null;
		/** Text on the cream strip; none hides the strip. */
		strip?: string | null;
		/** A ring around the frame, e.g. 'ring-2 ring-guaranteed'. */
		ring?: string;
		badge?: Snippet;
	}

	let {
		name,
		icon = null,
		rarity = 4,
		element = null,
		strip = null,
		ring = '',
		badge
	}: Props = $props();
</script>

<span
	class="relative block w-full overflow-hidden rounded-lg border border-trim/50 shadow-[0_6px_14px_rgb(4_6_18/0.45)] {ring
		? `${ring} ring-offset-2 ring-offset-night-800`
		: ''}"
>
	<ItemIcon {name} {icon} {rarity} fluid square />
	{#if element}
		<span
			class="absolute top-1 left-1 h-2.5 w-2.5 rotate-45 shadow-[0_0_0_1.5px_#1d2340]"
			style="background:{elementColor[element] ?? '#888'}"
			title={element}
		></span>
	{/if}
	{#if badge}<span class="absolute top-0.5 right-0.5">{@render badge()}</span>{/if}
	{#if strip}<span class="name-strip">{strip}</span>{/if}
</span>
