import { describe, expect, it } from 'vitest';
import { canTap, usablePicks } from './teamPicks';

describe('canTap', () => {
	it('lets a picked character be untapped even once the other team has them', () => {
		expect(canTap('Xiangling', ['Xiangling', 'Bennett', 'Furina', 'Kazuha'], ['Xiangling'])).toBe(
			true
		);
	});

	it("keeps the other team's characters out", () => {
		expect(canTap('Xiangling', ['Bennett'], ['Xiangling'])).toBe(false);
	});

	it('stops at four', () => {
		expect(canTap('Nahida', ['Bennett', 'Furina', 'Kazuha', 'Fischl'], [])).toBe(false);
	});

	it('allows a free character while there is room', () => {
		expect(canTap('Nahida', ['Bennett'], ['Xiangling'])).toBe(true);
	});
});

describe('usablePicks', () => {
	it('drops names no longer in the roster and names the other team has, keeping the order', () => {
		expect(
			usablePicks(
				['Bennett', 'Nobody Known', 'Xiangling', 'Furina'],
				['Furina', 'Bennett', 'Xiangling', 'Kazuha'],
				['Xiangling']
			)
		).toEqual(['Bennett', 'Furina']);
	});
});
