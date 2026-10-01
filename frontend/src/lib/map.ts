import type { MapLabel, MapLayer } from './types';

/** One spot on the map. Ids are the HoYoLAB map's. `floor` is 0 above ground; `area` is
 * HoYoLAB's area (on Teyvat, the nation). */
export interface Spot {
	id: number;
	label: number;
	x: number;
	y: number;
	floor: number;
	area: number;
}

/** The server sends each category's spots as flat [id, x, y, floor, area, …] lists. A copy
 * a browser kept from before areas were added has no `stride` and 4 numbers a spot. */
export function decodeSpots(points: Record<string, number[]>, stride = 4): Map<number, Spot[]> {
	const out = new Map<number, Spot[]>();
	for (const [key, flat] of Object.entries(points)) {
		const label = Number(key);
		const list: Spot[] = [];
		for (let i = 0; i + stride - 1 < flat.length; i += stride) {
			const area = stride >= 5 ? flat[i + 4] : 0;
			list.push({ id: flat[i], label, x: flat[i + 1], y: flat[i + 2], floor: flat[i + 3], area });
		}
		out.set(label, list);
	}
	return out;
}

/** What "Only what's left" knows is done: the player's ticks, and what the Battle Chronicle
 * proves (areas fully explored on one map; kinds with every spot found). */
export interface DoneRules {
	mapId: number;
	ticked: ReadonlySet<number>;
	exploredMap: number;
	exploredAreas: ReadonlySet<number>;
	allFound: ReadonlySet<number>;
}

/** Why a spot counts as done, or null if it's still to do. */
export function doneBecause(
	spot: Spot,
	layer: MapLayer | undefined,
	rules: DoneRules
): 'ticked' | 'explored' | 'all_found' | null {
	if (rules.ticked.has(spot.id)) return 'ticked';
	if (
		layer?.done_when === 'explored' &&
		rules.mapId === rules.exploredMap &&
		rules.exploredAreas.has(spot.area)
	)
		return 'explored';
	if (layer?.done_when === 'all_found' && rules.allFound.has(spot.label)) return 'all_found';
	return null;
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

/** How many of these categories' spots are left to do, out of how many. */
export function tally(
	labels: number[],
	byLabel: Map<number, Spot[]>,
	isDone: (spot: Spot) => boolean
): { left: number; total: number } {
	let total = 0;
	let left = 0;
	for (const id of labels) {
		for (const spot of byLabel.get(id) ?? []) {
			total += 1;
			if (!isDone(spot)) left += 1;
		}
	}
	return { left, total };
}
