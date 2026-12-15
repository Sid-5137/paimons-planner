# Team 2 for Spiral Abyss: design (2026-12-13)

## Why

The owner asked for a second team slot on the Teams page ("where I put my team 2 characters") and for suggestions for Team 2 that don't share anyone with Team 1, "to fight in Spiral". Spiral Abyss floor 12 has two halves, and a character can only be in one of the two teams, so a full clear needs 8 different built characters. Today "Your team now" (Teams → My team) holds one team. The Endgame page's Abyss tab picks two teams by itself, but it ignores the team the player saved.

## Goals

- Teams → My team shows **Team 1 · first half** (the existing "Your team now", same data) and, under it, **Team 2 · second half**.
- The player taps Team 2's 4 characters. **The two teams never share a character:** each picker greys out the other team's characters ("In Team 1" / "In Team 2"), and the server refuses a save that would share one.
- **Before Team 2 is set:** "Best Team 2 from your other characters": the 3 best teams of built characters not in Team 1, ranked for this Abyss period's floor 12 second half (team score plus that half's fit bonus, as the Endgame page ranks halves), each with why it fits and a "Use as Team 2" button.
- **Once Team 2 is set:** its rating, swaps that never take a Team 1 character, and the best possible Team 2 when it scores higher than the player's, with "Use it".
- Team 1's swaps stop suggesting Team 2's characters.
- Fewer than 8 built characters: Team 2 says how many more need building.
- No Team 1 yet: Team 2 asks the player to pick Team 1 first (no suggestions).

## Non-goals

- Changing the Endgame page's own plan or the Dashboard's team card.
- Choosing which half Team 1 fights: Team 1 is the first half, Team 2 the second.
- Characters the player doesn't own in Team 2 (same rule as Team 1).

## Anti-goals

- A suggested Team 2 that shares a character with Team 1.
- Any saved state where Team 1 and Team 2 share a character.

## Approaches

1. **A Team 2 section on the Teams page, reusing the team engine and the Abyss half fit** (chosen: it's where the owner asked for it, and the scoring already exists).
2. On the Endgame page's Abyss tab: rejected, the owner asked for the Teams page.
3. Ignore this Abyss period and rank by team score only: rejected, it's for Spiral; the period's second-half fit is used when known.

## Decided how

- **Storage:** a new table `SecondTeam` (account_id primary key, updated_at, members JSON), the same shape as `CurrentTeam`; deleted with the account. A new table needs no migration.
- **API:** `GET/PUT/DELETE /api/accounts/{uid}/teams/second`. PUT refuses characters in Team 1 (400 "Bennett is already in Team 1."), characters the player doesn't own, and repeats. `PUT /teams/current` refuses characters in Team 2 the same way. `GET /teams/current` also returns `second` (Team 2's names or null) so Team 1's picker can grey them out.
- **Built** means the team engine's usable characters (`power > 0`).
- **This period** is the Abyss period running now in the game data (as the Endgame page finds it); with none, the fit bonus is 0 and suggestions rank by team score.
- **Varied suggestions:** each suggested team shares at most 2 members with the ones above it, as the Best tab's teams do.

## Left to the builder

The component split, exact copy, and layout details within the existing "My team" look.
