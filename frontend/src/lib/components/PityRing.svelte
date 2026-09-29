<script lang="ts">
	// Circular gauge from 0 to hard pity, with the soft-pity stretch drawn in warm gold.
	interface Props {
		pity: number;
		soft: number;
		hard: number;
		exact?: boolean;
		size?: number;
	}

	let { pity, soft, hard, exact = true, size = 168 }: Props = $props();
	const pid = $props.id();
	const gid = `ring-${pid}`;

	const stroke = 12;
	const r = $derived((size - stroke) / 2 - 4);
	const c = $derived(2 * Math.PI * r);
	const frac = $derived(Math.min(1, pity / hard));
	const softFrac = $derived((soft - 1) / hard);
	const inSoft = $derived(pity + 1 >= soft);
	const arc = (from: number, to: number) => `${Math.max(0, to - from) * c} ${c}`;
</script>

<div class="relative" style="width:{size}px;height:{size}px">
	<svg viewBox="0 0 {size} {size}" class="-rotate-90" aria-hidden="true">
		<circle
			cx={size / 2}
			cy={size / 2}
			{r}
			fill="none"
			stroke="rgb(255 255 255 / 0.07)"
			stroke-width={stroke}
		/>
		<!-- soft-pity zone marker -->
		<circle
			cx={size / 2}
			cy={size / 2}
			{r}
			fill="none"
			stroke="rgb(232 169 75 / 0.22)"
			stroke-width={stroke}
			stroke-dasharray={arc(softFrac, 1)}
			stroke-dashoffset={-softFrac * c}
		/>
		<defs>
			<linearGradient id={gid} x1="0" y1="0" x2="1" y2="1">
				<stop offset="0%" stop-color="#f6e7c3" />
				<stop offset="100%" stop-color={inSoft ? '#e8a94b' : '#c29f5d'} />
			</linearGradient>
		</defs>
		<circle
			cx={size / 2}
			cy={size / 2}
			{r}
			fill="none"
			stroke="url(#{gid})"
			stroke-width={stroke}
			stroke-linecap="round"
			stroke-dasharray={arc(0, frac)}
			class="transition-[stroke-dasharray] duration-700 ease-out"
		/>
	</svg>
	<div class="absolute inset-0 flex flex-col items-center justify-center text-center">
		<span class="text-[11px] font-semibold tracking-[0.2em] text-night-300 uppercase">5★ pity</span>
		<span class="font-display text-5xl leading-none text-gold-200 tabular-nums">
			{exact ? '' : '≥'}{pity}
		</span>
		<span class="mt-1 text-xs text-night-400">of {hard}</span>
	</div>
</div>
