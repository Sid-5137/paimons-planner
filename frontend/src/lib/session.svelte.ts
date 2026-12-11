import { adoptProfileKey, api, ApiError, forgetProfileKey, getMeta } from './api';
import { forgetRosters } from './roster';
import type { AccountSummary, Meta, ProfileInfo } from './types';

const UID_STORAGE = 'pp.uid';
// On the owner's own address there are no keys, so logging out is remembered in the browser.
const SIGNED_OUT = 'pp.signedOut';

function remembered(key = UID_STORAGE): string | null {
	try {
		return localStorage.getItem(key);
	} catch {
		return null;
	}
}

function remember(key: string, value: string | null): void {
	try {
		if (value === null) localStorage.removeItem(key);
		else localStorage.setItem(key, value);
	} catch {
		/* private mode: fine */
	}
}

class Session {
	accounts = $state<AccountSummary[]>([]);
	uid = $state<string | null>(remembered());
	meta = $state<Meta | null>(null);
	profile = $state<ProfileInfo | null>(null);
	loaded = $state(false);
	error = $state<string | null>(null);
	/** Logged out on the owner's address: nothing is shown until "Log in". */
	signedOut = $state(remembered(SIGNED_OUT) === '1');
	/** The "Log out?" dialog is open (any page can ask for it). */
	askLogout = $state(false);

	get current(): AccountSummary | null {
		return this.accounts.find((a) => a.uid === this.uid) ?? this.accounts[0] ?? null;
	}

	async refresh(): Promise<void> {
		try {
			this.meta = await getMeta();
			if (this.meta.mode === 'local' && this.signedOut) {
				this.accounts = [];
				this.profile = null;
				this.uid = null;
				this.error = null;
				return;
			}
			[this.accounts, this.profile] = await Promise.all([api.accounts(), api.profile()]);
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
		this.askLogout = false;
		forgetRosters();
		if (this.meta?.mode === 'local') {
			this.signedOut = true; // the owner's address: hide everything until "Log in"
			remember(SIGNED_OUT, '1');
		} else {
			forgetProfileKey(); // the public site: this browser forgets its profile
		}
		this.accounts = [];
		this.profile = null;
		this.uid = null;
		remember(UID_STORAGE, null);
		await this.refresh();
	}

	/** Log back in on the owner's address. */
	async logIn(): Promise<void> {
		this.signedOut = false;
		remember(SIGNED_OUT, null);
		await this.refresh();
	}

	/** Logging in brought back an earlier planner: switch this browser to it. */
	async signIn(key: string): Promise<void> {
		adoptProfileKey(key);
		forgetRosters();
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
