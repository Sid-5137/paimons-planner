import type { MapLabel, MapLayer } from './types';

/** One spot on the map. Ids are the HoYoLAB map's. `floor` is 0 above ground. */
export interface Spot {
	id: number;
	label: number;
	x: number;
	y: number;
	floor: number;
}

/** The server sends each category's spots as flat [id, x, y, floor, …] lists. */
export function decodeSpots(points: Record<string, number[]>): Map<number, Spot[]> {
	const out = new Map<number, Spot[]>();
	for (const [key, flat] of Object.entries(points)) {
		const label = Number(key);
		const list: Spot[] = [];
		for (let i = 0; i + 3 < flat.length; i += 4) {
			list.push({ id: flat[i], label, x: flat[i + 1], y: flat[i + 2], floor: flat[i + 3] });
		}
		out.set(label, list);
	}
	return out;
}

/** HoYoLAB's map tiles: {x}_{y}_P0 at full size, {x}_{y}_N1…N3 zoomed out. */
export function tileUrl(base: string, x: number, y: number, zoom: number): string {
	return `${base}${x}_${y}_${zoom >= 0 ? `P${zoom}` : `N${-zoom}`}.webp`;
}

/** A category's name: ours where HoYoLAB's is unclear (e.g. "Mondstadt" for a shrine). */
export function labelName(label: MapLabel, layer?: MapLayer): string {
	return layer?.labels.find((l) => l.id === label.id)?.name ?? label.name;
}

/** What a spot is called on its card, e.g. "Shrine of Depths · Mondstadt". */
export function spotTitle(label: MapLabel, layer?: MapLayer): string {
	const name = labelName(label, layer);
	return layer ? layer.title.replace('{name}', name) : name;
}

/** The same spot on HoYoLAB's own map (its links put y before x). */
export function hoyolabLink(source: string, mapId: number, spot: Spot): string {
	const center = `${spot.y.toFixed(2)},${spot.x.toFixed(2)}`;
	return `${source}?lang=en-us#/map/${mapId}?shown_types=${spot.label}&center=${center}&zoom=0.00`;
}

/** How many of these categories' spots are ticked off, out of how many. */
export function tally(
	labels: number[],
	byLabel: Map<number, Spot[]>,
	done: ReadonlySet<number>
): { done: number; total: number } {
	let total = 0;
	let ticked = 0;
	for (const id of labels) {
		for (const spot of byLabel.get(id) ?? []) {
			total += 1;
			if (done.has(spot.id)) ticked += 1;
		}
	}
	return { done: ticked, total };
}
