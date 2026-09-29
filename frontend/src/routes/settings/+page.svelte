<script lang="ts">
	import { api, ApiError, downloadExport } from '$lib/api';
	import { timeAgo } from '$lib/format';
	import { session } from '$lib/session.svelte';

	let confirming = $state<string | null>(null);
	let message = $state<string | null>(null);

	async function remove(uid: string) {
		try {
			await api.deleteAccount(uid);
			confirming = null;
			message = `Deleted all data for UID ${uid}.`;
			await session.refresh();
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'Delete failed.';
		}
	}

	async function exportUid(uid: string) {
		try {
			await downloadExport(uid);
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'Export failed.';
		}
	}
</script>

<svelte:head><title>Your data · Paimon's Planner</title></svelte:head>

<h1 class="text-3xl sm:text-4xl">Your data</h1>
<p class="mt-1 text-sm text-night-400">
	Export your wish history as a UIGF file (a backup that other trackers can read), or delete it.
</p>

{#if message}
	<div class="panel mt-4 px-5 py-3 text-sm text-gold-200">{message}</div>
{/if}

<div class="mt-6 space-y-4">
	{#each session.accounts as a (a.uid)}
		<div class="panel flex flex-wrap items-center justify-between gap-4 p-5">
			<div>
				<p class="font-display text-xl text-gold-200">UID {a.uid}</p>
				<p class="text-sm text-night-400">
					{a.region_label} · {a.wish_count.toLocaleString()} wishes · updated {timeAgo(
						a.last_import_at
					)}
				</p>
			</div>
			<div class="flex flex-wrap gap-2">
				<button class="btn btn-ghost" onclick={() => exportUid(a.uid)}>Export UIGF</button>
				{#if confirming === a.uid}
					<button class="btn bg-lost/90 text-night-950 hover:bg-lost" onclick={() => remove(a.uid)}>
						Yes, delete everything
					</button>
					<button class="btn btn-ghost" onclick={() => (confirming = null)}>Cancel</button>
				{:else}
					<button
						class="btn btn-ghost border-lost/40 text-lost"
						onclick={() => (confirming = a.uid)}
					>
						Delete
					</button>
				{/if}
			</div>
		</div>
	{:else}
		<div class="panel p-6 text-night-300">
			No wish history yet. <a href="/import" class="text-gold-400 underline">Import your wishes</a>
		</div>
	{/each}
</div>

<section class="panel mt-8 space-y-2 p-6 text-sm text-night-300">
	<h2 class="text-lg">Privacy</h2>
	<p>
		Your wish link contains a temporary key (it expires after about a day). We use it once to read
		your history from HoYoverse and never store or log it.
	</p>
	<p>
		What we keep: your UID and your wish records (item, time, banner). The wish history only covers
		the last 12 months, so importing now and then keeps older wishes safe here.
	</p>
</section>
