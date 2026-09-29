<script lang="ts">
	import { pct } from '$lib/format';

	interface Props {
		points: { pulls: number; p: number }[];
		marker: number;
	}

	let { points, marker }: Props = $props();

	let width = $state(600);
	const height = 240;
	const pad = { l: 40, r: 14, t: 14, b: 30 };
	let hover = $state<{ pulls: number; p: number } | null>(null);

	const maxX = $derived(Math.max(1, points.at(-1)?.pulls ?? 1));
	const x = (n: number) => pad.l + (n / maxX) * (width - pad.l - pad.r);
	const y = (p: number) => pad.t + (1 - p) * (height - pad.t - pad.b);

	const line = $derived(
		points.map((pt, i) => `${i ? 'L' : 'M'}${x(pt.pulls)},${y(pt.p)}`).join('')
	);
	const area = $derived(
		points.length ? `${line}L${x(points.at(-1)!.pulls)},${y(0)}L${x(points[0].pulls)},${y(0)}Z` : ''
	);
	const markerP = $derived(interp(marker));
	const ticks = $derived(niceTicks(maxX));

	function interp(n: number): number {
		if (!points.length) return 0;
		if (n >= maxX) return points.at(-1)!.p;
		for (let i = 1; i < points.length; i++) {
			if (points[i].pulls >= n) {
				const a = points[i - 1];
				const b = points[i];
				return a.p + ((b.p - a.p) * (n - a.pulls)) / Math.max(1, b.pulls - a.pulls);
			}
		}
		return points.at(-1)!.p;
	}

	function niceTicks(max: number): number[] {
		const step = [10, 20, 50, 100, 200, 500].find((s) => max / s <= 7) ?? 1000;
		const out = [];
		for (let v = 0; v <= max; v += step) out.push(v);
		return out;
	}

	function onMove(e: PointerEvent) {
		const rect = (e.currentTarget as SVGElement).getBoundingClientRect();
		const px = e.clientX - rect.left;
		const n = Math.round(((px - pad.l) / (width - pad.l - pad.r)) * maxX);
		if (n < 0 || n > maxX) {
			hover = null;
			return;
		}
		hover = { pulls: n, p: interp(n) };
	}
</script>

<div class="relative w-full" bind:clientWidth={width}>
	<svg
		{width}
		{height}
		role="img"
		aria-label="Chance of success by number of pulls"
		onpointermove={onMove}
		onpointerleave={() => (hover = null)}
	>
		<defs>
			<linearGradient id="prob-fill" x1="0" y1="0" x2="0" y2="1">
				<stop offset="0" stop-color="#d9bb7e" stop-opacity="0.35" />
				<stop offset="1" stop-color="#d9bb7e" stop-opacity="0" />
			</linearGradient>
		</defs>
		{#each [0.25, 0.5, 0.75, 1] as g (g)}
			<line x1={pad.l} x2={width - pad.r} y1={y(g)} y2={y(g)} stroke="rgb(255 255 255 / 0.06)" />
			<text x={pad.l - 6} y={y(g) + 4} text-anchor="end" class="fill-night-400 text-[10px]"
				>{g * 100}%</text
			>
		{/each}
		{#each ticks as t (t)}
			<text x={x(t)} y={height - 10} text-anchor="middle" class="fill-night-400 text-[10px]"
				>{t}</text
			>
		{/each}
		<path d={area} fill="url(#prob-fill)" />
		<path d={line} fill="none" stroke="#ecd5a0" stroke-width="2.5" stroke-linejoin="round" />

		{#if marker > 0}
			<line
				x1={x(Math.min(marker, maxX))}
				x2={x(Math.min(marker, maxX))}
				y1={pad.t}
				y2={y(0)}
				stroke="#6fcfbf"
				stroke-dasharray="4 4"
			/>
			<circle cx={x(Math.min(marker, maxX))} cy={y(markerP)} r="5" fill="#6fcfbf" />
		{/if}

		{#if hover}
			<line
				x1={x(hover.pulls)}
				x2={x(hover.pulls)}
				y1={pad.t}
				y2={y(0)}
				stroke="rgb(255 255 255 / 0.2)"
			/>
			<circle cx={x(hover.pulls)} cy={y(hover.p)} r="4" fill="#f6e7c3" />
		{/if}
	</svg>
	{#if hover}
		<div
			class="pointer-events-none absolute top-2 rounded-lg bg-night-950/90 px-2.5 py-1 text-xs text-gold-200 ring-1 ring-gold-400/30"
			style="left:{Math.min(width - 130, Math.max(0, x(hover.pulls) - 60))}px"
		>
			{hover.pulls} pulls → {pct(hover.p, 1)}
		</div>
	{/if}
	<p class="mt-1 text-center text-[11px] text-night-400">Pulls from now</p>
</div>
