<script lang="ts">
	import ItemIcon from './ItemIcon.svelte';
	import { elementColor } from '$lib/format';
	import type { TeamView } from '$lib/types';

	interface Props {
		team: TeamView;
		title?: string;
		highlight?: string[];
		compact?: boolean;
	}

	let { team, title, highlight = [], compact = false }: Props = $props();
	const tone = $derived(
		team.score >= 90 ? 'text-r5' : team.score >= 75 ? 'text-gold-200' : 'text-night-200'
	);
</script>

<article class="panel p-4">
	<div class="flex items-center justify-between gap-3">
		<div class="min-w-0">
			{#if title}<p class="text-xs tracking-wider text-night-400 uppercase">{title}</p>{/if}
			<span class="chip bg-night-700/80 text-gold-200">{team.label}</span>
		</div>
		<div class="text-right">
			<p class="font-display text-3xl leading-none tabular-nums {tone}">{team.score}</p>
			<p class="text-[10px] text-night-400">team score</p>
		</div>
	</div>

	<div class="mt-3 grid grid-cols-4 gap-2">
		{#each team.members as m (m.name)}
			<div class="flex flex-col items-center gap-1 text-center">
				<div
					class="rounded-xl {highlight.includes(m.name)
						? 'ring-2 ring-guaranteed'
						: m.owned || m.trial
							? ''
							: 'ring-2 ring-gold-400/70'}"
				>
					<ItemIcon name={m.name} icon={m.icon} rarity={m.rarity} size={compact ? 44 : 52} />
				</div>
				<span class="flex items-center gap-1 text-[11px] leading-tight text-night-200">
					<span
						class="h-1.5 w-1.5 shrink-0 rounded-full"
						style="background:{elementColor[m.element ?? ''] ?? '#888'}"
					></span>
					<span class="line-clamp-1">{m.name}</span>
				</span>
				{#if m.trial}<span class="text-[10px] text-hydro">trial</span>
				{:else if !m.owned}<span class="text-[10px] text-gold-400">not owned</span>
				{:else if m.target_level}<span class="text-[10px] text-gold-300 tabular-nums"
						>Lv {m.level ?? 1} → {m.target_level}</span
					>
				{:else if m.level}<span class="text-[10px] text-night-400 tabular-nums">Lv {m.level}</span
					>{/if}
			</div>
		{/each}
	</div>

	{#if !compact}
		<ul class="mt-3 space-y-1 text-xs">
			{#each team.pros as p, i (i)}<li class="text-guaranteed">✓ {p}</li>{/each}
			{#each team.cons as c, i (i)}<li class="text-lost">! {c}</li>{/each}
		</ul>
	{/if}
</article>
