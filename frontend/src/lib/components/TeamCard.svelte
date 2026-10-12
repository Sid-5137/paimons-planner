<script lang="ts">
	import ItemIcon from './ItemIcon.svelte';
	import Icon from './Icon.svelte';
	import { elementColor } from '$lib/format';
	import type { TeamView } from '$lib/types';

	interface Props {
		team: TeamView;
		title?: string;
		highlight?: string[];
		compact?: boolean;
	}

	let { team, title, highlight = [], compact = false }: Props = $props();
	const tone = $derived(team.score >= 90 ? '#e8a94b' : team.score >= 75 ? '#f3d58f' : '#a2a9bc');
	// Score ring: a full circle is 100.
	const R = 19;
	const C = 2 * Math.PI * R;
	const dash = $derived((Math.min(100, Math.max(0, team.score)) / 100) * C);
</script>

<article class="panel flex flex-col p-4">
	<div class="flex items-start justify-between gap-3">
		<div class="min-w-0">
			{#if title}<p class="text-[11px] font-semibold tracking-[0.08em] text-night-400 uppercase">
					{title}
				</p>{/if}
			<p class="mt-1 font-display text-base font-semibold text-night-100">
				{team.label}
				{#if team.grade}<span
						class="ml-1.5 rounded-md px-1.5 py-0.5 align-middle text-[11px] font-bold {team.grade ===
							'S' || team.grade === 'A'
							? 'bg-gold-400/15 text-gold-200'
							: 'bg-white/[0.06] text-night-300'}"
						title="Team grade, on the same S–D scale as the build check">{team.grade}</span
					>{/if}
			</p>
		</div>
		<div class="relative grid h-12 w-12 shrink-0 place-items-center" title="Team score">
			<svg viewBox="0 0 48 48" class="absolute inset-0 -rotate-90" aria-hidden="true">
				<circle
					cx="24"
					cy="24"
					r={R}
					fill="none"
					stroke="rgb(255 255 255 / 0.07)"
					stroke-width="4"
				/>
				<circle
					cx="24"
					cy="24"
					r={R}
					fill="none"
					stroke={tone}
					stroke-width="4"
					stroke-linecap="round"
					stroke-dasharray="{dash} {C}"
				/>
			</svg>
			<span class="font-display text-base font-semibold tabular-nums" style="color:{tone}"
				>{team.score}</span
			>
		</div>
	</div>

	<div class="mt-3 grid grid-cols-4 gap-2">
		{#each team.members as m (m.name)}
			<div class="flex min-w-0 flex-col gap-1.5">
				<div
					class="relative rounded-xl {highlight.includes(m.name)
						? 'ring-2 ring-guaranteed ring-offset-2 ring-offset-night-850'
						: m.owned || m.trial
							? ''
							: 'ring-2 ring-gold-400/70 ring-offset-2 ring-offset-night-850'}"
				>
					<ItemIcon name={m.name} icon={m.icon} rarity={m.rarity} fluid />
					<span
						class="absolute top-1 left-1 h-2.5 w-2.5 rounded-full ring-2 ring-black/40"
						style="background:{elementColor[m.element ?? ''] ?? '#888'}"
						title={m.element ?? ''}
					></span>
					{#if m.trial || !m.owned || m.target_level || m.level}
						<span
							class="absolute inset-x-1 bottom-1 truncate rounded-md bg-black/60 px-1 py-0.5 text-center text-[10px] font-semibold tabular-nums {m.trial
								? 'text-hydro'
								: !m.owned
									? 'text-gold-300'
									: m.target_level
										? 'text-gold-200'
										: 'text-white/90'}"
						>
							{#if m.trial}Trial
							{:else if !m.owned}Not owned
							{:else if m.target_level}{m.level ?? 1} → {m.target_level}
							{:else}Lv {m.level}{/if}
						</span>
					{/if}
				</div>
				<span class="truncate text-center text-[11px] font-medium text-night-200">{m.name}</span>
			</div>
		{/each}
	</div>

	{#if !compact && (team.pros.length || team.cons.length)}
		<ul class="mt-3 space-y-1.5 border-t border-white/[0.06] pt-3 text-xs">
			{#each team.pros as p, i (i)}
				<li class="flex gap-2 text-night-200">
					<Icon name="check" size={14} class="mt-px text-guaranteed" stroke={2.4} />
					<span>{p}</span>
				</li>
			{/each}
			{#each team.cons as c, i (i)}
				<li class="flex gap-2 text-lost">
					<span class="mt-px grid h-3.5 w-3.5 shrink-0 place-items-center font-bold">!</span>
					<span>{c}</span>
				</li>
			{/each}
		</ul>
	{/if}
</article>
