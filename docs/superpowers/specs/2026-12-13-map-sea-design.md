# Map page: our own sea instead of the black rectangle (short design)

Approved by the owner on 2026-12-13.

## Why
On the Map page, HoYoverse's painted map sits inside a flat near-black rectangle, so it looks
like a picture pasted onto the page. The owner wants that black gone and a background drawn as
vector graphics in the app's own look, sharp at every zoom. The painting itself must not be
recoloured.

## What we found
- The black is one exact colour, `#10171F` (16, 23, 31), fully opaque, filling the map's
  content rectangle in HoYoverse's tiles. Outside that rectangle the tiles are already
  transparent. The coast has a teal glow band between land and black.
- The tile CDN (`act-webstatic.hoyoverse.com`) allows cross-origin reads, so the browser can
  read tile pixels.

## Goals
- The flat black becomes transparent; land and coast glow stay exactly as painted.
- Behind the map: our own sea, drawn as vector graphics in the theme (navy, faint stars, thin
  gold star-chart rings centred on the map), moving and zooming with the map, sharp at any zoom.
- Every published map (Teyvat, Enkanomiya, the underground maps) gets it.

## Non-goals / anti-goals
- No recolouring, tinting or retracing of the painting.
- No new data downloads beyond the tiles already loaded; no server changes.
- Must not make panning or zooming noticeably slower on phones.

## Approaches (for removing the black)
1. **Key out the colour per tile on a canvas** (chosen, builder's call): load each tile with
   `crossOrigin`, draw it to a canvas, and set alpha to 0 where a pixel is within a small
   distance of `#10171F`, fading alpha in over a narrow band so edges stay smooth. Exact,
   done once per tile (~1 ms), nothing extra at draw time. If a tile can't be read (no CORS),
   it's shown as it is.
2. CSS `mix-blend-mode: lighten` on the tile pane: no pixel work, but it also lifts any land
   pixel darker than the background, so it changes the painting slightly.
3. An SVG `filter` on the tile pane: exact, but filters on a large moving layer are slow on
   phones.

## Design
- `lib/teyvat.ts`: the tile layer creates canvas tiles with the key applied.
- A vector sea under the tiles in its own Leaflet pane: an SVG in map coordinates covering
  the map's extent (plus margin), with the navy fill, a light scatter of small stars (fixed
  seed, so the same every visit) and a few thin gold rings and lines centred on the content.
  Strokes don't scale with zoom (`vector-effect: non-scaling-stroke`), so lines stay hairline.
- The map container keeps the page's navy so the area beyond the sea matches the page.

## Left to the builder
Exact tolerance and fade band, star count and ring spacing, the colours' opacity: tune them
by eye against the live map on phone and desktop.
