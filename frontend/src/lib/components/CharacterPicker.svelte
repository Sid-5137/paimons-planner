<script lang="ts">
	import { elementColor } from '$lib/format';
	import type { CatalogCharacter } from '$lib/types';
	import ItemIcon from './ItemIcon.svelte';

	interface Props {
		characters: CatalogCharacter[];
		/** Names on the current banners, shown first. */
		featured?: string[];
		name?: string;
		/** True when the player typed a character that isn't in the game yet. */
		future?: boolean;
	}

	let {
		characters,
		featured = [],
		name = $bindable(''),
		future = $bindable(false)
	}: Props = $props();

	let q = $state('');
	const NEWEST = 8;
	// As the server accepts for a character that isn't out yet (api/banners.py FUTURE_NAME).
	const FUTURE_NAME = /^[A-Za-z][A-Za-z .'-]{1,39}$/;

	const byName = (a: CatalogCharacter, b: CatalogCharacter) => a.name.localeCompare(b.name);

	// Any part of the name ("mizuki" finds Yumemizuki Mizuki), or an element or weapon type.
	function matches(c: CatalogCharacter, query: string): boolean {
		const t = query.toLowerCase();
		return (
			c.name.toLowerCase().includes(t) ||
			c.element?.toLowerCase() === t ||
			c.weapon_type?.toLowerCase() === t
		);
	}

	const sections = $derived.by(() => {
		const t = q.trim();
		if (t) {
			const found = characters
				.filter((c) => matches(c, t))
				.sort((a, b) => b.rarity - a.rarity || byName(a, b));
			return [{ title: found.length ? `${found.length} found` : 'No match', items: found }];
		}
		const onBanner = featured
			.map((n) => characters.find((c) => c.name === n))
			.filter((c): c is CatalogCharacter => !!c);
		const newest = characters
			.filter((c) => c.release)
			.sort((a, b) => (b.release ?? '').localeCompare(a.release ?? '') || byName(a, b))
			.slice(0, NEWEST);
		return [
			{ title: 'On the banners now', items: onBanner },
			{ title: 'Newest', items: newest },
			{ title: '5★ A–Z', items: characters.filter((c) => c.rarity === 5).sort(byName) },
			{ title: '4★ A–Z', items: characters.filter((c) => c.rarity === 4).sort(byName) }
		].filter((s) => s.items.length);
	});

	// Offer "not out yet" only when the search finds no one.
	const found = $derived(characters.some((c) => matches(c, q.trim())));
	const typed = $derived(q.trim().replace(/\s+/g, ' '));
	const chosen = $derived(characters.find((c) => c.name === name));

	function pick(n: string, isFuture = false) {
		name = n;
		future = isFuture;
		q = '';
	}
</script>

<div>
	<span class="label">Character</span>
	{#if name}
		<div class="flex items-center gap-3 rounded-xl bg-white/[0.04] px-3 py-2">
			<ItemIcon {name} icon={chosen?.icon ?? null} rarity={chosen?.rarity ?? 5} size={32} round />
			<span class="min-w-0 flex-1">
				<span class="block truncate text-sm text-night-100">{name}</span>
				<span class="block text-[10px] text-night-400"
					>{future
						? 'Not out yet: odds as for any featured 5★'
						: `${'★'.repeat(chosen?.rarity ?? 5)} · ${chosen?.element ?? ''}`}</span
				>
			</span>
			<button
				type="button"
				class="text-xs text-gold-400 hover:text-gold-300"
				onclick={() => pick('')}>Change</button
			>
		</div>
	{:else}
		<input
			class="input"
			placeholder="Search a name, element or weapon"
			aria-label="Search characters"
			bind:value={q}
		/>
		<div class="mt-2 max-h-72 overflow-y-auto rounded-xl border border-white/[0.06]">
			{#each sections as s (s.title)}
				<p
					class="sticky top-0 z-10 bg-night-900 px-3 py-1.5 text-[10px] font-semibold tracking-wider text-night-400 uppercase"
				>
					{s.title}
				</p>
				<ul class="grid grid-cols-2 gap-0.5 px-1 pb-1 sm:grid-cols-3">
					{#each s.items as c (c.name)}
						<li>
							<button
								type="button"
								class="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-white/[0.05]"
								onclick={() => pick(c.name)}
							>
								<ItemIcon name={c.name} icon={c.icon} rarity={c.rarity} size={28} round />
								<span class="min-w-0">
									<span class="block truncate text-sm text-night-100">{c.name}</span>
									<span class="flex items-center gap-1 text-[10px] text-night-400">
										<span
											class="h-1.5 w-1.5 rounded-full"
											style="background:{elementColor[c.element ?? ''] ?? 'currentColor'}"
										></span>
										{'★'.repeat(c.rarity)}
									</span>
								</span>
							</button>
						</li>
					{/each}
				</ul>
			{/each}
			{#if typed.length >= 2 && !found}
				<div class="border-t border-white/[0.06] p-3 text-xs text-night-300">
					{#if FUTURE_NAME.test(typed)}
						<p>
							Not out yet? Save for a character HoYoverse has announced, and their picture shows up
							once they're in the game.
						</p>
						<button
							type="button"
							class="btn btn-ghost mt-2 text-xs"
							onclick={() => pick(typed, true)}>Save for “{typed}”</button
						>
					{:else}
						<p>Use letters only for a character that isn't out yet.</p>
					{/if}
				</div>
			{/if}
		</div>
	{/if}
</div>
