<script lang="ts">
	import { dailyIncome, timeAgo, untilText } from '$lib/format';
	import type { BalanceView, LiveStatus } from '$lib/types';
	import Icon, { type IconName } from './Icon.svelte';

	interface Props {
		status: LiveStatus;
		primogems?: BalanceView | null;
	}

	let { status, primogems = null }: Props = $props();
	const n = $derived(status.notes);
	const d = $derived(status.diary);
	const avg = $derived(dailyIncome(d));
	const resinFull = $derived(n ? n.resin >= n.max_resin : false);
	const realmFull = $derived(
		n ? !!n.max_realm_currency && n.realm_currency >= n.max_realm_currency : false
	);
</script>

{#snippet tile(
	icon: IconName,
	label: string,
	value: string,
	of: string | null,
	foot: string,
	tone: 'gold' | 'warn' | 'good' | 'plain' = 'plain',
	bar: number | null = null
)}
	<div class="panel tile flex flex-col gap-2 p-3.5 sm:p-4">
		<div class="flex items-center gap-2 text-xs font-medium text-night-400">
			<span
				class="grid h-7 w-7 place-items-center rounded-lg {tone === 'warn'
					? 'bg-lost/15 text-lost'
					: tone === 'good'
						? 'bg-guaranteed/15 text-guaranteed'
						: 'bg-gold-400/10 text-gold-300'}"
			>
				<Icon name={icon} size={16} />
			</span>
			{label}
		</div>
		<p
			class="font-display text-2xl leading-none font-semibold text-night-100 tabular-nums sm:text-[1.6rem]"
		>
			{value}{#if of}<span class="ml-0.5 text-sm font-medium text-night-400">/{of}</span>{/if}
		</p>
		{#if bar !== null}
			<div class="h-1.5 overflow-hidden rounded-full bg-night-950/45">
				<div
					class="h-full rounded-full {tone === 'warn'
						? 'bg-lost'
						: 'bg-linear-to-r from-gold-500 to-gold-300'}"
					style="width:{Math.min(100, Math.max(0, bar * 100))}%"
				></div>
			</div>
		{/if}
		<p
			class="text-xs {tone === 'warn'
				? 'text-lost'
				: tone === 'good'
					? 'text-guaranteed'
					: 'text-night-400'}"
		>
			{foot}
		</p>
	</div>
{/snippet}

<section class="mb-8">
	<div class="mb-3 flex items-baseline justify-between gap-3">
		<h2 class="text-lg">Today</h2>
		<span class="text-xs text-night-400">from HoYoLAB · {timeAgo(status.fetched_at ?? null)}</span>
	</div>
	<div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
		{#if primogems?.value != null}
			{@render tile(
				'sparkle',
				'Primogems',
				primogems.value.toLocaleString(),
				null,
				`≈ ${Math.floor(primogems.value / 160)} pulls`,
				'gold'
			)}
		{/if}
		{#if n}
			{@render tile(
				'moon',
				'Original Resin',
				String(n.resin),
				String(n.max_resin),
				resinFull ? 'Full: spend it!' : `full ${untilText(n.resin_full_at)}`,
				resinFull ? 'warn' : 'gold',
				n.resin / n.max_resin
			)}
			{@render tile(
				'check',
				'Commissions',
				String(n.commissions_done),
				String(n.commissions_total),
				n.commission_reward_claimed ? 'Bonus claimed' : 'Bonus not claimed yet',
				n.commission_reward_claimed ? 'good' : 'gold'
			)}
			{@render tile(
				'trophy',
				'Weekly bosses',
				String(n.weekly_boss_discounts_left),
				String(n.weekly_boss_discounts_max),
				'discounts left this week'
			)}
			{@render tile(
				'home',
				'Realm currency',
				n.realm_currency.toLocaleString(),
				null,
				n.max_realm_currency
					? realmFull
						? 'Full: collect it'
						: `full ${untilText(n.realm_full_at)}`
					: 'Teapot not unlocked',
				realmFull ? 'warn' : 'plain'
			)}
			{@render tile(
				'globe',
				'Expeditions',
				String(n.expeditions_done),
				String(n.expeditions_active),
				n.expeditions_active < n.max_expeditions
					? `${n.max_expeditions - n.expeditions_active} slots free`
					: 'done / running'
			)}
		{:else if status.notes_error}
			<div class="panel col-span-2 p-4 text-xs text-night-300 sm:col-span-3 lg:col-span-4">
				{status.notes_error}
			</div>
		{/if}
		{#if d}
			{@render tile(
				'star',
				'Primogems this month',
				`+${d.month_primogems.toLocaleString()}`,
				null,
				`today +${d.today_primogems}${avg ? ` · avg ${avg}/day` : ''}${
					avg && !d.last_month_primogems ? ' (early-game rewards)' : ''
				}`
			)}
		{/if}
	</div>
</section>
