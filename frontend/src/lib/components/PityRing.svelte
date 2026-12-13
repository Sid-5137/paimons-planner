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
		<!-- dark track between two thin gold rims -->
		<circle cx={size / 2} cy={size / 2} {r} fill="none" stroke="#0f1326" stroke-width={stroke} />
		<circle
			cx={size / 2}
			cy={size / 2}
			r={r + stroke / 2 + 1.5}
			fill="none"
			stroke="rgb(211 188 142 / 0.4)"
		/>
		<circle
			cx={size / 2}
			cy={size / 2}
			r={r - stroke / 2 - 4}
			fill="none"
			stroke="rgb(211 188 142 / 0.16)"
			stroke-dasharray="2 5"
		/>
		<!-- soft-pity zone marker -->
		<circle
			cx={size / 2}
			cy={size / 2}
			{r}
			fill="none"
			stroke="rgb(241 197 112 / 0.2)"
			stroke-width={stroke}
			stroke-dasharray={arc(softFrac, 1)}
			stroke-dashoffset={-softFrac * c}
		/>
		<defs>
			<linearGradient id={gid} x1="0" y1="0" x2="1" y2="1">
				<stop offset="0%" stop-color="#b98a44" />
				<stop offset="100%" stop-color={inSoft ? '#ffd98a' : '#f6d488'} />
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
			style="filter: drop-shadow(0 0 5px rgb(246 212 136 / 0.45))"
			class="transition-[stroke-dasharray] duration-700 ease-out"
		/>
	</svg>
	<div class="absolute inset-0 flex flex-col items-center justify-center text-center">
		<span class="eyebrow">5★ pity</span>
		<span class="mt-0.5 font-display text-5xl leading-none text-night-100 tabular-nums">
			{exact ? '' : '≥'}{pity}
		</span>
		<span class="mt-1 text-xs text-night-400">of {hard}</span>
	</div>
</div>
