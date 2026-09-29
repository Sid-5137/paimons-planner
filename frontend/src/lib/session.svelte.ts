import { api, ApiError, getMeta } from './api';
import type { AccountSummary, Meta } from './types';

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
	loaded = $state(false);
	error = $state<string | null>(null);

	get current(): AccountSummary | null {
		return this.accounts.find((a) => a.uid === this.uid) ?? this.accounts[0] ?? null;
	}

	async refresh(): Promise<void> {
		try {
			this.meta = await getMeta();
			this.accounts = await api.accounts();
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
