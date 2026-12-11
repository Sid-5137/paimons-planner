<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import ItemIcon from './ItemIcon.svelte';
	import type { TeamsWith } from '$lib/types';

	interface Props {
		uid: string;
		name: string;
		/** Load straight away instead of waiting for the button. */
		auto?: boolean;
	}
	let { uid, name, auto = false }: Props = $props();

	let data = $state<TeamsWith | null>(null);
	let busy = $state(false);
	let error = $state<string | null>(null);

	$effect(() => {
		if (auto && !data && !busy && !error) load();
	});

	async function load() {
		busy = true;
		error = null;
		try {
			data = await api.teamsWith(uid, name);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not find teams.';
		} finally {
			busy = false;
		}
	}
</script>

<div class="mb-3">
	<p class="mb-1.5 font-semibold tracking-wider text-night-400 uppercase">Best teams with {name}</p>
	{#if !data}
		<button class="btn btn-ghost text-xs" disabled={busy} onclick={load}>
			{busy ? 'Finding teams…' : 'Show teams from your characters'}
		</button>
		{#if error}<p class="mt-1 text-lost">{error}</p>{/if}
	{:else if !data.teams.length}
		<p class="text-night-300">Level at least four characters to 20+ to get team ideas.</p>
	{:else}
		<ul class="space-y-2">
			{#each data.teams as t (t.members.map((m) => m.name).join())}
				<li class="rounded-xl bg-white/[0.03] p-2.5">
					<div class="flex items-center gap-2">
						<span class="flex -space-x-1.5">
							{#each t.members as m (m.name)}
								<span class="rounded-full ring-2 ring-night-900" title={m.name}>
									<ItemIcon name={m.name} icon={m.icon} rarity={m.rarity} size={28} round />
								</span>
							{/each}
						</span>
						<span class="min-w-0 flex-1 truncate text-night-100">{t.label}</span>
						<span class="font-display text-base text-gold-200 tabular-nums">{t.score}</span>
						{#if t.grade}<span class="text-[10px] font-semibold text-night-300">{t.grade}</span
							>{/if}
					</div>
					<p class="mt-1 text-night-400">
						{t.members.map((m) => m.name).join(' · ')}
					</p>
					<p class="mt-0.5 text-night-300">
						{name} here: <span class="text-gold-200">{t.role_here}</span>{t.carry !== name
							? ` (${t.carry} carries)`
							: ''}
					</p>
					{#if t.cons.length}<p class="mt-0.5 text-night-400">· {t.cons[0]}</p>{/if}
				</li>
			{/each}
		</ul>
	{/if}
</div>
