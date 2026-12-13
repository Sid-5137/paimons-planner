<script lang="ts">
	import Portrait from './Portrait.svelte';
	import type { TeamView } from '$lib/types';

	interface Props {
		team: TeamView;
		title?: string;
		highlight?: string[];
		compact?: boolean;
	}

	let { team, title, highlight = [], compact = false }: Props = $props();
</script>

<article class="panel flex flex-col p-4">
	<div class="flex items-center gap-3.5">
		<div class="relative shrink-0" title="Team score, out of 100">
			<span class="medallion h-14 w-14 text-xl leading-none tabular-nums">
				<span class="flex flex-col items-center">
					{team.score}
					<span class="mt-0.5 font-sans text-[8px] font-extrabold tracking-[0.12em] text-trim-soft"
						>SCORE</span
					>
				</span>
			</span>
			{#if team.grade}
				<span
					class="absolute -right-1.5 -bottom-1 grid h-6 w-6 place-items-center rounded-full bg-paper font-display text-[13px] font-bold text-paper-ink shadow-[0_0_0_2px_#1d2340]"
					title="Team grade, on the same S–D scale as the build check">{team.grade}</span
				>
			{/if}
		</div>
		<div class="min-w-0 flex-1">
			{#if title}<p class="eyebrow">{title}</p>{/if}
			<p class="mt-0.5 font-display text-lg leading-snug font-bold text-night-100">{team.label}</p>
		</div>
	</div>

	<div class="mt-4 grid grid-cols-4 gap-2">
		{#each team.members as m (m.name)}
			<div class="flex min-w-0 flex-col items-center gap-1 text-center">
				<Portrait
					name={m.name}
					icon={m.icon}
					rarity={m.rarity}
					element={m.element}
					strip={m.name}
					ring={highlight.includes(m.name)
						? 'ring-2 ring-guaranteed'
						: m.owned || m.trial
							? ''
							: 'ring-2 ring-gold-400/70'}
				/>
				{#if m.trial || !m.owned || m.target_level || m.level}
					<span
						class="text-[10.5px] leading-tight font-bold tabular-nums {m.trial
							? 'text-hydro'
							: !m.owned
								? 'text-gold-300'
								: m.target_level
									? 'text-gold-200'
									: 'text-night-400'}"
					>
						{#if m.trial}Trial
						{:else if !m.owned}Not owned
						{:else if m.target_level}Lv {m.level ?? 1} → {m.target_level}
						{:else}Lv {m.level}{/if}
					</span>
				{/if}
			</div>
		{/each}
	</div>

	{#if !compact && (team.pros.length || team.cons.length)}
		<ul class="diamonds well mt-4 space-y-2 p-3 text-[13px] leading-snug">
			{#each team.pros as p, i (i)}
				<li class="text-night-200">{p}</li>
			{/each}
			{#each team.cons as c, i (i)}
				<li class="text-lost before:!bg-lost">{c}</li>
			{/each}
		</ul>
	{/if}
</article>
