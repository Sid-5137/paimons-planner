// The Map page's map: HoYoLAB's tiles in Leaflet, with every spot drawn on one canvas
// (thousands of chests stay smooth on phones, where one element per spot would not).
// Loaded only on the Map page.
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { tileUrl, type Spot } from './map';
import { fillsFor, paintTile, seaShapes } from './mapSea';
import type { MapInfo } from './types';

export interface DrawnSpot extends Spot {
	icon: string;
	ring: string;
	done: boolean;
	/** Drawn larger when zoomed out (the page's headline layer: Shrines of Depths). */
	big: boolean;
}

export interface MapView {
	x: number;
	y: number;
	zoom: number;
}

export interface TeyvatMap {
	setSpots(spots: DrawnSpot[], selected: number | null): void;
	/** The drawn spots in view, leaving out edges covered by panels (in pixels). */
	onScreen(covered?: { left: number; top: number }): DrawnSpot[];
	focus(spot: Spot): void;
	view(): MapView;
	destroy(): void;
}

const PAD = 0.15; // canvas reaches past the edges, so short pans don't show blank margins
const ICONS = new Map<string, HTMLImageElement | 'failed'>();
const ICON_FROM = 9;

/** A spot's radius in screen pixels: small when zoomed out, so dense areas stay readable
(zoomed right out, spots are plain dots; icons appear from 9 px). */
function radius(zoom: number, big: boolean): number {
	const r = Math.min(16, 7 + (zoom + 3) * 3.5);
	if (big) return Math.max(r, ICON_FROM);
	return r >= ICON_FROM ? r : Math.max(3, Math.min(5, r * 0.6));
}

export function createMap(
	el: HTMLElement,
	info: MapInfo,
	saved: MapView | null,
	handlers: { pick(spot: DrawnSpot | null): void; moved(view: MapView): void }
): TeyvatMap {
	const [ox, oy] = info.origin;
	// A spot (x, y) is pixel (x + ox, y + oy) on the full-size map; Leaflet's lat is y.
	const crs = L.extend({}, L.CRS.Simple, {
		transformation: new L.Transformation(1, ox, 1, oy)
	}) as L.CRS;
	const map = L.map(el, {
		crs,
		minZoom: info.min_zoom - 1, // one step past HoYoLAB's, so all of Teyvat fits a phone
		maxZoom: info.max_zoom + 1,
		zoomSnap: 0.25,
		zoomDelta: 0.5,
		wheelPxPerZoomLevel: 100,
		attributionControl: false,
		zoomControl: false,
		maxBoundsViscosity: 0.7
	});
	const [px, py] = info.padding;
	const [cw, ch] = info.content;
	const content = L.latLngBounds([py - oy, px - ox], [py + ch - oy, px + cw - ox]);
	const everything = L.latLngBounds([-oy, -ox], [info.size[1] - oy, info.size[0] - ox]);
	map.setMaxBounds(content.pad(0.2));

	// Tiles are canvases with HoYoverse's flat fill around the land made see-through
	// (lib/mapSea.ts), so our own sea shows there instead of a dark rectangle. A tile the
	// browser may not read is drawn as it is, and with no canvas to spare (phones cap canvas
	// memory) it is a plain <img>. A drawn tile is marked `complete` like a loaded <img>: on
	// every zoom, Leaflet removes the other level's tiles that aren't, which left bare sea for
	// a moment (a flicker) until the new level loaded. A discarded tile drops its download
	// and frees its pixels at once (Safari counts detached canvases toward its cap).
	const fills = fillsFor(info.id);
	const pending = new WeakMap<HTMLElement, HTMLImageElement>();
	const Tiles = L.TileLayer.extend({
		getTileUrl(c: L.Coords) {
			return tileUrl(info.tiles, c.x, c.y, c.z);
		},
		createTile(this: L.TileLayer, c: L.Coords, done: L.DoneCallback) {
			const canvas: HTMLCanvasElement & { complete?: boolean } = document.createElement('canvas');
			canvas.width = canvas.height = 256;
			const g = canvas.getContext('2d', { willReadFrequently: true });
			if (!g) return L.TileLayer.prototype.createTile.call(this, c, done);
			const url = this.getTileUrl(c);
			const load = (cors: boolean) => {
				const img = new Image();
				if (cors) img.crossOrigin = 'anonymous';
				img.onload = () => {
					pending.delete(canvas);
					try {
						paintTile(g, img, 256, cors, fills);
					} catch (e) {
						done(e instanceof Error ? e : new Error(String(e)), canvas);
						return;
					}
					canvas.complete = true;
					done(undefined, canvas);
				};
				img.onerror = () => {
					pending.delete(canvas);
					if (cors) load(false);
					else done(new Error(`Map tile failed: ${url}`), canvas);
				};
				pending.set(canvas, img);
				img.src = url;
			};
			load(true);
			return canvas;
		}
	}) as unknown as typeof L.TileLayer;
	const drop = (e: L.LeafletEvent) => {
		const tile = (e as L.TileEvent).tile;
		if (tile instanceof HTMLCanvasElement) tile.width = tile.height = 0;
		const img = pending.get(tile);
		if (!img) return;
		pending.delete(tile);
		img.onload = img.onerror = null;
		img.src = '';
	};
	new Tiles('', {
		tileSize: 256,
		minZoom: info.min_zoom - 1,
		maxZoom: info.max_zoom + 1,
		minNativeZoom: info.min_zoom,
		maxNativeZoom: info.max_zoom,
		bounds: everything,
		noWrap: true,
		keepBuffer: 3
	})
		.on('tileabort tileunload', drop)
		.addTo(map);
	L.control.zoom({ position: 'bottomright' }).addTo(map);

	// --- Our sea: stars and a gold star chart under the land (vector, sharp at any zoom) ----
	const seaPane = map.createPane('sea');
	seaPane.style.zIndex = '150'; // under the tiles (200)
	seaPane.style.pointerEvents = 'none';
	const renderer = L.svg({ pane: 'sea', padding: 0.5 });
	const sea = seaShapes({ x: px - ox, y: py - oy, w: cw, h: ch }, info.id);
	const line = { renderer, interactive: false, color: '#d3bc8e', weight: 1 };
	const at = (r: number, angle: number): L.LatLngTuple => [
		sea.cy + Math.sin(angle) * r,
		sea.cx + Math.cos(angle) * r
	];
	L.layerGroup([
		...sea.rings.map((ring) =>
			L.circle([sea.cy, sea.cx], {
				...line,
				radius: ring.r,
				fill: false,
				opacity: 0.22,
				dashArray: ring.dashed ? '2 6' : undefined
			})
		),
		...sea.spokes.map((s) =>
			L.polyline([at(s.from, s.angle), at(s.to, s.angle)], { ...line, opacity: 0.14 })
		),
		...sea.stars.map((st) =>
			L.circleMarker([st.y, st.x], {
				renderer,
				interactive: false,
				radius: st.r,
				stroke: false,
				fillColor: st.gold ? '#f1c570' : '#f5efe4',
				fillOpacity: st.opacity
			})
		)
	]).addTo(map);

	if (saved) map.setView([saved.y, saved.x], saved.zoom);
	else map.fitBounds(content);

	// --- The spot canvas -------------------------------------------------------------------
	const pane = map.createPane('spots');
	pane.style.zIndex = '450';
	const canvas = L.DomUtil.create('canvas', 'leaflet-zoom-animated', pane);
	const ctx = canvas.getContext('2d')!;
	let spots: DrawnSpot[] = [];
	let selected: number | null = null;
	// Where each spot was drawn (layer pixels), for clicks; and the canvas's area.
	let drawn: { spot: DrawnSpot; x: number; y: number; r: number }[] = [];
	let area = content;
	let zoom = map.getZoom();
	let frame = 0;

	function icon(url: string): HTMLImageElement | null {
		const known = ICONS.get(url);
		if (known === 'failed') return null;
		if (known) return known.complete ? known : null;
		const img = new Image();
		img.decoding = 'async';
		img.referrerPolicy = 'no-referrer';
		img.onload = () => schedule();
		img.onerror = () => ICONS.set(url, 'failed');
		img.src = url;
		ICONS.set(url, img);
		return null;
	}

	function schedule() {
		if (!frame) frame = requestAnimationFrame(draw);
	}

	function draw() {
		frame = 0;
		const size = map.getSize();
		const dpr = window.devicePixelRatio || 1;
		const topLeft = map.containerPointToLayerPoint([-size.x * PAD, -size.y * PAD]).round();
		const w = Math.round(size.x * (1 + 2 * PAD));
		const h = Math.round(size.y * (1 + 2 * PAD));
		// (Whole pixels, as the canvas will have: at 125% scaling it was rebuilt on every draw.)
		const pw = Math.round(w * dpr);
		const ph = Math.round(h * dpr);
		if (canvas.width !== pw || canvas.height !== ph) {
			canvas.width = pw;
			canvas.height = ph;
			canvas.style.width = `${w}px`;
			canvas.style.height = `${h}px`;
		}
		L.DomUtil.setPosition(canvas, topLeft);
		area = L.latLngBounds(
			map.layerPointToLatLng(topLeft),
			map.layerPointToLatLng(topLeft.add([w, h]))
		);
		ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
		ctx.clearRect(0, 0, w, h);
		zoom = map.getZoom();
		drawn = [];
		let chosen: { spot: DrawnSpot; x: number; y: number; r: number } | null = null;
		for (const spot of spots) {
			const r = radius(zoom, spot.big);
			const p = map.latLngToLayerPoint([spot.y, spot.x]);
			const x = p.x - topLeft.x;
			const y = p.y - topLeft.y;
			if (x < -r || y < -r || x > w + r || y > h + r) continue;
			const at = { spot, x: p.x, y: p.y, r };
			drawn.push(at);
			if (spot.id === selected) chosen = at;
			else paint(spot, x, y, r, false);
		}
		if (chosen) {
			const r = Math.max(radius(zoom, chosen.spot.big), ICON_FROM) + 4;
			paint(chosen.spot, chosen.x - topLeft.x, chosen.y - topLeft.y, r, true);
		}
	}

	function paint(spot: DrawnSpot, x: number, y: number, size: number, picked: boolean) {
		ctx.globalAlpha = spot.done && !picked ? 0.5 : 1;
		if (picked) {
			ctx.beginPath();
			ctx.arc(x, y, size + 5, 0, Math.PI * 2);
			ctx.fillStyle = 'rgba(243, 213, 143, 0.28)';
			ctx.fill();
		}
		if (size < ICON_FROM && !picked) {
			// Zoomed right out: a plain dot in the layer's colour.
			ctx.beginPath();
			ctx.arc(x, y, size, 0, Math.PI * 2);
			ctx.fillStyle = spot.ring;
			ctx.fill();
			ctx.lineWidth = 1;
			ctx.strokeStyle = 'rgba(6, 7, 12, 0.85)';
			ctx.stroke();
			ctx.globalAlpha = 1;
			return;
		}
		ctx.beginPath();
		ctx.arc(x, y, size, 0, Math.PI * 2);
		ctx.fillStyle = 'rgba(10, 12, 19, 0.82)';
		ctx.fill();
		ctx.lineWidth = picked ? 2.5 : 1.5;
		ctx.strokeStyle = picked ? '#f3d58f' : spot.ring;
		ctx.setLineDash(spot.floor ? [3, 2] : []); // dashed: underground or indoors
		ctx.stroke();
		ctx.setLineDash([]);
		const img = size >= ICON_FROM ? icon(spot.icon) : null;
		const s = size * 1.55;
		if (img) ctx.drawImage(img, x - s / 2, y - s / 2, s, s);
		else {
			ctx.beginPath();
			ctx.arc(x, y, size * 0.4, 0, Math.PI * 2);
			ctx.fillStyle = spot.ring;
			ctx.fill();
		}
		if (spot.done && size >= ICON_FROM) {
			const cx = x + size * 0.72;
			const cy = y + size * 0.72;
			ctx.globalAlpha = 1;
			ctx.beginPath();
			ctx.arc(cx, cy, Math.max(4.5, size * 0.42), 0, Math.PI * 2);
			ctx.fillStyle = '#5fd3b4';
			ctx.fill();
			ctx.beginPath();
			const k = Math.max(4.5, size * 0.42) * 0.5;
			ctx.moveTo(cx - k, cy);
			ctx.lineTo(cx - k * 0.2, cy + k * 0.75);
			ctx.lineTo(cx + k, cy - k * 0.7);
			ctx.lineWidth = 1.6;
			ctx.strokeStyle = '#06070c';
			ctx.stroke();
		}
		ctx.globalAlpha = 1;
	}

	// During a zoom animation the canvas is scaled along with the tiles, then redrawn.
	function animateZoom(e: L.ZoomAnimEvent) {
		const scale = map.getZoomScale(e.zoom);
		// Leaflet's own image overlays move the same way (a private but long-stable method).
		const bounds = (
			map as unknown as {
				_latLngBoundsToNewLayerBounds(b: L.LatLngBounds, z: number, c: L.LatLng): L.Bounds;
			}
		)._latLngBoundsToNewLayerBounds(area, e.zoom, e.center);
		L.DomUtil.setTransform(canvas, bounds.min!, scale);
	}

	function hit(layerPoint: L.Point): DrawnSpot | null {
		for (let i = drawn.length - 1; i >= 0; i--) {
			const d = drawn[i];
			const reach = Math.max(d.r + 4, 10) ** 2; // fingers need a bigger target than dots
			if ((d.x - layerPoint.x) ** 2 + (d.y - layerPoint.y) ** 2 <= reach) return d.spot;
		}
		return null;
	}

	function current(): MapView {
		const c = map.getCenter();
		return { x: Math.round(c.lng), y: Math.round(c.lat), zoom: map.getZoom() };
	}

	map.on('zoomanim', animateZoom);
	map.on('moveend zoomend resize viewreset', schedule);
	map.on('moveend', () => handlers.moved(current()));
	map.on('click', (e: L.LeafletMouseEvent) => handlers.pick(hit(e.layerPoint)));
	map.on('mousemove', (e: L.LeafletMouseEvent) => {
		el.style.cursor = hit(e.layerPoint) ? 'pointer' : '';
	});
	const resize = new ResizeObserver(() => map.invalidateSize());
	resize.observe(el);
	schedule();

	return {
		setSpots(next, pick) {
			spots = next;
			selected = pick;
			schedule();
		},
		onScreen(covered = { left: 0, top: 0 }) {
			const size = map.getSize();
			const bounds = L.latLngBounds(
				map.containerPointToLatLng([Math.min(covered.left, size.x), Math.min(covered.top, size.y)]),
				map.containerPointToLatLng([size.x, size.y])
			);
			return spots.filter((s) => bounds.contains([s.y, s.x]));
		},
		focus(spot) {
			const zoom = Math.max(map.getZoom(), info.max_zoom - 1);
			map.flyTo([spot.y, spot.x], zoom, { duration: 0.6 });
		},
		view: current,
		destroy() {
			resize.disconnect();
			if (frame) cancelAnimationFrame(frame);
			map.remove();
		}
	};
}
