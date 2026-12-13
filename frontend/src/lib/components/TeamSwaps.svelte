<script lang="ts">
	import type { TeamSwap } from '$lib/types';

	let { swaps }: { swaps: TeamSwap[] } = $props();
</script>

{#if swaps.length}
	<p class="text-sm font-semibold text-night-100">Swaps that would help</p>
	{#each swaps as s (s.out + s.in)}
		<div class="rounded-xl border border-trim/15 bg-night-950/30 p-3">
			<p class="flex items-center gap-2 text-sm text-night-200">
				<span class="min-w-0 flex-1"
					><b class="text-night-100">{s.out}</b> → <b class="text-gold-200">{s.in}</b>
					<span class="text-night-400">({s.after.label})</span></span
				>
				<span class="font-display text-lg text-guaranteed tabular-nums">+{s.delta}</span>
			</p>
		</div>
	{/each}
{:else}
	<p class="text-sm text-night-300">No single swap from your characters makes this team better.</p>
{/if}
