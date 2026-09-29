<script lang="ts">
	// Small row of filled/empty diamonds, e.g. the Radiance counter or fate points.
	interface Props {
		value: number | null;
		max: number;
		possible?: number[];
		label: string;
	}

	let { value, max, possible = [], label }: Props = $props();
</script>

<div
	class="flex items-center gap-1.5"
	role="img"
	aria-label="{label}: {value ?? 'unknown'} of {max}"
>
	{#each Array.from({ length: max }, (_, i) => i) as i (i)}
		{@const filled = value !== null && i < value}
		{@const maybe = value === null && possible.some((p) => p > i)}
		<span
			class="block h-3 w-3 rotate-45 rounded-[2px] border {filled
				? 'border-gold-300 bg-gold-400 shadow-[0_0_8px_rgb(217_187_126/0.6)]'
				: maybe
					? 'border-dashed border-gold-400/60 bg-gold-400/15'
					: 'border-night-600 bg-night-800'}"
		></span>
	{/each}
</div>
