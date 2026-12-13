import { describe, expect, it } from 'vitest';
import { FILLS, keyOut, seaShapes } from './mapSea';

const px = (...rgba: number[]) => new Uint8ClampedArray(rgba);

describe('keyOut', () => {
	it('makes each map fill colour transparent', () => {
		for (const [r, g, b] of FILLS) {
			const d = px(r, g, b, 255);
			keyOut(d);
			expect(d[3]).toBe(0);
		}
	});
	it('fades pixels just off the fill (WebP noise, coast edges)', () => {
		const d = px(10, 23, 31, 255); // 6 from the nearest fill: halfway through the band
		keyOut(d);
		expect(d[3]).toBe(128);
	});
	it('leaves dark land alone', () => {
		const d = px(5, 23, 31, 255); // 11 from the nearest fill
		keyOut(d);
		expect([...d]).toEqual([5, 23, 31, 255]);
	});
	it('never changes colour, and keeps transparent pixels transparent', () => {
		const d = px(16, 23, 31, 255, 0, 0, 0, 0, 200, 150, 90, 255);
		keyOut(d);
		expect([...d]).toEqual([16, 23, 31, 0, 0, 0, 0, 0, 200, 150, 90, 255]);
	});
});

describe('seaShapes', () => {
	const box = { x: -100, y: 50, w: 800, h: 600 };
	it('is the same for the same seed', () => {
		expect(seaShapes(box, 7)).toEqual(seaShapes(box, 7));
	});
	it('centres rings and spokes on the box', () => {
		const s = seaShapes(box, 7);
		expect([s.cx, s.cy]).toEqual([300, 350]);
		expect(s.rings.map((r) => r.r)).toEqual([312, 384, 456, 528]);
		expect(s.rings.filter((r) => r.dashed)).toHaveLength(1);
		expect(s.spokes).toHaveLength(12);
	});
	it('scatters stars around the box', () => {
		const s = seaShapes(box, 7, 200);
		expect(s.stars).toHaveLength(200);
		for (const st of s.stars) {
			expect(st.x).toBeGreaterThanOrEqual(-100 - 280);
			expect(st.x).toBeLessThanOrEqual(700 + 280);
			expect(st.y).toBeGreaterThanOrEqual(50 - 210);
			expect(st.y).toBeLessThanOrEqual(650 + 210);
			expect(st.r).toBeGreaterThanOrEqual(0.6);
			expect(st.r).toBeLessThanOrEqual(1.5);
		}
		expect(s.stars.some((st) => st.gold)).toBe(true);
	});
});
