<script lang="ts">
	import ItemIcon from './ItemIcon.svelte';
	import type { ArtifactView } from '$lib/types';

	interface Props {
		piece: ArtifactView;
		detailed?: boolean; // show substats
	}

	let { piece, detailed = false }: Props = $props();

	const gradeTone: Record<string, string> = {
		S: 'bg-linear-to-b from-r5 to-r5-deep text-night-950',
		A: 'bg-gold-400/25 text-gold-200',
		B: 'bg-night-600 text-night-100',
		C: 'bg-lost/20 text-lost',
		D: 'bg-lost/30 text-lost'
	};

	function fmt(stat: string, value: number): string {
		const flat = stat.startsWith('flat') || stat === 'Elemental Mastery';
		return flat ? `${Math.round(value)}` : `${value.toFixed(1)}%`;
	}
</script>

<div
	class="flex items-start gap-2"
	title="{piece.set} · {piece.slot_name} · {piece.main} · +{piece.level}{piece.subs.length
		? '\n' + piece.subs.map((s) => `${s.stat} ${fmt(s.stat, s.value)}`).join('\n')
		: ''}"
>
	<div class="relative shrink-0">
		<ItemIcon name={piece.set} icon={piece.icon} rarity={piece.rarity} size={detailed ? 48 : 40} />
		{#if piece.grade}
			<span
				class="absolute -right-1 -bottom-1 flex h-5 w-5 items-center justify-center rounded-md font-display text-xs {gradeTone[
					piece.grade
				]}">{piece.grade}</span
			>
		{/if}
	</div>
	<div class="min-w-0 text-[11px] leading-tight">
		<p class="truncate {piece.main_ok === false ? 'text-lost' : 'text-night-100'}">
			{piece.main}{piece.main_ok === false ? ' ✗' : ''}
		</p>
		<p class="text-night-400">{piece.rarity}★ +{piece.level}</p>
		{#if detailed}
			<p class="mt-0.5 text-night-400">
				{#each piece.subs as s, i (i)}<span class={s.useful ? 'text-guaranteed' : ''}
						>{s.stat} {fmt(s.stat, s.value)}</span
					>{i < piece.subs.length - 1 ? ' · ' : ''}{/each}
			</p>
		{/if}
	</div>
</div>
