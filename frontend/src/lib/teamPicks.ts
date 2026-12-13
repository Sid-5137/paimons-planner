// The Abyss team pickers' rules: a character fights in only one half, a team has 4.

/** Whether a character's tile can be tapped. A picked one can always be untapped. */
export function canTap(name: string, picks: string[], taken: string[]): boolean {
	if (picks.includes(name)) return true;
	return !taken.includes(name) && picks.length < 4;
}

/** The picks that can still be used: owned, and not in the other team. */
export function usablePicks(picks: string[], owned: string[], taken: string[]): string[] {
	return picks.filter((n) => owned.includes(n) && !taken.includes(n));
}
