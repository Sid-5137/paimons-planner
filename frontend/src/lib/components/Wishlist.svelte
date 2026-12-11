<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { pct, shortDate } from '$lib/format';
	import CharacterPicker from './CharacterPicker.svelte';
	import ItemIcon from './ItemIcon.svelte';
	import type { CatalogCharacter, PlanResult, Schedule, WhatIf, WishlistItem } from '$lib/types';

	interface Props {
		uid: string;
		budget: { primogems: number; fates: number; starglitter: number; daily: number };
		characterStart: { pity: number; guaranteed: boolean; radiance: number };
	}

	let { uid, budget, characterStart }: Props = $props();

	let items = $state<WishlistItem[]>([]);
	let schedule = $state<Schedule | null>(null);
	let catalog = $state<CatalogCharacter[]>([]);
	let odds = $state<Record<number, PlanResult>>({});
	// How each wished-for character would change your best team (null: no roster synced).
	let fit = $state<Record<string, WhatIf | null>>({});

	$effect(() => {
		for (const item of items) {
			if (item.kind !== 'character' || !item.released || item.name in fit) continue;
			fit[item.name] = null;
			api
				.whatIf(uid, [item.name])
				.then((w) => (fit[item.name] = w))
				.catch(() => {});
		}
	});

	function fitText(w: WhatIf): string {
		if (!w.after) return '';
		if (w.delta > 0)
			return `Best team +${w.delta}${w.replaces.length ? `, replacing ${w.replaces.join(', ')}` : ''}`;
		return w.delta === 0 ? "Doesn't change your best team" : 'Weaker than your current best team';
	}
	let adding = $state(false);
	let error = $state<string | null>(null);

	let name = $state('');
	let future = $state(false);
	let copies = $state(0);
	let target = $state('');
	let customDate = $state('');

	$effect(() => {
		const current = uid;
		Promise.all([api.wishlist(current), api.schedule(current), api.catalogCharacters()])
			.then(([w, s, c]) => {
				if (current !== uid) return;
				items = w;
				schedule = s;
				catalog = c.filter((ch) => ch.rarity >= 4);
			})
			.catch((e) => (error = e instanceof ApiError ? e.message : 'Could not load the wishlist.'));
	});

	const featured = $derived(
		(schedule?.current ?? [])
			.filter((b) => b.gacha_type === '301' || b.gacha_type === '400')
			.flatMap((b) => [...b.featured5, ...b.featured4].map((i) => i.name))
			.filter((n, i, all) => all.indexOf(n) === i)
	);

	// Target choices: end of current banners, then projected phases of the next versions.
	const targets = $derived.by(() => {
		const out: { key: string; label: string; date: string }[] = [];
		const cur = schedule?.current.find((b) => b.gacha_type === '301');
		if (cur)
			out.push({ key: 'now', label: `This banner (ends ${shortDate(cur.end)})`, date: cur.end });
		for (const v of schedule?.projected ?? []) {
			const tag = v.announced ? '' : ' (expected)';
			out.push({
				key: `${v.version}-1`,
				label: `${v.version} phase 1${tag} · ~${shortDate(v.phase1_start)}`,
				date: v.phase1_start
			});
			out.push({
				key: `${v.version}-2`,
				label: `${v.version} phase 2${tag} · ~${shortDate(v.phase2_start)}`,
				date: v.phase2_start
			});
		}
		return out;
	});

	async function add() {
		error = null;
		const t = targets.find((x) => x.key === target);
		const date =
			target === 'custom' ? (customDate ? `${customDate} 18:00:00` : null) : (t?.date ?? null);
		const label = target === 'custom' ? 'Your date' : (t?.label.split(' · ')[0] ?? null);
		try {
			const entry = await api.addWish(uid, {
				name,
				copies: copies + 1,
				target_label: label,
				target_date: date,
				future
			});
			items = [...items, entry].sort((a, b) =>
				(a.target_date ?? '').localeCompare(b.target_date ?? '')
			);
			adding = false;
			name = '';
			future = false;
			copies = 0;
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not add it.';
		}
	}

	// Removing takes two taps: there's no undo.
	let removing = $state<number | null>(null);
	let removingTimer: ReturnType<typeof setTimeout>;
	async function remove(id: number) {
		clearTimeout(removingTimer);
		if (removing !== id) {
			removing = id;
			removingTimer = setTimeout(() => (removing = null), 4000);
			return;
		}
		removing = null;
		error = null;
		try {
			await api.removeWish(uid, id);
			items = items.filter((i) => i.id !== id);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not remove it. Try again.';
		}
	}

	// Odds for every entry, with the planner's current budget. Recomputed when inputs change.
	let debounce: ReturnType<typeof setTimeout>;
	$effect(() => {
		const list = items;
		const b = { ...budget };
		const start = { ...characterStart };
		clearTimeout(debounce);
		debounce = setTimeout(async () => {
			const next: Record<number, PlanResult> = {};
			for (const item of list) {
				const days = Math.max(0, Math.floor(item.days_left ?? 0));
				try {
					next[item.id] = await api.plan({
						goal: item.kind === 'weapon' ? 'weapon' : 'character',
						copies: item.kind === 'character' ? item.copies : 1,
						weapon_copies: item.kind === 'weapon' ? item.copies : 1,
						character_start: start,
						budget: {
							primogems: b.primogems,
							fates: b.fates,
							starglitter: b.starglitter,
							daily_primogems: b.daily,
							days
						}
					});
				} catch {
					/* leave it blank */
				}
			}
			odds = next;
		}, 300);
		return () => clearTimeout(debounce);
	});

	function advice(r: PlanResult, item: WishlistItem): string {
		const need = r.pulls_for['90'];
		const gap = need - r.available_pulls;
		if (gap <= 0) return 'On track, even with bad luck.';
		const days = Math.max(1, Math.floor(item.days_left ?? 1));
		const perDay = Math.ceil((gap * 160) / days);
		return `Short ${gap} pulls for 90%: save about ${perDay} more primogems a day, or skip banners until then.`;
	}
</script>

<section class="panel p-5">
	<div class="flex flex-wrap items-center justify-between gap-3">
		<div>
			<h2 class="text-lg">Saving for</h2>
			<p class="text-xs text-night-400">
				Characters you want later. Future dates follow the 42-day version cycle; who's on a banner
				is only known once HoYoverse announces it.
			</p>
		</div>
		<button class="btn btn-ghost" onclick={() => (adding = !adding)}>
			{adding ? 'Cancel' : '+ Add'}
		</button>
	</div>

	{#if adding}
		<div
			class="mt-4 grid gap-3 rounded-xl bg-white/[0.03] p-4 sm:grid-cols-[auto_1fr_auto] sm:items-end"
		>
			<div class="sm:col-span-3">
				<CharacterPicker characters={catalog} {featured} bind:name bind:future />
			</div>
			<label>
				<span class="label">Copies</span>
				<select class="input" bind:value={copies}>
					{#each [0, 1, 2, 3, 4, 5, 6] as c (c)}<option value={c}>C{c}</option>{/each}
				</select>
			</label>
			<label>
				<span class="label">When</span>
				<select class="input" bind:value={target}>
					<option value="">— choose —</option>
					{#each targets as t (t.key)}<option value={t.key}>{t.label}</option>{/each}
					<option value="custom">Pick a date…</option>
				</select>
				{#if target === 'custom'}
					<input class="input mt-2" type="date" bind:value={customDate} />
				{/if}
			</label>
			<button class="btn btn-gold" disabled={!name || !target} onclick={add}>Add</button>
		</div>
	{/if}

	{#if error}<p class="mt-3 text-sm text-lost">{error}</p>{/if}

	{#if items.length}
		<ul class="mt-4 space-y-3">
			{#each items as item (item.id)}
				{@const r = odds[item.id]}
				<li class="rounded-xl bg-white/[0.03] px-4 py-3">
					<div class="flex items-center gap-3">
						<ItemIcon name={item.name} icon={item.icon} rarity={item.rarity ?? 5} size={44} />
						<div class="min-w-0 flex-1">
							<p class="font-display text-lg leading-snug text-gold-200">
								{item.name}
								<span class="text-sm text-night-300">C{item.copies - 1}</span>
							</p>
							<p class="text-xs text-night-400">
								{#if !item.released}<span class="text-gold-300">Not out yet · </span>{/if}
								{item.target_label ?? 'Any time'}{item.target_date
									? ` · ${Math.max(0, Math.floor(item.days_left ?? 0))} days away`
									: ''}
							</p>
						</div>
						{#if r}
							<div class="shrink-0 text-right">
								<p
									class="font-display text-3xl leading-none tabular-nums {r.probability >= 0.75
										? 'text-guaranteed'
										: r.probability >= 0.4
											? 'text-gold-200'
											: 'text-lost'}"
								>
									{pct(r.probability)}
								</p>
								<p class="text-[10px] text-night-400">{r.available_pulls} pulls by then</p>
							</div>
						{/if}
						<button
							class="-mr-2 grid h-11 min-w-9 shrink-0 place-items-center text-xs {removing ===
							item.id
								? 'font-semibold text-lost'
								: 'text-night-400 hover:text-lost'}"
							aria-label={removing === item.id
								? `Tap again to remove ${item.name}`
								: `Remove ${item.name}`}
							onclick={() => remove(item.id)}>{removing === item.id ? 'Remove?' : '✕'}</button
						>
					</div>
					{#if fit[item.name]?.after}
						{@const w = fit[item.name]!}
						<p class="mt-2 text-xs {w.delta > 0 ? 'text-guaranteed' : 'text-night-400'}">
							{fitText(w)}
						</p>
					{/if}
					{#if r}<p class="mt-1 text-xs text-night-300">{advice(r, item)}</p>{/if}
				</li>
			{/each}
		</ul>
	{:else if !adding}
		<p class="mt-3 text-sm text-night-400">
			Nothing yet. Add a character you're hoping for and we'll track whether you can afford them.
		</p>
	{/if}
</section>
