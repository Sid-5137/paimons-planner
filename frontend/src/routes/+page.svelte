<script lang="ts">
	import { goto } from '$app/navigation';
	import { session } from '$lib/session.svelte';

	$effect(() => {
		if (session.loaded && session.current) {
			goto(`/u/${session.current.uid}`, { replaceState: true });
		}
	});

	const features = [
		{
			title: 'Pity & guarantees',
			body: 'Exact 5★ and 4★ pity on every banner, and whether your next 5★ is guaranteed.'
		},
		{
			title: 'Capturing Radiance',
			body: 'We follow the hidden counter from your history, so you know when the game owes you a win.'
		},
		{
			title: 'Real odds',
			body: 'Your chance of getting a character or weapon by banner end, from your primos and pity.'
		}
	];
</script>

<svelte:head><title>Paimon's Planner</title></svelte:head>

{#if !session.loaded || session.current}
	<div class="flex justify-center py-24 text-night-400">Loading…</div>
{:else}
	<section class="mx-auto max-w-3xl py-10 text-center sm:py-16">
		<p class="mb-4 text-xs font-semibold tracking-[0.3em] text-gold-400 uppercase">
			Genshin Impact wish planner
		</p>
		<h1 class="text-4xl leading-tight sm:text-6xl">Know your pity.<br />Plan your pulls.</h1>
		<p class="mx-auto mt-5 max-w-xl text-night-300">
			Bring in your wish history and see where you stand on every banner, and how likely you are to
			get the character you're saving for.
		</p>
		<div class="mt-8 flex flex-wrap justify-center gap-3">
			<a href="/import" class="btn btn-gold px-7 py-3 text-base">Import my wishes</a>
			<a href="/import?method=file" class="btn btn-ghost px-6 py-3 text-base"
				>I have an export file</a
			>
		</div>
		<p class="mt-4 text-xs text-night-400">
			Read-only. Your wish link is used once to fetch your history and is never stored.
		</p>
	</section>

	<div class="divider mx-auto my-6 max-w-md">◆</div>

	<section class="grid gap-4 sm:grid-cols-3">
		{#each features as f (f.title)}
			<div class="panel p-6">
				<h3 class="mb-2 text-lg">{f.title}</h3>
				<p class="text-sm text-night-300">{f.body}</p>
			</div>
		{/each}
	</section>
{/if}
