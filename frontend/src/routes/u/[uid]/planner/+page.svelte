<script lang="ts">
	import { page } from '$app/state';
	import { api, ApiError } from '$lib/api';
	import { dailyIncome, pct, timeAgo } from '$lib/format';
	import ProbabilityChart from '$lib/components/ProbabilityChart.svelte';
	import ItemIcon from '$lib/components/ItemIcon.svelte';
	import Wishlist from '$lib/components/Wishlist.svelte';
	import PullPlan from '$lib/components/PullPlan.svelte';
	import type { Balances, LiveStatus, Overview, PlanResult, TrackView } from '$lib/types';

	type Goal = 'character' | 'weapon' | 'character_then_weapon' | 'chronicled';
	const uid = $derived(page.params.uid ?? '');

	let overview = $state<Overview | null>(null);
	let goal = $state<Goal>('character');
	let constellation = $state(0); // C0 = 1 copy
	let refinement = $state(1); // R1 = 1 copy

	let primogems = $state(0);
	let fates = $state(0);
	let starglitter = $state(0);
	let income = $state<'mine' | 'f2p' | 'welkin' | 'custom'>('f2p');
	let myAvg = $state<number | null>(null);
	let diary = $state<LiveStatus['diary'] | null>(null);
	let earnedSince = $state<number | null>(null);
	let balances = $state<Balances | null>(null);
	let primoSource = $state<'log' | 'anchor' | null>(null);
	let savedAt = $state<string | null>(null);
	let customDaily = $state(100);
	let days = $state(0);
	let extra = $state(0);

	// Starting state, prefilled from the dashboard.
	let charPity = $state(0);
	let charGuaranteed = $state(false);
	let radiance = $state(0);
	let weaponPity = $state(0);
	let weaponGuaranteed = $state(false);
	let fatePoints = $state(0);
	let chronPity = $state(0);
	let chronFate = $state(0);
	let assumptions = $state<string[]>([]);

	let result = $state<PlanResult | null>(null);
	let error = $state<string | null>(null);

	const INCOME = { f2p: 90, welkin: 180 };
	const daily = $derived(
		income === 'custom' ? customDaily : income === 'mine' ? (myAvg ?? 0) : INCOME[income]
	);

	const whole = (v: number, max: number) => Math.min(max, Math.max(0, Math.floor(v || 0)));
	// What the odds are worked out with, whatever is (half) typed in the boxes.
	const budget = $derived({
		primogems: whole(primogems, 10_000_000),
		fates: whole(fates, 100_000),
		starglitter: whole(starglitter, 100_000),
		daily: whole(daily, 10_000)
	});
	const characterStart = $derived({
		pity: whole(charPity, 89),
		guaranteed: charGuaranteed,
		radiance
	});
	const weaponStart = $derived({ pity: whole(weaponPity, 79), guaranteed: weaponGuaranteed });

	// Your balance can't be read from HoYoLAB, so remember what you typed and add what the
	// traveler's diary says you've earned since.
	interface SavedBalance {
		primogems: number;
		fates: number;
		starglitter: number;
		saved_at: string;
		month: number | null;
		month_total: number | null;
	}
	const balanceKey = (u: string) => `pp.balance.${u}`;

	function readSaved(u: string): SavedBalance | null {
		try {
			const raw = localStorage.getItem(balanceKey(u));
			return raw ? (JSON.parse(raw) as SavedBalance) : null;
		} catch {
			return null;
		}
	}

	function saveBalance() {
		try {
			const b: SavedBalance = {
				primogems: Math.max(0, primogems || 0),
				fates: Math.max(0, fates || 0),
				starglitter: Math.max(0, starglitter || 0),
				saved_at: new Date().toISOString(),
				month: diary?.month ?? null,
				month_total: diary?.month_primogems ?? null
			};
			localStorage.setItem(balanceKey(uid), JSON.stringify(b));
			savedAt = b.saved_at;
		} catch {
			/* private mode: nothing to remember */
		}
	}

	// Typing here is for "what if" planning. A known balance (from the log, or one the player
	// explicitly saved) is never overwritten by keystrokes.
	let primoEdited = $state(false);
	function onPrimosInput() {
		if (balances?.primogems.value != null) primoEdited = true;
		else saveBalance();
	}

	function resetPrimos() {
		if (balances?.primogems.value != null) primogems = balances.primogems.value;
		primoEdited = false;
	}

	async function saveAsBalance() {
		try {
			await api.setBalance(uid, { primogems: Math.max(0, primogems || 0) });
			balances = await api.balance(uid);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not save your balance.';
			return;
		}
		primoSource = balances.primogems.source;
		primoEdited = false;
	}

	async function useLogTotal() {
		let bal: Balances;
		try {
			await api.clearBalance(uid, 'primogem');
			bal = await api.balance(uid);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not change your balance.';
			return;
		}
		balances = bal;
		if (bal.primogems.value != null) {
			primogems = bal.primogems.value;
			primoSource = bal.primogems.source;
			primoEdited = false;
		}
	}

	function restoreBalance(u: string) {
		const b = readSaved(u);
		if (!b) return;
		primogems = b.primogems;
		fates = b.fates;
		starglitter = b.starglitter;
		savedAt = b.saved_at;
		if (!diary || b.month_total === null || b.month === null || diary.month === null) return;
		let earned: number | null = null;
		if (b.month === diary.month) earned = diary.month_primogems - b.month_total;
		else if ((b.month % 12) + 1 === diary.month)
			earned = diary.last_month_primogems - b.month_total + diary.month_primogems;
		if (earned && earned > 0) {
			earnedSince = earned;
			primogems += earned;
			saveBalance(); // roll the baseline forward so it's never counted twice
		}
	}

	function prefill(o: Overview) {
		const find = (id: string) => o.tracks.find((t) => t.track === id) as TrackView | undefined;
		const c = find('character');
		const w = find('weapon');
		const ch = find('chronicled');
		const notes: string[] = [];
		if (c) {
			charPity = Math.min(89, c.pity5);
			charGuaranteed = c.guarantee === 'yes';
			if (c.guarantee === 'unknown')
				notes.push('character guarantee is unknown, so we assume a 50/50');
			if (c.radiance) {
				radiance = c.radiance.value ?? c.radiance.possible[0];
				if (c.radiance.value === null)
					notes.push(`Capturing Radiance counter assumed ${radiance} (lowest possible)`);
			}
			days = Math.floor(c.banners[0]?.days_left ?? 0);
		}
		if (w) {
			weaponPity = Math.min(79, w.pity5);
			weaponGuaranteed = w.guarantee === 'yes';
			fatePoints = w.fate_points ?? 0;
		}
		if (ch) {
			chronPity = Math.min(89, ch.pity5);
			chronFate = ch.fate_points ?? 0;
		}
		if (c && !c.pity5_exact) notes.push('character pity may be higher than shown');
		assumptions = notes;
	}

	// Nothing is worked out until the account's own numbers are in: "0%" from empty boxes would
	// only mislead.
	let ready = $state(false);

	function useBalance(bal: Balances | null) {
		balances = bal;
		// The transaction log beats anything remembered in this browser.
		if (bal?.primogems.value != null) {
			primogems = bal.primogems.value;
			primoSource = bal.primogems.source;
			earnedSince = null;
		}
	}

	$effect(() => {
		const current = uid;
		ready = false;
		error = null;
		result = null;
		primogems = fates = starglitter = 0;
		balances = primoSource = savedAt = earnedSince = null;
		primoEdited = false;
		// The saved balance and income first; HoYoLAB's latest as soon as it answers.
		Promise.all([
			api.overview(current),
			api.status(current, false).catch(() => null),
			api.balance(current, false).catch(() => null)
		])
			.then(([o, st, bal]) => {
				if (current !== uid) return;
				overview = o;
				prefill(o);
				diary = st?.diary ?? null;
				myAvg = dailyIncome(st?.diary);
				// Odds assume free-to-play income unless the player picks another: an average from
				// recent months is inflated by events (the owner's choice, 2026-11-10).
				restoreBalance(current);
				useBalance(bal);
				ready = true;
				api
					.balance(current)
					.then((fresh) => {
						if (current === uid && !primoEdited) useBalance(fresh);
					})
					.catch(() => {});
				api
					.status(current)
					.then((fresh) => {
						if (current !== uid || !fresh.diary) return;
						diary = fresh.diary;
						myAvg = dailyIncome(fresh.diary);
					})
					.catch(() => {});
			})
			.catch((e) => {
				if (current === uid)
					error = e instanceof ApiError ? e.message : 'Could not load your data.';
			});
	});

	// Recalculate on any change, debounced.
	let debounce: ReturnType<typeof setTimeout>;
	let latest = 0; // only the newest question's answer counts
	$effect(() => {
		if (!ready) return;
		const body = {
			goal,
			copies: goal === 'chronicled' ? 1 : constellation + 1,
			weapon_copies: refinement,
			character_start: {
				pity: whole(charPity, 89),
				guaranteed: charGuaranteed,
				radiance
			},
			weapon_start: {
				pity: whole(weaponPity, 79),
				guaranteed: weaponGuaranteed,
				fate_points: fatePoints
			},
			chronicled_start: {
				pity: whole(chronPity, 89),
				guaranteed: false,
				fate_points: chronFate
			},
			budget: {
				primogems: budget.primogems,
				fates: budget.fates,
				starglitter: budget.starglitter,
				daily_primogems: budget.daily,
				days: whole(days, 365),
				extra_primogems: whole(extra, 1_000_000)
			}
		};
		clearTimeout(debounce);
		debounce = setTimeout(async () => {
			const mine = ++latest;
			try {
				const r = await api.plan(body);
				if (mine !== latest) return;
				result = r;
				error = null;
			} catch (e) {
				if (mine === latest) error = e instanceof ApiError ? e.message : 'Could not calculate.';
			}
		}, 250);
		return () => clearTimeout(debounce);
	});

	const charBanners = $derived(
		overview?.tracks.find((t) => t.track === 'character')?.banners ?? []
	);
	const weaponBanner = $derived(overview?.tracks.find((t) => t.track === 'weapon')?.banners[0]);

	const verdict = $derived.by(() => {
		if (!result) return '';
		const p = result.probability;
		const need50 = result.pulls_for['50'];
		if (p >= 0.99) return "You're set. Even bad luck won't stop you.";
		if (p >= 0.9) return 'Very likely. You are in good shape.';
		if (p >= 0.6) return 'Likely, but not certain.';
		if (p >= 0.4) return "It's a coin flip.";
		const more = Math.max(0, need50 - result.available_pulls);
		return `Unlikely with this budget. About ${more} more pulls would get you to 50%.`;
	});

	const goals: { id: Goal; label: string }[] = [
		{ id: 'character', label: 'Character' },
		{ id: 'weapon', label: 'Weapon' },
		{ id: 'character_then_weapon', label: 'Character + weapon' },
		{ id: 'chronicled', label: 'Chronicled' }
	];
	const usesChar = $derived(goal === 'character' || goal === 'character_then_weapon');
	const usesWeapon = $derived(goal === 'weapon' || goal === 'character_then_weapon');
</script>

<svelte:head><title>Planner · Paimon's Planner</title></svelte:head>

<h1 class="page-title">Wish planner</h1>
<p class="mt-1 text-sm text-night-400">
	Your exact odds, from your current pity and what you'll have saved by banner end.
</p>

{#if !ready}
	{#if error}
		<p class="panel mt-6 p-5 text-lost">{error}</p>
	{:else}
		<div class="skeleton mt-6 h-44 rounded-3xl"></div>
		<div class="mt-6 grid grid-cols-1 gap-5 lg:grid-cols-2">
			<div class="skeleton h-64 rounded-3xl"></div>
			<div class="skeleton h-64 rounded-3xl"></div>
		</div>
	{/if}
{:else}
	<div class="mt-6">
		<PullPlan {uid} {budget} {characterStart} {weaponStart} />
	</div>

	<div class="mt-6">
		<Wishlist {uid} {budget} {characterStart} />
	</div>

	<div class="mt-6 grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
		<!-- Inputs -->
		<div class="flex flex-col gap-5">
			<section class="panel p-5">
				<h2 class="mb-3 text-lg">What do you want?</h2>
				<div class="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-2 xl:grid-cols-4">
					{#each goals as g (g.id)}
						<button
							class="rounded-xl border px-3 py-2 text-sm transition {goal === g.id
								? 'border-gold-400/60 bg-gold-400/15 text-gold-200'
								: 'border-white/10 text-night-300 hover:border-gold-400/30'}"
							onclick={() => (goal = g.id)}>{g.label}</button
						>
					{/each}
				</div>

				{#if usesChar && charBanners.length}
					<div class="mt-4 flex items-center gap-2">
						{#each charBanners.flatMap((b) => b.featured5) as item (item.name)}
							<ItemIcon name={item.name} icon={item.icon} rarity={5} size={36} round />
						{/each}
						<span class="text-xs text-night-400">on the current banners</span>
					</div>
				{/if}

				<div class="mt-4 grid gap-4 sm:grid-cols-2">
					{#if usesChar}
						<label>
							<span class="label">Constellation</span>
							<select class="input" bind:value={constellation}>
								{#each [0, 1, 2, 3, 4, 5, 6] as c (c)}
									<option value={c}>C{c} ({c + 1} {c ? 'copies' : 'copy'})</option>
								{/each}
							</select>
						</label>
					{/if}
					{#if usesWeapon}
						<label>
							<span class="label"
								>Refinement {weaponBanner?.target ? `· ${weaponBanner.target}` : ''}</span
							>
							<select class="input" bind:value={refinement}>
								{#each [1, 2, 3, 4, 5] as r (r)}<option value={r}>R{r}</option>{/each}
							</select>
						</label>
					{/if}
				</div>
			</section>

			<section class="panel p-5">
				<h2 class="mb-3 text-lg">What you have</h2>
				<div class="grid gap-4 sm:grid-cols-3">
					<label
						><span class="label">Primogems</span>
						<input
							class="input"
							type="number"
							min="0"
							step="160"
							bind:value={primogems}
							oninput={onPrimosInput}
						/></label
					>
					<label
						><span class="label">Intertwined Fates</span>
						<input
							class="input"
							type="number"
							min="0"
							bind:value={fates}
							oninput={saveBalance}
						/></label
					>
					<label
						><span class="label">Starglitter</span>
						<input
							class="input"
							type="number"
							min="0"
							step="5"
							bind:value={starglitter}
							oninput={saveBalance}
						/></label
					>
				</div>
				<div class="mt-4 grid gap-4 sm:grid-cols-3">
					<label>
						<span class="label">Daily income</span>
						<select class="input" bind:value={income}>
							{#if myAvg}
								<option value="mine"
									>Your real average (~{myAvg}/day){diary?.last_month_primogems
										? ''
										: ', inflated by new-account rewards'}</option
								>
							{/if}
							<option value="f2p">Free-to-play (~90/day)</option>
							<option value="welkin">With Welkin (~180/day)</option>
							<option value="custom">Custom</option>
						</select>
					</label>
					{#if income === 'custom'}
						<label
							><span class="label">Primogems / day</span>
							<input class="input" type="number" min="0" bind:value={customDaily} /></label
						>
					{/if}
					<label
						><span class="label">Days left</span>
						<input class="input" type="number" min="0" max="365" bind:value={days} /></label
					>
					<label
						><span class="label">Extra primogems</span>
						<input class="input" type="number" min="0" step="100" bind:value={extra} /></label
					>
				</div>
				<p class="mt-3 text-xs text-night-400">
					Daily income averages commissions, events and Abyss/Theater rewards. "Days left" defaults
					to the time left on the current banner.
				</p>
				{#if primoEdited && balances?.primogems.value != null}
					<p class="mt-2 text-xs text-gold-200">
						Planning with {(primogems || 0).toLocaleString()} primogems; your balance is
						{balances.primogems.value.toLocaleString()}.
						<button class="underline" onclick={resetPrimos}>Reset</button>
						{#if balances.primogems.source === 'anchor'}
							· <button class="underline" onclick={saveAsBalance}>Save as my balance</button>
						{/if}
					</p>
				{:else if primoSource === 'log'}
					<p class="mt-2 text-xs text-guaranteed">
						✓ Primogems come from your in-game primogem log (every change since your account
						started). Fates and Starglitter aren't logged, so enter those yourself.
					</p>
				{:else if primoSource === 'anchor'}
					<p class="mt-2 text-xs text-guaranteed">
						✓ Primogems: the balance you saved, kept up to date from your primogem log.
					</p>
					{#if balances?.primogems.log_total != null && balances.primogems.log_total !== primogems}
						<p class="mt-1 text-xs text-gold-200">
							Your full primogem log adds up to {balances.primogems.log_total.toLocaleString()}.
							<button class="underline" onclick={useLogTotal}>Use that instead</button>
						</p>
					{/if}
				{:else if balances?.primogems.needs_anchor && balances.linked}
					<p class="mt-2 text-xs text-gold-200">
						Your primogem log doesn't reach back to your account's start. Type your current
						primogems and
						<button class="underline" onclick={saveAsBalance}>save it as your balance</button>;
						we'll keep it up to date from the log after that.
					</p>
				{:else if earnedSince}
					<p class="mt-2 text-xs text-guaranteed">
						Primogems include +{earnedSince.toLocaleString()} earned since you last entered them ({timeAgo(
							savedAt
						)}), from your HoYoLAB diary. Spending isn't tracked, so adjust if you spent some.
					</p>
				{:else if savedAt}
					<p class="mt-2 text-xs text-night-400">Remembered from {timeAgo(savedAt)}.</p>
				{/if}
			</section>

			<details class="panel p-5">
				<summary class="cursor-pointer text-sm text-gold-200">
					Starting pity (from your history)
				</summary>
				<div class="mt-4 grid gap-4 sm:grid-cols-3">
					{#if usesChar}
						<label
							><span class="label">Character pity</span>
							<input class="input" type="number" min="0" max="89" bind:value={charPity} /></label
						>
						<label class="flex items-end gap-2 pb-2.5 text-sm">
							<input type="checkbox" class="accent-gold-400" bind:checked={charGuaranteed} /> Guaranteed
						</label>
						<label
							><span class="label">Radiance counter</span>
							<select class="input" bind:value={radiance}>
								{#each [0, 1, 2, 3] as v (v)}<option value={v}>{v}</option>{/each}
							</select></label
						>
					{/if}
					{#if usesWeapon}
						<label
							><span class="label">Weapon pity</span>
							<input class="input" type="number" min="0" max="79" bind:value={weaponPity} /></label
						>
						<label class="flex items-end gap-2 pb-2.5 text-sm">
							<input type="checkbox" class="accent-gold-400" bind:checked={weaponGuaranteed} /> Featured
							guaranteed
						</label>
						<label
							><span class="label">Fate points</span>
							<select class="input" bind:value={fatePoints}>
								<option value={0}>0</option><option value={1}>1</option>
							</select></label
						>
					{/if}
					{#if goal === 'chronicled'}
						<label
							><span class="label">Chronicled pity</span>
							<input class="input" type="number" min="0" max="89" bind:value={chronPity} /></label
						>
						<label
							><span class="label">Fate points</span>
							<select class="input" bind:value={chronFate}>
								<option value={0}>0</option><option value={1}>1</option>
							</select></label
						>
					{/if}
				</div>
				{#if assumptions.length}
					<p class="mt-3 text-xs text-night-400">Assumed: {assumptions.join('; ')}.</p>
				{/if}
			</details>
		</div>

		<!-- Result -->
		<section class="panel flex flex-col p-6 lg:sticky lg:top-24 lg:self-start">
			{#if error}
				<p class="text-lost">{error}</p>
			{:else if result}
				<p class="text-xs font-semibold tracking-[0.25em] text-night-400 uppercase">Your chance</p>
				<p class="font-display text-7xl leading-none text-gold-200 tabular-nums">
					{pct(result.probability)}
				</p>
				<p class="mt-3 text-night-200">{verdict}</p>

				<div class="mt-5 grid grid-cols-3 gap-3 text-center">
					<div class="rounded-xl bg-night-800/70 px-3 py-3">
						<p class="font-display text-2xl text-gold-200">{result.available_pulls}</p>
						<p class="text-[11px] text-night-400">pulls you'll have</p>
					</div>
					<div class="rounded-xl bg-night-800/70 px-3 py-3">
						<p class="font-display text-2xl text-gold-200">{result.pulls_for['50']}</p>
						<p class="text-[11px] text-night-400">pulls for 50%</p>
					</div>
					<div class="rounded-xl bg-night-800/70 px-3 py-3">
						<p class="font-display text-2xl text-gold-200">{result.pulls_for['90']}</p>
						<p class="text-[11px] text-night-400">pulls for 90%</p>
					</div>
				</div>

				<div class="mt-6">
					<ProbabilityChart points={result.curve} marker={result.available_pulls} />
				</div>
				<p class="mt-3 text-xs text-night-400">
					Worst case: {result.worst_case_pulls} pulls · average {Math.round(result.expected_pulls)}.
					The dashed line is your budget.
				</p>
			{:else}
				<div class="h-64 animate-pulse rounded-xl bg-white/[0.03]"></div>
			{/if}
		</section>
	</div>
{/if}
