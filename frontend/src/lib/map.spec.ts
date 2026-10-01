import { describe, expect, it } from 'vitest';
import { decodeSpots, doneBecause, hoyolabLink, spotTitle, tally, tileUrl } from './map';
import type { MapLayer } from './types';

const shrines: MapLayer = {
	key: 'shrines',
	name: 'Shrines of Depths',
	done: 'Opened',
	title: 'Shrine of Depths · {name}',
	show: true,
	labels: [{ id: 8, name: 'Mondstadt' }]
};

describe('map helpers', () => {
	it('decodes flat spot lists', () => {
		const byLabel = decodeSpots({ '8': [332, -537, 747, 0, 1, 333, 10, 20, 347, 1] }, 5);
		expect(byLabel.get(8)).toEqual([
			{ id: 332, label: 8, x: -537, y: 747, floor: 0, area: 1 },
			{ id: 333, label: 8, x: 10, y: 20, floor: 347, area: 1 }
		]);
		// A copy cached before areas existed: 4 numbers a spot.
		expect(decodeSpots({ '8': [332, -537, 747, 0] }).get(8)).toEqual([
			{ id: 332, label: 8, x: -537, y: 747, floor: 0, area: 0 }
		]);
	});

	it('names tiles like HoYoLAB', () => {
		const base = 'https://cdn.example/map/2/v/';
		expect(tileUrl(base, 90, 42, 0)).toBe(`${base}90_42_P0.webp`);
		expect(tileUrl(base, 11, 5, -3)).toBe(`${base}11_5_N3.webp`);
	});

	it('titles spots with our names', () => {
		const label = { id: 8, name: 'Mondstadt', icon: '', parent: 186, count: 10 };
		expect(spotTitle(label, shrines)).toBe('Shrine of Depths · Mondstadt');
		expect(spotTitle({ ...label, id: 52, name: 'Calla Lily' })).toBe('Calla Lily');
	});

	it('links to the same spot on HoYoLAB (y first)', () => {
		const link = hoyolabLink('https://act.hoyolab.com/map', 2, {
			id: 1,
			label: 8,
			x: -1086,
			y: 2010,
			floor: 0,
			area: 1
		});
		expect(link).toBe(
			'https://act.hoyolab.com/map?lang=en-us#/map/2?shown_types=8&center=2010.00,-1086.00&zoom=0.00'
		);
	});

	it('tallies what is left', () => {
		const byLabel = decodeSpots({ '8': [1, 0, 0, 0, 1, 2, 0, 0, 0, 1], '9': [3, 0, 0, 0, 2] }, 5);
		const ticked = new Set([2, 3, 99]);
		expect(tally([8, 9], byLabel, (s) => ticked.has(s.id))).toEqual({ left: 1, total: 3 });
	});

	it('knows what the Battle Chronicle proves done', () => {
		const rules = {
			mapId: 2,
			ticked: new Set([1]),
			exploredMap: 2,
			exploredAreas: new Set([1]),
			allFound: new Set([5])
		};
		const spot = { id: 9, label: 8, x: 0, y: 0, floor: 0, area: 1 };
		const oculi: MapLayer = { ...shrines, key: 'oculi', done_when: 'all_found' };
		const explored: MapLayer = { ...shrines, done_when: 'explored' };
		expect(doneBecause({ ...spot, id: 1 }, explored, rules)).toBe('ticked');
		expect(doneBecause(spot, explored, rules)).toBe('explored');
		expect(doneBecause({ ...spot, area: 3 }, explored, rules)).toBeNull();
		expect(doneBecause(spot, explored, { ...rules, mapId: 7 })).toBeNull(); // other maps
		expect(doneBecause({ ...spot, label: 5 }, oculi, rules)).toBe('all_found');
		expect(doneBecause(spot, undefined, rules)).toBeNull(); // search finds: ticks only
	});
});
