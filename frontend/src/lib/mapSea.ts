// The Map page's own sea. HoYoverse's map tiles paint everything around the land in one flat
// dark colour; `keyOut` makes that colour see-through, and `seaShapes` lays out what we draw
// behind the land instead (stars and a gold star chart, in the app's look). Pure: no Leaflet.

type RGB = readonly [number, number, number];

/** The flat fill around the land on each HoYoLAB map, by map id (RGB, measured 2026-12-13
from the CDN tiles). A new map that shows a dark rectangle needs its fill added here. */
export const FILL_BY_MAP: Readonly<Record<number, RGB>> = {
	2: [16, 23, 31], // Teyvat
	7: [18, 24, 31], // Enkanomiya
	9: [18, 24, 28], // The Chasm: Underground Mines
	36: [18, 24, 32] // Ancient Sacred Mountain
};

/** Every known fill: what a map we don't know yet is keyed with. */
export const FILLS: readonly RGB[] = Object.values(FILL_BY_MAP);

/** The fills to key out on one map: only its own, so dark land close to another map's fill
stays; every known fill for a map not in `FILL_BY_MAP`. */
export function fillsFor(mapId: number): readonly RGB[] {
	const own = FILL_BY_MAP[mapId];
	return own ? [own] : FILLS;
}

/** Make pixels close to a fill colour transparent, in place (RGBA data from a canvas).
Within `near` of a fill (largest channel difference) a pixel vanishes; between `near` and
`fade` it fades, so WebP noise and the coast's edge blend smoothly; anything further is left
alone. Colours never change, only alpha. */
export function keyOut(data: Uint8ClampedArray, fills = FILLS, near = 2, fade = 10): void {
	// Quick skip: a channel at least `fade` beyond every fill's range is far from all of them
	// (most land pixels), so only dark blue-greys get the full comparison.
	const lo = [0, 1, 2].map((c) => Math.min(...fills.map((f) => f[c])) - fade);
	const hi = [0, 1, 2].map((c) => Math.max(...fills.map((f) => f[c])) + fade);
	for (let i = 0; i < data.length; i += 4) {
		const a = data[i + 3];
		if (a === 0) continue;
		const r = data[i];
		const g = data[i + 1];
		const b = data[i + 2];
		if (r <= lo[0] || r >= hi[0] || g <= lo[1] || g >= hi[1] || b <= lo[2] || b >= hi[2]) continue;
		let d = 255;
		for (let k = 0; k < fills.length && d > near; k++) {
			const f = fills[k];
			const fd = Math.max(Math.abs(r - f[0]), Math.abs(g - f[1]), Math.abs(b - f[2]));
			if (fd < d) d = fd;
		}
		if (d >= fade) continue;
		data[i + 3] = d <= near ? 0 : Math.round((a * (d - near)) / (fade - near));
	}
}

/** What `paintTile` needs from a canvas's 2D context. */
export type TileContext = Pick<
	CanvasRenderingContext2D,
	'drawImage' | 'getImageData' | 'putImageData'
>;

/** Draws a tile image onto its canvas and, when `key` is set, makes the map's fill
see-through. Returns whether it keyed. A browser that won't hand the pixels back (a
cross-origin rule, low memory) leaves the tile drawn as it is: a tile is never blank
because of the sea. */
export function paintTile(
	g: TileContext,
	img: CanvasImageSource,
	size: number,
	key: boolean,
	fills: readonly RGB[]
): boolean {
	g.drawImage(img, 0, 0, size, size);
	if (!key) return false;
	try {
		const pixels = g.getImageData(0, 0, size, size);
		keyOut(pixels.data, fills);
		g.putImageData(pixels, 0, 0);
		return true;
	} catch {
		return false;
	}
}

export interface SeaShapes {
	/** In spot coordinates; `r` is a radius in screen pixels. */
	stars: { x: number; y: number; r: number; opacity: number; gold: boolean }[];
	/** Rings around (cx, cy), radius in spot units. */
	rings: { r: number; dashed: boolean }[];
	/** Lines out from (cx, cy), between two radii (spot units), at `angle` radians. */
	spokes: { from: number; to: number; angle: number }[];
	cx: number;
	cy: number;
}

/** A small seeded random generator, so the sky is the same on every visit. */
function mulberry32(seed: number): () => number {
	let t = seed >>> 0;
	return () => {
		t = (t + 0x6d2b79f5) >>> 0;
		let x = Math.imul(t ^ (t >>> 15), 1 | t);
		x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
		return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
	};
}

/** Our sea around a map's content rectangle (spot coordinates, x right, y down): a star chart
centred on it and stars scattered a little past its edges. */
export function seaShapes(
	box: { x: number; y: number; w: number; h: number },
	seed: number,
	starCount = 260
): SeaShapes {
	const cx = box.x + box.w / 2;
	const cy = box.y + box.h / 2;
	const R = Math.max(box.w, box.h) / 2;
	// Radii as whole percentages of R, so they come out exact.
	const rings = [78, 96, 114, 132].map((k, i) => ({ r: (R * k) / 100, dashed: i === 1 }));
	const spokes = Array.from({ length: 12 }, (_, i) => ({
		from: (R * 114) / 100,
		to: (R * 150) / 100,
		angle: (i * Math.PI) / 6
	}));
	const rand = mulberry32(seed);
	const padX = box.w * 0.35;
	const padY = box.h * 0.35;
	const stars = Array.from({ length: starCount }, () => ({
		x: box.x - padX + rand() * (box.w + 2 * padX),
		y: box.y - padY + rand() * (box.h + 2 * padY),
		r: 0.6 + rand() * 0.9,
		opacity: 0.25 + rand() * 0.5,
		gold: rand() < 1 / 9
	}));
	return { stars, rings, spokes, cx, cy };
}
