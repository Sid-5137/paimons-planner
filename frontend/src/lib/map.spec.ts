import { describe, expect, it } from 'vitest';
import { decodeSpots, hoyolabLink, spotTitle, tally, tileUrl } from './map';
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
		const byLabel = decodeSpots({ '8': [332, -537, 747, 0, 333, 10, 20, 347] });
		expect(byLabel.get(8)).toEqual([
			{ id: 332, label: 8, x: -537, y: 747, floor: 0 },
			{ id: 333, label: 8, x: 10, y: 20, floor: 347 }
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
			floor: 0
		});
		expect(link).toBe(
			'https://act.hoyolab.com/map?lang=en-us#/map/2?shown_types=8&center=2010.00,-1086.00&zoom=0.00'
		);
	});

	it('tallies ticked spots', () => {
		const byLabel = decodeSpots({ '8': [1, 0, 0, 0, 2, 0, 0, 0], '9': [3, 0, 0, 0] });
		expect(tally([8, 9], byLabel, new Set([2, 3, 99]))).toEqual({ done: 2, total: 3 });
	});
});
