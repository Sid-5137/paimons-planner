<script lang="ts">
	import ItemIcon from './ItemIcon.svelte';
	import Pips from './Pips.svelte';
	import PityRing from './PityRing.svelte';
	import { outcomeLabel, outcomeTone, pityHint, timeLeft, fiftyLabel } from '$lib/format';
	import type { TrackView } from '$lib/types';

	interface Props {
		t: TrackView;
		uid: string;
		onTarget: (bannerId: string, target: string | null) => void;
		onOverride: (body: {
			history_complete: boolean;
			guarantee: 'yes' | 'no' | null;
			radiance: number | null;
		}) => void;
	}

	let { t, uid, onTarget, onOverride }: Props = $props();
	let editing = $state(false);
	let showAnomalies = $state(false);

	// Draft values for the "starting state" editor.
	let draftComplete = $state(false);
	let draftGuarantee = $state<'' | 'yes' | 'no'>('');
	let draftRadiance = $state<string>('');

	function openEditor() {
		draftComplete = t.override.history_complete;
		draftGuarantee = t.override.guarantee ?? '';
		draftRadiance = t.override.radiance === null ? '' : String(t.override.radiance);
		editing = true;
	}

	function save() {
		onOverride({
			history_complete: draftComplete,
			guarantee: draftGuarantee || null,
			radiance: draftRadiance === '' ? null : Number(draftRadiance)
		});
		editing = false;
	}

	const pity4Left = $derived(Math.max(1, t.hard_pity4 - t.pity4));
	const usesTarget = $derived(t.track === 'weapon' || t.track === 'chronicled');
	const hasUnknowns = $derived(
		!t.pity5_exact ||
			t.guarantee === 'unknown' ||
			(t.radiance !== null && t.radiance.value === null)
	);

	const toneClass = {
		good: 'ring-won text-won',
		bad: 'ring-lost text-lost',
		sure: 'ring-guaranteed text-guaranteed',
		neutral: 'ring-night-400 text-night-300'
	};
</script>

<article class="panel flex min-w-0 flex-col">
	<!-- Header: banner name, featured 5★, time left -->
	<header
		class="flex items-start justify-between gap-3 rounded-t-[var(--radius-card)] border-b border-trim/20 bg-linear-to-r from-night-600/30 to-transparent px-5 py-4"
	>
		<div class="min-w-0">
			<h2 class="text-xl">{t.label}</h2>
			{#if t.banners.length}
				<p class="truncate text-sm text-night-300">
					{t.banners.map((b) => b.name ?? 'Current banner').join(' · ')}
				</p>
			{:else if t.track === 'standard'}
				<p class="text-sm text-night-300">Wanderlust Invocation · always available</p>
			{:else if t.track === 'beginner'}
				<p class="text-sm text-night-300">Beginners' Wish · 20 pulls per account</p>
			{:else}
				<p class="text-sm text-night-400">No banner running right now</p>
			{/if}
		</div>
		{#if t.banners.length}
			<div class="flex shrink-0 flex-col items-end gap-2">
				<div class="flex -space-x-2">
					{#each t.banners.flatMap((b) => b.featured5).slice(0, 4) as item (item.name)}
						<div class="rounded-full ring-[1.5px] ring-trim">
							<ItemIcon name={item.name} icon={item.icon} rarity={5} size={38} round />
						</div>
					{/each}
				</div>
				<span class="chip border border-trim/35 bg-night-950/50 text-night-200"
					>{timeLeft(t.banners[0].days_left)}</span
				>
			</div>
		{/if}
	</header>

	{#if t.track === 'beginner'}
		<!-- A one-time 20-pull banner: progress matters, pity doesn't. -->
		<div class="px-5 py-5">
			<div class="mb-2 flex items-baseline justify-between text-sm">
				<span class="text-gold-200">
					{t.total_pulls >= 20 ? 'Completed' : 'In progress'}
				</span>
				<span class="text-night-300 tabular-nums">{Math.min(t.total_pulls, 20)} of 20 used</span>
			</div>
			<div class="h-2.5 overflow-hidden rounded-full border border-trim/40 bg-[#0f1326]">
				<div
					class="h-full rounded-full bg-linear-to-r from-gold-600 to-gold-300 shadow-[0_0_10px_rgb(246_212_136/0.45)]"
					style="width:{Math.min(100, (t.total_pulls / 20) * 100)}%"
				></div>
			</div>
		</div>
	{:else}
		<div class="grid gap-5 px-5 py-5 sm:grid-cols-[auto_1fr] sm:items-center">
			<div class="mx-auto">
				<PityRing pity={t.pity5} soft={t.soft_pity5} hard={t.hard_pity5} exact={t.pity5_exact} />
			</div>

			<div class="flex flex-col gap-4">
				<p class="text-sm leading-snug text-gold-200">{pityHint(t)}</p>

				{#if t.guarantee !== null}
					<div class="flex flex-wrap items-center gap-2">
						<span class="eyebrow">Next 5★</span>
						{#if t.guarantee === 'yes'}
							<span class="chip bg-guaranteed/15 text-guaranteed ring-1 ring-guaranteed/40">
								Guaranteed featured
							</span>
						{:else if t.guarantee === 'no'}
							<span class="chip bg-night-950/50 text-night-200 ring-1 ring-trim/35">
								{fiftyLabel(t.track)} chance
							</span>
						{:else}
							<button class="chip bg-lost/10 text-lost ring-1 ring-lost/40" onclick={openEditor}>
								Unknown · set it
							</button>
						{/if}
					</div>
				{/if}

				{#if t.radiance}
					<div class="flex flex-wrap items-center gap-3">
						<span class="eyebrow">Capturing Radiance</span>
						<Pips
							value={t.radiance.value}
							max={t.radiance.max}
							possible={t.radiance.possible}
							label="Capturing Radiance counter"
						/>
						<span class="text-xs text-night-300">
							{#if t.radiance.value === null}
								somewhere {t.radiance.possible[0]}–{t.radiance.possible.at(-1)}
							{:else if t.radiance.value >= t.radiance.max}
								next 50/50 is a sure win
							{:else}
								{t.radiance.value} of {t.radiance.max}
							{/if}
						</span>
					</div>
				{/if}

				{#if usesTarget}
					<div class="flex flex-col gap-2">
						<div class="flex flex-wrap items-center gap-3">
							<span class="eyebrow">
								{t.track === 'weapon' ? 'Epitomized Path' : 'Chronicled Path'}
							</span>
							<Pips value={t.fate_points} max={t.fate_points_max ?? 1} label="Fate points" />
							<span class="text-xs text-night-300">
								{t.fate_points === null
									? 'set your target to track fate points'
									: `${t.fate_points}/${t.fate_points_max} fate point`}
							</span>
						</div>
						{#each t.banners as b (b.id)}
							<label class="flex items-center gap-2 text-sm">
								<span class="text-night-300">Target</span>
								<select
									class="input max-w-64 py-1.5 text-sm {b.target ? '' : 'border-gold-400/60'}"
									value={b.target ?? ''}
									onchange={(e) => onTarget(b.id, e.currentTarget.value || null)}
								>
									<option value="">— choose your charted item —</option>
									{#each b.featured5 as item (item.name)}
										<option value={item.name}>{item.name}</option>
									{/each}
								</select>
							</label>
						{/each}
					</div>
				{/if}

				<!-- 4★ pity: ten segments -->
				<div>
					<div class="mb-1.5 flex items-baseline justify-between text-xs">
						<span class="eyebrow">4★ pity</span>
						<span class="text-night-300 tabular-nums">
							{t.pity4_exact ? '' : '≥'}{t.pity4}/{t.hard_pity4} · 4★ within {pity4Left}
						</span>
					</div>
					<div class="grid grid-cols-10 gap-1">
						{#each Array.from({ length: t.hard_pity4 }, (_, i) => i) as i (i)}
							<span
								class="h-2 rounded-full {i < t.pity4
									? 'bg-linear-to-r from-r4-deep to-r4 shadow-[0_0_6px_rgb(154_120_196/0.5)]'
									: 'bg-[#0f1326] ring-1 ring-trim/20'}"
							></span>
						{/each}
					</div>
				</div>
			</div>
		</div>
	{/if}

	<!-- Recent 5★ -->
	<div class="border-t border-trim/15 px-5 py-4">
		<div class="mb-3 flex items-center justify-between">
			<span class="eyebrow">Recent 5★</span>
			<a href="/u/{uid}/history?track={t.track}" class="text-xs text-gold-400 hover:text-gold-200">
				{t.total_pulls}
				{t.total_pulls === 1 ? 'pull' : 'pulls'} · history →
			</a>
		</div>
		{#if t.five_stars.length}
			<div class="flex flex-wrap gap-x-3 gap-y-3">
				{#each t.five_stars.slice(0, 8) as w (w.id)}
					{@const tone = outcomeTone(w.outcome)}
					<div class="flex w-14 shrink-0 flex-col items-center gap-1" title="{w.name} · {w.time}">
						<div class="rounded-xl ring-2 {toneClass[tone]}">
							<ItemIcon name={w.name} icon={w.icon} rarity={5} size={48} />
						</div>
						<span class="text-sm font-semibold text-gold-200 tabular-nums">{w.pity ?? '?'}</span>
						<span class="text-[10px] leading-tight {toneClass[tone].split(' ')[1]}">
							{outcomeLabel(w.outcome, t.track)}
						</span>
					</div>
				{/each}
			</div>
		{:else}
			<p class="text-sm text-night-400">No 5★ yet in your imported history.</p>
		{/if}
	</div>

	{#if hasUnknowns || t.anomalies.length || editing}
		<footer
			class="rounded-b-[var(--radius-card)] border-t border-trim/15 bg-night-950/35 px-5 py-3 text-xs"
		>
			{#if t.anomalies.length}
				<button
					class="mb-2 text-lost hover:underline"
					onclick={() => (showAnomalies = !showAnomalies)}
				>
					⚠ {t.anomalies.length} data {t.anomalies.length === 1 ? 'issue' : 'issues'} found
				</button>
				{#if showAnomalies}
					<ul class="mb-2 list-disc space-y-1 pl-5 text-night-300">
						{#each t.anomalies as a, i (i)}<li>{a}</li>{/each}
					</ul>
				{/if}
			{/if}
			{#if editing}
				<div class="flex flex-col gap-3 py-1">
					<p class="text-night-300">
						Your history only goes back about a year. Tell us what happened before it, if you know.
					</p>
					<label class="flex items-center gap-2 text-night-200">
						<input type="checkbox" bind:checked={draftComplete} class="accent-gold-400" />
						My first ever wish on this banner type is in the imported history
					</label>
					{#if t.guarantee !== null}
						<label class="flex items-center gap-2">
							<span class="w-40 text-night-300">Guaranteed at the start?</span>
							<select class="input max-w-40 py-1 text-xs" bind:value={draftGuarantee}>
								<option value="">I don't know</option>
								<option value="yes">Yes</option>
								<option value="no">No</option>
							</select>
						</label>
					{/if}
					{#if t.radiance}
						<label class="flex items-center gap-2">
							<span class="w-40 text-night-300">Radiance counter at the start</span>
							<select class="input max-w-40 py-1 text-xs" bind:value={draftRadiance}>
								<option value="">I don't know</option>
								{#each [0, 1, 2, 3] as v (v)}<option value={String(v)}>{v}</option>{/each}
							</select>
						</label>
					{/if}
					<div class="flex gap-2">
						<button class="btn btn-gold px-4 py-1.5 text-xs" onclick={save}>Save</button>
						<button class="btn btn-ghost px-4 py-1.5 text-xs" onclick={() => (editing = false)}>
							Cancel
						</button>
					</div>
				</div>
			{:else if hasUnknowns}
				<button class="text-night-300 hover:text-gold-200" onclick={openEditor}>
					Some values are unknown because your history starts mid-way. <span
						class="text-gold-400 underline">Fill in what you know</span
					>
				</button>
			{/if}
		</footer>
	{/if}
</article>
