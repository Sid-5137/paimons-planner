# Gacha rules: verified facts (2026-09-29, game version 7.1)

Everything in `backend/app/pity/config.py` traces back to this page. Re-check every patch.
Confidence: **H** official or large-sample data, **M** community model, **U** unconfirmed.

## 5★ rates
`p(x) = base` for x < S; `p(x) = base + (x − S + 1) × inc` for x ≥ S; capped at 1.

| Banner | base | S | inc | Hard | Avg pulls / 5★ |
|---|---|---|---|---|---|
| Character (301/400), Standard (200) | 0.6% | 74 | +6% | 90 | 62.30 |
| Weapon (302) | 0.7% | 63 | +7% | 80 (effectively 77) | 53.25 |
| Chronicled / Lightrace (500) | 0.6% (U: assumed = character) | 74 (U) | +6% (U) | 90 | — |

H (community). Source: OneBST's fit of 9.45M wishes, used by the Fandom wiki and GGanalysis.
- https://genshin-impact.fandom.com/wiki/Character_Event_Wish
- https://genshin-impact.fandom.com/wiki/Weapon_Event_Wish
- https://github.com/OneBST/GGanalysis/blob/main/GGanalysis/games/genshin_impact/gacha_model.py

## 4★
- Character, standard and chronicled banners: 5.1% base, 56.1% at pull 9, 100% at pull 10. Weapon banner: 6% base, 66% at pull 8, effectively 100% at pull 9. **H**
- A 5★ doesn't reset the 4★ counter. If a 4★ was due, it slips to the next pull. **H**
- Featured 4★: 50% on character banners and 75% on the weapon banner, guaranteed after a miss. Chronicled has no featured 4★. **H**

## Character event: 50/50 and Capturing Radiance (5.0+)
- A non-featured 5★ makes the next 5★ guaranteed featured. Pity and guarantee are shared by 301/400 and carry over between banners. **H**
- Official facts (5.0 Q&A, https://genshin.hoyoverse.com/en/news/detail/125274):
  - Radiance applies only on a 50/50.
  - Base trigger chance is 0.018%.
  - The consolidated featured rate is 55%.
  - It is guaranteed after losing 3 50/50s in a row. **H**
- Counter model (GGanalysis `CapturingRadianceModel`): **M**
  - The counter runs 0–3.
  - A loss adds 1; a natural win subtracts 1.
  - A Radiance trigger resets it to 1.
  - At 3, Radiance is guaranteed.
  - The model gives ≈54.5–55%.
  - The starting counter of accounts that existed at 5.0 is **U**.
- Wish history does **not** flag Radiance wins. **H**

## Weapon event
- A 5★ has a 75% chance of being one of the 2 featured weapons, guaranteed after a loss. **H**
- Epitomized Path has needed 1 fate point since 5.0. Fate points reset at banner end, when you get the chosen weapon, or when you change the choice. **H**
- Pity and the 75/25 guarantee carry over between banners. **H**
- The chosen weapon isn't in the API. **H**

## Chronicled Wish (4.5+) and Lightrace Wish (6.7+)
- 50% chance of the chosen item. 1 fate point. Pity carries over. Fate points reset at banner end. **H**
- A "loss" is another item from the banner's own list, which may include standard characters. **H**
- Lightrace shares pity with Chronicled and is recorded as gacha_type 500. **H** / **M**
- Sources:
  - https://genshin.hoyoverse.com/en/news/detail/122695
  - https://genshin-impact.fandom.com/wiki/Lightrace_Wish

## Beginners' Wish
- 20 pulls. Whether it shares pity with Standard is **U**; UIGF, paimon.moe and HoYo.Gacha all keep it separate.

## Standard pool (5★)
- Characters:
  - Diluc, Jean, Keqing, Mona, Qiqi (1.0)
  - Tighnari (3.1, 2022-09-28)
  - Dehya (3.6, 2023-04-12)
  - Yumemizuki Mizuki (5.5, 2025-03-26)
- No 5★ was added in 6.0–7.1.
- Weapons: the original 10.
- Source: https://genshin-impact.fandom.com/wiki/Wanderlust_Invocation/Change_History **H**

## Other 6.x–7.1 changes
- 6.0 added Masterless Stella Fortuna at C6+.
- 6.7 added Lightrace.
- 7.1 runs a free standard 5★ selector until 2026-11-03; those characters don't appear in wish history.
- No pity-rule changes. **H**
