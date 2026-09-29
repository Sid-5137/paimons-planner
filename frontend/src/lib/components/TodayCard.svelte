<script lang="ts">
	import { dailyIncome, timeAgo, untilText } from '$lib/format';
	import type { BalanceView, LiveStatus } from '$lib/types';

	interface Props {
		status: LiveStatus;
		primogems?: BalanceView | null;
	}

	let { status, primogems = null }: Props = $props();
	const n = $derived(status.notes);
	const d = $derived(status.diary);
	const avg = $derived(dailyIncome(d));
	const resinFull = $derived(n ? n.resin >= n.max_resin : false);
</script>

<section class="panel mb-6 overflow-hidden">
	<div class="flex items-baseline justify-between border-b border-gold-400/10 px-5 py-3">
		<h2 class="text-lg">Today</h2>
		<span class="text-xs text-night-400">from HoYoLAB · {timeAgo(status.fetched_at ?? null)}</span>
	</div>
	<div class="grid grid-cols-2 gap-px bg-gold-400/10 sm:grid-cols-3 lg:grid-cols-4">
		{#if primogems?.value != null}
			<div class="bg-night-850 px-4 py-3">
				<p class="text-xs text-night-400">Primogems now</p>
				<p class="font-display text-2xl text-gold-200 tabular-nums">
					{primogems.value.toLocaleString()}
				</p>
				<p class="text-[11px] text-night-400">
					≈ {Math.floor(primogems.value / 160)} pulls · from your primogem log
				</p>
			</div>
		{/if}
		{#if n}
			<div class="bg-night-850 px-4 py-3">
				<p class="text-xs text-night-400">Original Resin</p>
				<p class="font-display text-2xl tabular-nums {resinFull ? 'text-lost' : 'text-gold-200'}">
					{n.resin}<span class="text-sm text-night-400">/{n.max_resin}</span>
				</p>
				<p class="text-[11px] {resinFull ? 'text-lost' : 'text-night-400'}">
					{resinFull ? 'Full: spend it!' : `full ${untilText(n.resin_full_at)}`}
				</p>
			</div>
			<div class="bg-night-850 px-4 py-3">
				<p class="text-xs text-night-400">Daily commissions</p>
				<p class="font-display text-2xl text-gold-200 tabular-nums">
					{n.commissions_done}<span class="text-sm text-night-400">/{n.commissions_total}</span>
				</p>
				<p class="text-[11px] {n.commission_reward_claimed ? 'text-guaranteed' : 'text-night-400'}">
					{n.commission_reward_claimed ? 'Bonus claimed ✓' : 'Bonus not claimed yet'}
				</p>
			</div>
			<div class="bg-night-850 px-4 py-3">
				<p class="text-xs text-night-400">Weekly boss discounts</p>
				<p class="font-display text-2xl text-gold-200 tabular-nums">
					{n.weekly_boss_discounts_left}<span class="text-sm text-night-400"
						>/{n.weekly_boss_discounts_max}</span
					>
				</p>
				<p class="text-[11px] text-night-400">left this week</p>
			</div>
			<div class="bg-night-850 px-4 py-3">
				<p class="text-xs text-night-400">Realm currency</p>
				<p class="font-display text-2xl text-gold-200 tabular-nums">
					{n.realm_currency.toLocaleString()}
				</p>
				<p class="text-[11px] text-night-400">
					{n.max_realm_currency
						? n.realm_currency >= n.max_realm_currency
							? 'Full: collect it'
							: `full ${untilText(n.realm_full_at)}`
						: 'Teapot not unlocked'}
				</p>
			</div>
			<div class="bg-night-850 px-4 py-3">
				<p class="text-xs text-night-400">Expeditions</p>
				<p class="font-display text-2xl text-gold-200 tabular-nums">
					{n.expeditions_done}<span class="text-sm text-night-400">/{n.expeditions_active}</span>
				</p>
				<p class="text-[11px] text-night-400">
					{n.expeditions_active < n.max_expeditions
						? `${n.max_expeditions - n.expeditions_active} slots free`
						: 'done / running'}
				</p>
			</div>
		{:else if status.notes_error}
			<div
				class="col-span-2 bg-night-850 px-4 py-3 text-xs text-night-300 sm:col-span-3 lg:col-span-5"
			>
				{status.notes_error}
			</div>
		{/if}
		{#if d}
			<div class="bg-night-850 px-4 py-3">
				<p class="text-xs text-night-400">Primogems this month</p>
				<p class="font-display text-2xl text-gold-200 tabular-nums">
					+{d.month_primogems.toLocaleString()}
				</p>
				<p class="text-[11px] text-night-400">
					today +{d.today_primogems}{avg ? ` · avg ${avg}/day` : ''}{avg && !d.last_month_primogems
						? ' (early-game rewards)'
						: ''}
				</p>
			</div>
		{/if}
	</div>
</section>
