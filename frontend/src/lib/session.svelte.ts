import { adoptProfileKey, api, ApiError, forgetProfileKey, getMeta } from './api';
import type { AccountSummary, Meta, ProfileInfo } from './types';

const UID_STORAGE = 'pp.uid';

function remembered(): string | null {
	try {
		return localStorage.getItem(UID_STORAGE);
	} catch {
		return null;
	}
}

class Session {
	accounts = $state<AccountSummary[]>([]);
	uid = $state<string | null>(remembered());
	meta = $state<Meta | null>(null);
	profile = $state<ProfileInfo | null>(null);
	loaded = $state(false);
	error = $state<string | null>(null);

	get current(): AccountSummary | null {
		return this.accounts.find((a) => a.uid === this.uid) ?? this.accounts[0] ?? null;
	}

	async refresh(): Promise<void> {
		try {
			this.meta = await getMeta();
			this.accounts = await api.accounts();
			this.profile = await api.profile();
			if (!this.accounts.some((a) => a.uid === this.uid)) {
				this.uid = this.accounts[0]?.uid ?? null;
			}
			this.error = null;
		} catch (e) {
			this.error = e instanceof ApiError ? e.message : 'Something went wrong.';
		} finally {
			this.loaded = true;
		}
	}

	/** Log out: forget this browser's profile and clear everything shown. */
	async logout(): Promise<void> {
		forgetProfileKey();
		this.accounts = [];
		this.profile = null;
		this.uid = null;
		try {
			localStorage.removeItem(UID_STORAGE);
		} catch {
			/* private mode: fine */
		}
		await this.refresh(); // a fresh, empty profile
	}

	/** Logging in brought back an earlier planner: switch this browser to it. */
	async signIn(key: string): Promise<void> {
		adoptProfileKey(key);
		await this.refresh();
	}

	/** The name to show for this person: the username they chose, never an in-game name. */
	get displayName(): string {
		return this.profile?.username || (this.meta?.mode === 'local' ? 'You' : 'Traveler');
	}

	select(uid: string): void {
		this.uid = uid;
		try {
			localStorage.setItem(UID_STORAGE, uid);
		} catch {
			/* private mode: fine */
		}
	}
}

export const session = new Session();
