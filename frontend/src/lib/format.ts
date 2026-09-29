import type { Outcome, TrackId, TrackView } from './types';

export function pct(p: number | null | undefined, digits = 0): string {
	if (p === null || p === undefined || Number.isNaN(p)) return '—';
	if (p > 0 && p < 0.01) return '<1%';
	if (p < 1 && p > 0.99 && digits === 0) return '>99%';
	return `${(p * 100).toFixed(digits)}%`;
}

/** Plain-language status of the 5★ counter. `pity5` pulls have been made since the last 5★. */
export function pityHint(t: Pick<TrackView, 'pity5' | 'soft_pity5' | 'hard_pity5'>): string {
	const next = t.pity5 + 1;
	const left = t.hard_pity5 - t.pity5;
	if (next >= t.hard_pity5) return 'Your next pull is a guaranteed 5★';
	if (next >= t.soft_pity5) return `Soft pity! Odds rise every pull · 5★ within ${left}`;
	const toSoft = t.soft_pity5 - next;
	return `${toSoft} ${toSoft === 1 ? 'pull' : 'pulls'} until soft pity · 5★ within ${left}`;
}

export function fiftyLabel(track: TrackId): string {
	return track === 'weapon' ? '75/25' : '50/50';
}

export function outcomeLabel(outcome: Outcome | null, track: TrackId): string {
	switch (outcome) {
		case 'won':
			return `Won ${fiftyLabel(track)}`;
		case 'lost':
			return `Lost ${fiftyLabel(track)}`;
		case 'guaranteed':
			return track === 'character' ? 'Guaranteed' : 'Fate point';
		case 'featured':
			return 'Featured';
		case 'target':
			return 'On target';
		case 'off_target':
			return 'Off target';
		case 'unknown':
			return 'Unknown';
		default:
			return '';
	}
}

export type Tone = 'good' | 'bad' | 'neutral' | 'sure';

export function outcomeTone(outcome: Outcome | null): Tone {
	switch (outcome) {
		case 'won':
		case 'target':
			return 'good';
		case 'lost':
		case 'off_target':
			return 'bad';
		case 'guaranteed':
			return 'sure';
		default:
			return 'neutral';
	}
}

export function timeLeft(days: number): string {
	if (days <= 0) return 'Ended';
	if (days < 1) {
		const hours = Math.max(1, Math.round(days * 24));
		return `${hours} ${hours === 1 ? 'hour' : 'hours'} left`;
	}
	const d = Math.floor(days);
	return `${d} ${d === 1 ? 'day' : 'days'} left`;
}

export function timeAgo(iso: string | null, now: Date = new Date()): string {
	if (!iso) return 'never';
	const seconds = Math.max(0, (now.getTime() - new Date(iso).getTime()) / 1000);
	if (seconds < 60) return 'just now';
	const minutes = Math.floor(seconds / 60);
	if (minutes < 60) return `${minutes} min ago`;
	const hours = Math.floor(minutes / 60);
	if (hours < 24) return `${hours} h ago`;
	const days = Math.floor(hours / 24);
	return `${days} ${days === 1 ? 'day' : 'days'} ago`;
}

/** "2026-09-01 12:34:56" → "Sep 1, 2026" (server-local; no timezone conversion). */
export function shortDate(serverLocal: string): string {
	const [datePart] = serverLocal.split(' ');
	const [y, m, d] = datePart.split('-').map(Number);
	const months = [
		'Jan',
		'Feb',
		'Mar',
		'Apr',
		'May',
		'Jun',
		'Jul',
		'Aug',
		'Sep',
		'Oct',
		'Nov',
		'Dec'
	];
	return `${months[m - 1]} ${d}, ${y}`;
}

/** Luck share (0..1, share of players who needed more) → friendly phrase. */
export function luckPhrase(luck: number | null): string {
	if (luck === null) return '—';
	if (luck >= 0.5) return `Luckier than ${pct(luck)} of players`;
	return `Unluckier than ${pct(1 - luck)} of players`;
}

export const elementColor: Record<string, string> = {
	Pyro: 'var(--color-pyro)',
	Hydro: 'var(--color-hydro)',
	Anemo: 'var(--color-anemo)',
	Electro: 'var(--color-electro)',
	Dendro: 'var(--color-dendro)',
	Cryo: 'var(--color-cryo)',
	Geo: 'var(--color-geo)'
};

/** "in 3h 12m" / "in 25m" / "now" for an ISO time. */
export function untilText(iso: string | null | undefined, now: Date = new Date()): string {
	if (!iso) return '';
	const minutes = Math.round((new Date(iso).getTime() - now.getTime()) / 60000);
	if (minutes <= 0) return 'now';
	const h = Math.floor(minutes / 60);
	const m = minutes % 60;
	return h ? `in ${h}h ${m}m` : `in ${m}m`;
}

/** Average primogems per day from the diary: this month so far plus all of last month. */
export function dailyIncome(
	diary: { month_primogems: number; last_month_primogems: number } | undefined,
	now: Date = new Date()
): number | null {
	if (!diary) return null;
	const day = now.getDate();
	const daysLastMonth = new Date(now.getFullYear(), now.getMonth(), 0).getDate();
	const total = diary.month_primogems + diary.last_month_primogems;
	const days = day + (diary.last_month_primogems > 0 ? daysLastMonth : 0);
	return days > 0 ? Math.round(total / days) : null;
}
