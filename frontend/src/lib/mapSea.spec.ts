import { describe, expect, it } from 'vitest';
import { FILLS, fillsFor, keyOut, paintTile, seaShapes } from './mapSea';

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

describe('fillsFor', () => {
	it("gives each map only its own fill, and every fill for a map we don't know", () => {
		expect(fillsFor(2)).toEqual([[16, 23, 31]]); // Teyvat
		expect(fillsFor(7)).toEqual([[18, 24, 31]]); // Enkanomiya
		expect(fillsFor(9)).toEqual([[18, 24, 28]]); // The Chasm: Underground Mines
		expect(fillsFor(36)).toEqual([[18, 24, 32]]); // Ancient Sacred Mountain
		expect(fillsFor(999)).toEqual(FILLS);
	});
	it("keeps Teyvat's dark slate that only the Chasm's fill is close to", () => {
		const d = px(20, 25, 26, 255); // 2 from the Chasm's fill, 5 from Teyvat's
		keyOut(d, fillsFor(2));
		expect(d[3]).toBe(96);
	});
});

describe('paintTile', () => {
	const fill = () => ({ data: px(16, 23, 31, 255) }) as unknown as ImageData;
	function context(read: () => ImageData) {
		const calls: string[] = [];
		const put: ImageData[] = [];
		return {
			calls,
			put,
			g: {
				drawImage: () => void calls.push('draw'),
				getImageData: () => (calls.push('read'), read()),
				putImageData: (d: ImageData) => void (calls.push('put'), put.push(d))
			}
		};
	}
	const img = {} as CanvasImageSource;
	it('draws the tile and keys out the fill', () => {
		const c = context(fill);
		expect(paintTile(c.g, img, 256, true, FILLS)).toBe(true);
		expect(c.calls).toEqual(['draw', 'read', 'put']);
		expect(c.put[0].data[3]).toBe(0);
	});
	it('only draws when keying is off', () => {
		const c = context(fill);
		expect(paintTile(c.g, img, 256, false, FILLS)).toBe(false);
		expect(c.calls).toEqual(['draw']);
	});
	it("keeps the plain drawing when the browser won't hand the pixels back", () => {
		const c = context(() => {
			throw new DOMException('The canvas has been tainted', 'SecurityError');
		});
		expect(paintTile(c.g, img, 256, true, FILLS)).toBe(false);
		expect(c.calls).toEqual(['draw', 'read']);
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
