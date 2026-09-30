<script lang="ts">
	import { goto } from '$app/navigation';
	import { session } from '$lib/session.svelte';
	import UidLookup from '$lib/components/UidLookup.svelte';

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
			<a href="/link" class="btn btn-gold px-7 py-3 text-base">Link my HoYoverse account</a>
			<a href="/import" class="btn btn-ghost px-6 py-3 text-base">Other ways to import</a>
		</div>
		<p class="mt-4 text-xs text-night-400">
			Read-only. {session.meta?.mode === 'hosted'
				? 'Your password passes through this site to HoYoverse once and is never saved.'
				: 'Your password goes only to HoYoverse and is never saved.'}
		</p>
		<div class="panel mx-auto mt-8 max-w-lg p-5 text-left">
			<p class="text-sm text-night-200">Just want to see your characters and teams?</p>
			<p class="mb-3 text-xs text-night-400">
				Type your UID: we read your in-game showcase (no login).
			</p>
			<UidLookup compact />
		</div>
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
