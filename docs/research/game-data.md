# Game data sources (evaluated 2026-09-29)

All game data is HoYoverse IP. The licences below cover only the tooling and curation.

| Source | Licence | Use |
|---|---|---|
| **Snap.Metadata community fork** (SnapHutaoRemasteringProject/Snap.Metadata) | MIT | Generated `data/items.yaml` and `data/banners.yaml`. `GachaEvent.json` has 297 banners from 1.0 to 7.1 with item IDs, times in UTC+8, and chronicled banners. |
| **UIGF item dictionary** (`api.uigf.org/dict/genshin/en.json`) | Server code MIT; data terms unpublished | Maps names to IDs for UIGF import/export |
| **paimon.moe** `src/data/banners.js` | MIT | Cross-check for banners; source for the missing 6.5 Chronicled banner |
| **genshin-db** | MIT | Candidate for the Phase 2 catalog: talents, costs, release versions |
| **Enka.Network store** (`store/gi/*.json`) | No licence file | Phase 2 showcase mapping; icons from `https://enka.network/ui/{Icon}.png` |
| **Genshin Optimizer** | MIT | GOOD format types and formulas (Phase 2) |
| **gcsim** | **AGPLv3 since 2026-09-19** (v2.47.2 and earlier are MIT) | Any use as a network service must follow the AGPL. Decide in Phase 3. |
| Yatta (gi.yatta.moe) | No published terms | Fallback only |
| hakush.in | Shut down in 2026 | Don't use |

## Known upstream errors (handled)
- Snap's recent phase-2 start dates overlap phase 1. The update script moves them to one minute after the phase-1 end, which matches paimon.moe.
- Snap is missing the 6.5 Chronicled banner (Dewlit Tranquility), which is added in `data/banner_patches.yaml`.
- Snap has a Chinese name on one Chronicled banner in its English file. The script replaces it.

## Time semantics
- Phase-1 starts (version updates) are worldwide instants at 06:00 UTC+8.
- Every other banner boundary is server-local: phase 2 opens at 18:00 on each server, and banners end at 17:59 or 14:59.
