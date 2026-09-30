<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';

	let message = $state('');
	let contact = $state('');
	let sending = $state(false);
	let sent = $state(false);
	let error = $state<string | null>(null);

	const from = $derived(page.url.searchParams.get('from') ?? '');
	// Only a path on this site: never a full URL or a javascript: link from a crafted address.
	const back = $derived(from.startsWith('/') && !/^\/[/\\]/.test(from) ? from : '/');

	async function send(e: Event) {
		e.preventDefault();
		sending = true;
		error = null;
		try {
			await api.feedback({ message: message.trim(), page: from.slice(0, 200), contact });
			sent = true;
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not send it. Try again later.';
		} finally {
			sending = false;
		}
	}
</script>

<svelte:head><title>Report a problem · Paimon's Planner</title></svelte:head>

<div class="mx-auto max-w-xl">
	<h1 class="text-3xl sm:text-4xl">Report a problem</h1>
	<p class="mt-1 text-sm text-night-400">
		Something wrong, confusing or missing? Tell us what you did and what you expected. Numbers that
		don't match the game are especially useful: say which ones.
	</p>

	{#if sent}
		<div class="panel mt-6 p-6">
			<p class="font-display text-xl text-gold-200">Thanks, got it!</p>
			<p class="mt-2 text-sm text-night-300">
				<a href={back} class="text-gold-400 underline">Back to where you were</a>
			</p>
		</div>
	{:else}
		<form class="panel mt-6 space-y-4 p-6" onsubmit={send}>
			<label class="block">
				<span class="label">What happened?</span>
				<textarea
					class="input h-40 resize-y"
					maxlength="2000"
					required
					bind:value={message}
					placeholder="e.g. My character banner pity says 56, but the game shows 58."></textarea>
			</label>
			<label class="block">
				<span class="label">How can we reach you? (optional)</span>
				<input
					class="input"
					maxlength="200"
					bind:value={contact}
					placeholder="Discord name, or leave empty"
				/>
			</label>
			<p class="text-xs text-night-400">Please don't include passwords, wish links or cookies.</p>
			{#if error}<p class="text-sm text-lost">{error}</p>{/if}
			<button class="btn btn-gold" disabled={sending || message.trim().length < 3}>
				{sending ? 'Sending…' : 'Send'}
			</button>
		</form>
	{/if}
</div>
