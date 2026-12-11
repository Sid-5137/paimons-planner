<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api';
	import { session } from '$lib/session.svelte';

	interface Props {
		compact?: boolean;
	}

	let { compact = false }: Props = $props();
	let uid = $state('');
	let busy = $state(false);
	let error = $state<string | null>(null);
	let hidden = $state(false);

	const valid = $derived(/^\d{9,10}$/.test(uid.trim()));

	async function lookUp(e: Event) {
		e.preventDefault();
		if (!valid) return;
		busy = true;
		error = null;
		hidden = false;
		try {
			const r = await api.lookupUid(uid.trim());
			if (r.characters === 0) {
				hidden = true; // (before refreshing: the home page would move on to the dashboard)
				return;
			}
			await session.refresh();
			await goto(`/u/${r.uid}/characters`);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not look that up.';
		} finally {
			busy = false;
		}
	}
</script>

<form class="flex flex-wrap items-end gap-2 {compact ? '' : 'justify-center'}" onsubmit={lookUp}>
	<label class="min-w-44 flex-1 {compact ? '' : 'max-w-56'} text-left">
		<span class="label">Your UID</span>
		<input
			class="input tabular-nums"
			inputmode="numeric"
			autocomplete="off"
			placeholder="e.g. 712345678"
			bind:value={uid}
		/>
	</label>
	<button class="btn btn-ghost" disabled={!valid || busy}>
		{busy ? 'Looking up…' : 'Show my characters'}
	</button>
</form>
{#if error}<p class="mt-2 text-sm text-lost">{error}</p>{/if}
{#if hidden}
	<p class="mt-2 text-sm text-gold-200">
		Your in-game showcase is empty or hidden. In the game open Profile → Edit Profile, add
		characters to the Character Showcase and turn on "Show Character Details", then try again in a
		couple of minutes.
	</p>
{/if}
