# Reactions: mechanics and the team engine's weights (2026-10, game 7.1)

Facts collected from mechanics sources: formulas, multipliers, crit rules, trigger limits, and what each
reaction needs in a team. The weights at the end are **ours**, worked out from these numbers. They are not copied from any tier list.
Code: `backend/app/recommend/teams.py` (`BASE_REACTIONS`, `SPECIAL_REACTIONS`).

Sources:

- [KQF] https://library.keqingmains.com/combat-mechanics/damage/damage-formula
- [KQT] https://library.keqingmains.com/combat-mechanics/elemental-effects/transformative-reactions
- [KQL] https://keqingmains.com/misc/lunar-reactions/
- [KQS] https://keqingmains.com/misc/stellar/
- [HW] https://wiki.hoyolab.com/m/genshin/entry/10450
- [TSL] https://timesaver.gg/blog/genshin-lunar-reactions-explained
- [TSS] https://timesaver.gg/blog/genshin-stellar-conduct-vs-stellar-swirl
- [ATH] https://allthings.how/how-stellar-glimmer-works-in-genshin-impact-stellar-conduct-and-stellar-swirl/
- [VV] https://genshin-builds.com/en/artifact/viridescent_venerer
- Cryo Traveler facts: https://game8.co/games/Genshin-Impact/archives/613906

Character kit text comes from the game data itself (Snap.Metadata `Avatar/*.json`, read 2026-10-12).

## Categories

Lv90 level multiplier L = 1446.85 [KQF].

### Amplifying: Vaporize, Melt

- Damage multiplier is M × (1 + 2.78·EM/(1400+EM) + bonus), where M = 2 forward and 1.5 reverse [KQF].
- It multiplies the trigger's own hit, crit included. The main damage dealer has to be the one triggering it, so the engine's `carry` check applies.

### Additive: Aggravate, Spread

- The hit gains a flat 1.15 or 1.25 × L × (1 + 5·EM/(1200+EM)) of base damage, and that added damage can crit [KQF].
- Value depends on the trigger's hit count, so the carry should be Electro (Aggravate) or Dendro (Spread).

### Transformative: Overloaded, Electro-Charged, Superconduct, Swirl, Bloom, Hyperbloom, Burgeon, Burning, Shattered

- Damage is M × L × (1 + 16·EM/(2000+EM)). It ignores DEF and cannot crit [KQF].
- M per reaction: Hyperbloom, Burgeon and Shattered 3; Overloaded 2.75; Electro-Charged (per tick) and Bloom 2; Superconduct 1.5; Swirl 0.6; Burning 0.25 [KQF].
- Trigger limits [KQT]:
  - Overloaded has a 0.5 s ICD.
  - Swirl can trigger twice per 0.5 s.
  - Bloom-family reactions share 2 per 0.5 s, with at most 5 cores.
  - Electro-Charged ticks about once a second.

### Lunar (6.0+, Nod-Krai)

- **Converters**: a converter's kit turns the party's reaction into its Lunar version [KQL].
  - Electro-Charged → Lunar-Charged: Ineffa, Flins, Columbina.
  - Bloom → Lunar-Bloom: Lauma, Nefer, Columbina.
  - Hydro Crystallize → Lunar-Crystallize: Zibai, Linnea, Columbina.
  - Only the 5★ Moonsign characters convert.
- **Lunar damage rules**: it can crit, ignores DEF and Elemental DMG%, and has its own EM bonus of 6·EM/(EM+2000) [KQL][HW].
- **Lunar-Charged**: each tick is 1.8 × L × (1 + base bonus) × (1 + EM bonus + Lunar bonus) [HW].
  - Several characters' contributions add up: the top one in full, the second at ½, the rest at 1/12 [KQL][TSL].
  - Converters raise the base damage by up to 14%.
- **Lunar-Bloom** does no damage itself. It feeds the converters' talents (Verdant Dew) [KQL].
- **Lunar-Crystallize** has a coefficient of 1.6 and no global ICD [KQL].
- **Moonsign**:
  - One Moonsign character gives Nascent Gleam; two or more give Ascendant Gleam.
  - With Ascendant Gleam, a non-Moonsign member's Skill or Burst gives the party up to +36% Lunar damage [KQL][TSL].

### Stellar (6.7 Stellar-Conduct, 7.0 Stellar Swirl, Snezhnaya)

- **Converters** ("Stellar Jubilee" passives, from the game data):
  - Odette and Sandrone: Superconduct → Stellar-Conduct and Cryo Swirl → Stellar Swirl, with base damage up to +14%.
  - Vesna: Cryo Swirl only, up to +14%.
  - **Cryo Traveler**: both conversions, up to +7% ("Illusory Frostmirror") [TSS][G8 Cryo Traveler].
- **Stellar damage rules** ("Stellar Glimmer"): it can crit, ignores DEF and Elemental DMG%, and has an EM bonus of 6·EM/(EM+2000) [KQS][TSS].
- **Stellar-Conduct** (Cryo + Electro) does no damage itself.
  - It creates a **Polestar Field**: −40% Physical RES, plus a Stellar-Conduct coefficient of 1.0–2.0 and +20–40% Cryo/Electro DMG that grow with the Cryo/Electro hits counted [KQS].
  - The damage comes from the talents of characters in Radiance: the converters, Alyosha (+20% Stellar-Conduct DMG), and Witch's Revelation characters [KQS].
  - Any Stellar-Conduct in a party with a converter makes the field. No particular character is needed [KQS].
- **Stellar Swirl** (Anemo on Cryo): the trigger hit has a coefficient of 0.75 and makes a Stellar Vortex.
  - The vortex explodes after 3 s for Cryo damage, at a coefficient of 2, or 3 from the third trigger.
  - Contributions add up as with Lunar [KQS][TSS].
- **Radiance**: Radiance: Stellar Swirl lasts 8 s after a party member's Stellar Swirl; Radiance: Stellar-Conduct applies inside a Polestar Field. This switches on the Stellar parts of kits (game data).
- **Supports** (game data):
  - Yumemizuki Mizuki raises Swirl and Stellar Swirl damage with her EM, and her Stellar Swirl gains crit.
  - Vodyanitsa's Wandering Vortex gives −35% Anemo RES and +60% Stellar Swirl Crit DMG. She doesn't convert.
  - Viridescent Venerer 4pc: Stellar Swirl +20% and −40% Cryo RES [VV].

## Per trigger, worked out

Assumptions: Lv90, 800 EM, crit 60%/120%, enemy RES 10%. For comparison, a 200% ATK hit is about 5.4k.

- Hyperbloom, Burgeon and Shattered: about 21.8k, no crit.
- Overloaded: about 20.0k.
- Vaporize or Melt (forward): about 21.6k on that hit.
- Lunar-Charged tick: about 12.5k with one contributor, 18.7k with two equal ones, and +13% with Ascendant Gleam.
- Stellar Swirl: a full Lv2 vortex cycle is about 21.8k per ~3 s.
- Aggravate or Spread: about 11.4k–12.0k per hit.

Lunar and Stellar reaction hits aren't bigger per trigger. They win because:

- they can crit;
- contributions add up;
- the bonus pools are deep: converters, Moonsign, sets such as Heart of the Furnace (+50% Stellar Glimmer), and the Polestar Field's ×2 coefficient;
- talent damage built on them is high.

## The engine's weights (0-10) and why

| Reaction | Weight | Needs | Why |
|---|---|---|---|
| Lunar-Charged | 9 | Electro + Hydro + converter | Crits, ignores DEF, contributions add up, the deepest buff pool |
| Stellar-Conduct | 9 | Cryo + Electro + converter | Polestar Field ×2 coefficient, +40% Cryo/Electro DMG, −40% Physical RES; KQM rates its teams above Stellar Swirl's |
| Stellar Swirl | 8.5 | Anemo + Cryo + converter | Crits, vortex coefficient up to 3, contributions add up; one vortex per 3 s |
| Lunar-Bloom | 7 | Hydro + Dendro + converter | Carried by talents; capped by Verdant Dew |
| Lunar-Crystallize | 7 | Geo + Hydro + converter | Coefficient 1.6, no ICD |
| Vaporize, Melt | 7 | the main damage dealer triggers it | ×2.7–4 on the trigger's hit |
| Hyperbloom | 7 | Dendro + Hydro + Electro | 21.8k per trigger |
| Spread / Aggravate | 6.5 / 6 | Dendro / Electro main damage dealer | ×2.1–2.2 per hit |
| Freeze, Bloom, Swirl | 5 | | Crowd control / core-capped / support (spreading, RES shred) |
| Overloaded | 4.5 | | 20k but a 0.5 s ICD and knockback |
| Electro-Charged, Burgeon | 4 | | Replaced by Lunar-Charged when there's a converter; Burgeon hits the user too |
| Superconduct, Burning | 3 | | Low damage; Superconduct becomes Stellar-Conduct with a converter |
| Crystallize | 2 | | Shields only |

### How a team's reactions become points

- **What counts**: the headline reaction counts in full, plus a quarter of the next one, at 1.6 points per weight.
- **Main damage dealer**: if the main damage dealer doesn't take part, an amplifying or additive reaction counts at 65%, and a Lunar or Stellar one at 80%.
- **Contributors**: three or more characters adding to Lunar-Charged or Stellar Swirl add 0.5 weight.
- **Swirl** is never the headline reaction when the team makes another one.
- **Converters replace base reactions**: Lunar-Charged replaces Electro-Charged; Stellar-Conduct replaces Superconduct; Lunar-Bloom replaces Bloom, Hyperbloom and Burgeon.
- **Exact search**: the search stays exact, because the elements' bound uses full weights and a converter's bound carries its special reaction's points.
- **Resonance**: when the headline reaction is Lunar or Stellar, Pyro (+25% ATK) and Geo (+15% DMG) resonance count half, since that damage ignores DMG% bonuses and runs on Elemental Mastery. Halving only lowers a score, so the search's bound still holds.

## 7.1 evidence for the Stellar weights (read 2026-10-12)

Stellar-Conduct went from 8 to 9 and Stellar Swirl from 7.5 to 8.5 (Melt and Vaporize stay at 7).

- **Usage:** in the Spiral Abyss cycle from Sep 16 to Oct 16, all of the top 5 first-half teams were Stellar. The second half was led by Lunar-Charged. The first half had a Swirl/Stellar Swirl blessing, which inflates those numbers.
  - One usage site (n = 1,374) had Odette at 77% and Mizuki at 25%, with Diluc and Xiangling at 0%.
  - Sources: [genshin-builds](https://genshin-builds.com/en/abyss/teams) and [AZA.GG](https://genshin.aza.gg/spiral-abyss).
- **KQM** ([Stellar guide](https://keqingmains.com/misc/stellar-reaction-guide/), [Sandrone](https://keqingmains.com/q/sandrone-quickguide/), 7.0–7.1): Stellar-Conduct teams beat Stellar Swirl teams, and Lunar-Charged is a viable alternative.
- **Cryo Traveler as the only converter** works. Their bonus is +7% at 2000 ATK, against +14% for Odette, Sandrone and Vesna. 5★ converters mostly add the rest of their kits.
  - Sources: [Game8](https://game8.co/games/Genshin-Impact/archives/613906) (read only) and [allthings.how](https://allthings.how/spiral-abyss-floor-12-first-half-best-mizuki-stellar-swirl-team-7-1/).
- **Mizuki:** most of her Stellar damage comes from the free Witch's Revelation upgrade (a world quest, Lv70+). HoYoLAB doesn't show whether a player has it, so the engine assumes they do.
  - Sources: [KQM Mizuki](https://keqingmains.com/q/mizuki-quickguide/) and [Timesaver](https://timesaver.gg/blog/genshin-mizuki-build).
- **What drives Stellar damage:** EM and crit drive it far more than level (direct Stellar damage has no level multiplier). Only the top two contributors count.

## Team engine v3 rules (2026-10-21)

Our own rules, from elemental gauge mechanics ([KQM elemental gauge theory](https://library.keqingmains.com/combat-mechanics/elemental-effects/elemental-gauge-theory)). Each one only lowers a score, except the EM-sharer bonus, which is counted in the search's upper bound. So the exact search stays exact.

- **Interference** (`INTERFERES`): each element in the team that pulls a reaction's aura into a different reaction costs that reaction 15% of its worth, down to 55% at most.
  - Examples: Pyro melts the Cryo that Stellar Swirl swirls, and Hydro blooms the Dendro that Spread needs.
  - Not interference: Electro for Stellar Swirl (with a converter it becomes Stellar-Conduct), Hydro for Stellar Swirl (frozen enemies still swirl Cryo), and Electro for Bloom (Hyperbloom is its own reaction).
- **The carry's own element** (`CARRY_INTERFERES` ×0.6): the main damage dealer is on the field most of the time, so a reaction their element fights barely happens. Example: Diluc's Pyro in a Stellar-Conduct team.
- **Off-field source** (`NO_OFF_FIELD_SOURCE` ×0.85): Vaporize, Melt, Spread, Aggravate and Freeze through the main damage dealer need a teammate who applies the other element from off the field. That means a Sub-DPS or an off-field kit.
- **Energy** (−3): a burst of 80+ Energy with no battery and no same-element teammate.
- **Focus on one reaction** (2026-10-21): the second reaction's quarter only counts when it helps the headline (`_complements`):
  - **Helpers:** Swirl and Crystallize (support), the Quicken family (Spread, Aggravate, Hyperbloom), and Freeze with Stellar Swirl (frozen enemies keep their Cryo).
  - **Competitors:** any other reaction that shares an element with the headline splits that element, adds nothing, and gets a con.
  - **Stellar-Conduct and Stellar Swirl** compete for the same Cryo (Electro takes it for one, Anemo for the other), so each is in the other's `INTERFERES`. That's also why guides list separate teams for the two.
- **EM sharers** (+2.5 each, at most 2):
  - When the headline reaction runs on Elemental Mastery alone (Lunar, Stellar, transformative), teammates whose kits raise the party's EM add points.
  - The generator detects those kits as `kit.roles.em_buffer`. Sucrose, Nahida, Heizou and Albedo count. Kazuha doesn't: his bonus is DMG% based on his own EM, and Stellar damage ignores DMG%.

### Checked against guides (read 2026-10-21; nothing copied into data/)

Teams the engine builds from mechanics, compared with the shape guides recommend:

- **Stellar Swirl:** an on-field Anemo driver, a Cryo converter, and an EM-sharing Anemo support or a Cryo healer. With the owner's roster, the engine's pick (Cryo Traveler, Mizuki, Qiqi, Sucrose) is the F2P team KQM lists.
  - Sources: [Game8 Mizuki](https://game8.co/games/Genshin-Impact/archives/492414), [Game8 Cryo Traveler](https://game8.co/games/Genshin-Impact/archives/613906), [KQM Mizuki](https://keqingmains.com/q/mizuki-quickguide/).
- **Stellar-Conduct:** a converter, off-field Electro and Cryo, with no Pyro carry. Before the carry rule, the engine put Diluc in one.
- **Diluc:** Melt or Vaporize with off-field Cryo or Hydro appliers, which is the off-field source rule. Source: [Game8 Diluc](https://game8.co/games/Genshin-Impact/archives/297518).

