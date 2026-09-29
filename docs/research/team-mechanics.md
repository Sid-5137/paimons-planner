# Team mechanics found in game text (scan of all 120 characters, 2026-09-30, v7.1)

Method: every passive and constellation sentence that mentions the party, a region mechanic or an element count, pulled from Snap.Metadata character files. 275 sentences across 97 characters (raw extract lives in the scratchpad, not in the repo). The summary below is in our own words; the team engine should encode these as structured rules in `data/party_rules.yaml`.

## Regional systems
- **Moonsign (Nod-Krai, 6.x)**
  - Several characters say "when X is in the party, the party's Moonsign increases by 1 level": Ineffa, Columbina and Jahoda, and likely every Moonsign character. The tiers are *Nascent Gleam* (level 1) and *Ascendant Gleam* (level 2+).
  - Many kits get their big upgrade only at **Ascendant Gleam**: Flins (Lunar-Charged +20%), Aino, Lauma, Nefer, Illuga, Jahoda, Linnea. So a lone Moonsign character underperforms; they need a second one.
  - "Is a Moonsign character" is a tag that other kits check (Linnea, Jahoda).
- **Lunar reactions:** Columbina converts party Electro-Charged / Bloom / Hydro-Crystallize into Lunar-Charged / Lunar-Bloom / Lunar-Crystallize. Other Nod-Krai kits scale on those. Older kits (Collei and others) now list Lunar-Bloom among their triggers.
- **Stellar reactions (Snezhnaya, 7.x):** Odette and Sandrone convert party Superconduct / Cryo Swirl into Stellar-Conduct / Stellar Swirl and boost their base DMG.
  - Vesna, Vodyanitsa and Varka gain from Stellar Swirl ("Radiance" states, "Polestar Field", "Stellar Glimmer").
  - Stellar kits want a converter and the right elements in the team.
- **Nightsoul (Natlan, 5.x):** party members' *Nightsoul Bursts* power Mavuika (ATK), Xilonen (DEF), Chasca (extra shots) and Citlali (Nightsoul points). They want other Nightsoul characters.
- **Hexerei (Hexenzirkel):** Nicole's buff upgrades instantly on a Hexerei character (Durin and others).

## Element-count and composition rules (examples)
- Varka: ≥2 Anemo, or ≥2 of one of Pyro/Hydro/Electro/Cryo. It's stronger with both.
- Zibai: +DEF per other Geo member; +EM per Hydro member.
- Chasca: Burning Shadowhunt Shots take the element of Pyro/Hydro/Cryo/Electro teammates.
- Xilonen: Source Samples match teammates' elements.
- Mona: Omen buffs Hydro-related reactions and crit for the party.
- Classic rules to encode as well: elemental resonances, Gorou (Geo count), Chevreuse (Pyro+Electro only), Nilou (Hydro+Dendro only), Kazuha/VV swirl shred, Furina (needs HP changes, so a healer), Lohen (Cryo reactions; talent-level check against teammates).

## Next step
Generate `party_rules.generated.yaml` (tags: moonsign, nightsoul, stellar/radiance, hexerei; reaction converters; element-count conditions) from these patterns. Then hand-review into `data/party_rules.yaml` for the team engine and the "what if X joins" pull value.
