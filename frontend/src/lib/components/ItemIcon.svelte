<script lang="ts">
	import { iconUrl } from '$lib/api';

	interface Props {
		name: string;
		icon?: string | null;
		rarity?: number | null;
		size?: number;
		round?: boolean;
		/** Fill the parent's width (square) instead of a fixed size. */
		fluid?: boolean;
	}

	let { name, icon = null, rarity = 4, size = 48, round = false, fluid = false }: Props = $props();
	let failed = $state(false);

	const src = $derived(failed ? null : iconUrl(icon));
	const initials = $derived(
		name
			.split(/\s+/)
			.map((w) => w[0])
			.join('')
			.slice(0, 2)
			.toUpperCase()
	);
	const bg = $derived(
		rarity === 5 ? 'from-r5 to-r5-deep' : rarity === 4 ? 'from-r4 to-r4-deep' : 'from-r3 to-r3-deep'
	);
</script>

<div
	class="relative shrink-0 overflow-hidden bg-linear-to-b {bg} {round
		? 'rounded-full'
		: 'rounded-xl rounded-br-[40%]'} shadow-[inset_0_-10px_20px_-10px_rgb(0_0_0/0.35)]"
	style={fluid ? 'width:100%;aspect-ratio:1' : `width:${size}px;height:${size}px`}
	title={name}
>
	{#if src}
		<img
			{src}
			alt={name}
			loading="lazy"
			class="h-full w-full object-cover"
			onerror={() => (failed = true)}
		/>
	{:else}
		<span
			class="flex h-full w-full items-center justify-center font-display text-white/90"
			style="font-size:{fluid ? '1.1rem' : `${Math.round(size * 0.36)}px`}">{initials}</span
		>
	{/if}
</div>
