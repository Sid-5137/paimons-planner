import { api } from './api';
import type { Roster } from './types';

// The last roster read for each account, so going between the roster and a character's page
// (and back) shows at once instead of loading again. Always followed by a fresh read.
const kept = new Map<string, Roster>();

export function keptRoster(uid: string): Roster | null {
	return kept.get(uid) ?? null;
}

export async function readRoster(uid: string): Promise<Roster> {
	const roster = await api.characters(uid);
	kept.set(uid, roster);
	return roster;
}

/** Logging out, or another account logging in. */
export function forgetRosters(): void {
	kept.clear();
}
