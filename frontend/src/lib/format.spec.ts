import { describe, expect, it } from 'vitest';
import {
	dailyIncome,
	luckPhrase,
	outcomeLabel,
	pct,
	pityHint,
	shortDate,
	timeAgo,
	timeLeft,
	untilText
} from './format';

const char = { soft_pity5: 74, hard_pity5: 90 };

describe('pityHint', () => {
	it('counts down to soft pity', () => {
		expect(pityHint({ ...char, pity5: 0 })).toBe('73 pulls until soft pity · 5★ within 90');
		expect(pityHint({ ...char, pity5: 72 })).toBe('1 pull until soft pity · 5★ within 18');
	});
	it('flags soft pity from pull 74', () => {
		expect(pityHint({ ...char, pity5: 73 })).toMatch(/^Soft pity!/);
	});
	it('flags the hard-pity pull', () => {
		expect(pityHint({ ...char, pity5: 89 })).toBe('Your next pull is a guaranteed 5★');
	});
});

describe('pct', () => {
	it('formats edge cases', () => {
		expect(pct(0.834)).toBe('83%');
		expect(pct(0.004)).toBe('<1%');
		expect(pct(0.996)).toBe('>99%');
		expect(pct(1)).toBe('100%');
		expect(pct(null)).toBe('—');
	});
});

describe('labels', () => {
	it('uses 75/25 on the weapon banner', () => {
		expect(outcomeLabel('lost', 'weapon')).toBe('Lost 75/25');
		expect(outcomeLabel('won', 'character')).toBe('Won 50/50');
	});
	it('describes luck both ways', () => {
		expect(luckPhrase(0.8)).toBe('Luckier than 80% of players');
		expect(luckPhrase(0.25)).toBe('Unluckier than 75% of players');
	});
});

describe('time helpers', () => {
	it('formats time left and ago', () => {
		expect(timeLeft(12.4)).toBe('12 days left');
		expect(timeLeft(0.25)).toBe('6 hours left');
		expect(timeLeft(0)).toBe('Ended');
		const now = new Date('2026-09-29T12:00:00Z');
		expect(timeAgo('2026-09-29T11:30:00Z', now)).toBe('30 min ago');
		expect(timeAgo('2026-09-27T12:00:00Z', now)).toBe('2 days ago');
	});
	it('formats server-local dates without converting', () => {
		expect(shortDate('2026-09-01 23:59:00')).toBe('Sep 1, 2026');
	});
});

describe('live status helpers', () => {
	it('formats countdowns', () => {
		const now = new Date('2026-09-30T10:00:00Z');
		expect(untilText('2026-09-30T13:12:00Z', now)).toBe('in 3h 12m');
		expect(untilText('2026-09-30T10:25:00Z', now)).toBe('in 25m');
		expect(untilText('2026-09-30T09:00:00Z', now)).toBe('now');
	});
	it('averages diary income over this and last month', () => {
		const now = new Date(2026, 8, 30); // Sep 30; August has 31 days
		expect(dailyIncome({ month_primogems: 3000, last_month_primogems: 3100 }, now)).toBe(100);
		expect(dailyIncome({ month_primogems: 3000, last_month_primogems: 0 }, now)).toBe(100);
		expect(dailyIncome(undefined, now)).toBeNull();
	});
});
