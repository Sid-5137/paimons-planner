# What could come next

The planned app is finished. Nothing here is promised or started; it's a list to pick from.

## Worth doing first

1. **Character profiles for newer characters (6.x and 7.x).** They use profiles worked out from their
   kit text, which is right about sets but only roughly right about main stats, talents and roles. Add
   them to `data/profiles.yaml`, and check `support_value` in `data/party_rules.yaml` when a team looks
   odd: newer characters without an entry get 3.
2. **A real wish-link import.** Importing through a pasted wish link is tested only with made-up
   answers; the owner's wishes came in through account linking. Try it once with a real link.

## Known small issues

- Saving Team 1 and Team 2 at the same moment could let both take the same character.
- Saving Team 2 rates the team twice, which is only a little slower.
- Two parts of the Team 2 route have no test of their own (`_second_half`, and `better`/`delta`).

## Ideas

- A weapon recommender from the weapons you own.
- A shopping list of materials for your target levels, checked against your inventory. GOOD imports
  already read materials, but nothing uses them yet.
- Real damage numbers (character + weapon + artifacts + buffs), to check the team scores against.
- Your account's progress over time.
- The chance that an artifact reaches a target when levelled.
- Links from each character to guide sites. Link only, never copy.
- Notifications: resin nearly full, a banner ending, a domain open today.

**Open-source projects that could help** (check each licence first): Genshin Optimizer (MIT; formulas),
gcsim (team simulator; AGPLv3 since 2026-09-19, which matters if the app is hosted), and the KQM
Theorycrafting Library (how the mechanics work).

## If it's ever hosted again

Follow `HOSTING.md`. Before opening it to strangers, pick a new name ("Paimon" belongs to HoYoverse), use
a real domain, keep backups somewhere else, and watch for errors. The browser helper's store listing is
ready in `extension/store/PUBLISHING.md`.
