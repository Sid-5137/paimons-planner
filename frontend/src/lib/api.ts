import type {
	AccountSummary,
	AdminOverview,
	ProfileInfo,
	GameDataInfo,
	ArtifactsView,
	Balances,
	Schedule,
	WishlistItem,
	CatalogCharacter,
	CustomTeams,
	Endgame,
	FarmingPlan,
	TeamsResponse,
	WhatIf,
	LiveStatus,
	PlayedTeams,
	CurrentTeam,
	SecondTeam,
	TeamsWith,
	FocusedReaction,
	RatedTeam,
	AccountMap,
	MapCatalog,
	MapSpots,
	LinkInfo,
	LoginResponse,
	Roster,
	ImportStatus,
	Meta,
	Overview,
	PlanResult,
	PullPlan,
	GoalsResult,
	TrackId,
	WishRow
} from './types';

const KEY_STORAGE = 'pp.profileKey';

export class ApiError extends Error {
	constructor(
		public status: number,
		public code: string,
		message: string
	) {
		super(message);
	}
}

function storage(): Storage | null {
	try {
		return window.localStorage;
	} catch {
		return null;
	}
}

let meta: Promise<Meta> | null = null;

// Hosted mode identifies a browser by a private profile key (local mode needs none). It's
// kept in localStorage, and in memory too for browsers that block storage.
let memoryKey: string | null = null;
let creating: Promise<string> | null = null;

/** Use another key for this browser (logging in brought back an earlier planner). */
export function adoptProfileKey(key: string): void {
	memoryKey = key;
	try {
		storage()?.setItem(KEY_STORAGE, key);
	} catch {
		/* storage is full or blocked: kept for this visit */
	}
}

/** A private link (`/#key=…`) opened on another device: adopt its key, then tidy the URL.
 *  True if there was one. */
export function adoptKeyFromLink(): boolean {
	const m = /[#&]key=([A-Za-z0-9_-]{16,})/.exec(globalThis.location?.hash ?? '');
	if (!m) return false;
	adoptProfileKey(m[1]);
	history.replaceState(null, '', window.location.pathname + window.location.search);
	return true;
}

/** Log out: this browser forgets its profile (the data stays on the server). */
export function forgetProfileKey(): void {
	memoryKey = null;
	storage()?.removeItem(KEY_STORAGE);
}

// An admin's console session on the public site (after the passcode), for this tab only.
const ADMIN_SESSION = 'pp.adminSession';
export function adminSession(): string | null {
	try {
		return sessionStorage.getItem(ADMIN_SESSION);
	} catch {
		return null;
	}
}
export function setAdminSession(token: string | null): void {
	try {
		if (token) sessionStorage.setItem(ADMIN_SESSION, token);
		else sessionStorage.removeItem(ADMIN_SESSION);
	} catch {
		/* blocked storage: the passcode is asked again */
	}
}

export function currentProfileKey(): string | null {
	return memoryKey ?? storage()?.getItem(KEY_STORAGE) ?? null;
}

async function profileKey(): Promise<string> {
	const known = currentProfileKey();
	if (known) return known;
	// Requests made at the same moment share one new profile.
	creating ??= fetch('/api/profile', { method: 'POST' })
		.then(async (res) => {
			if (!res.ok)
				throw new ApiError(
					res.status,
					'profile',
					'Could not start your private profile. Try again in a few minutes.'
				);
			const key = (await res.json()).key as string;
			memoryKey = key;
			storage()?.setItem(KEY_STORAGE, key);
			return key;
		})
		.finally(() => (creating = null));
	return creating;
}

async function profileHeaders(): Promise<Record<string, string>> {
	const m = await getMeta();
	if (m.mode === 'local') return {};
	adoptKeyFromLink();
	return { 'X-Profile-Key': await profileKey() };
}

async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
	const headers: Record<string, string> = {
		...(await profileHeaders()),
		...(init.headers as Record<string, string>)
	};
	const admin =
		path.startsWith('/api/admin') || path.startsWith('/api/gamedata') ? adminSession() : null;
	if (admin) headers['X-Admin-Session'] = admin;
	let res: Response;
	try {
		res = await fetch(path, { ...init, headers });
	} catch {
		throw new ApiError(0, 'offline', "Can't reach the Paimon's Planner server. Is it running?");
	}
	if (res.status === 401 && retry && headers['X-Profile-Key']) {
		// The server doesn't know this key (a mistyped private link, or a reset site):
		// start a fresh profile once instead of failing everywhere.
		memoryKey = null;
		storage()?.removeItem(KEY_STORAGE);
		return request<T>(path, init, false);
	}
	if (res.status === 204) return undefined as T;
	const body = await res.json().catch(() => ({}));
	if (!res.ok) {
		const fallback =
			res.status >= 500
				? 'Something went wrong on our side. Please try again in a moment; if it keeps happening, use "Report a problem" at the bottom of the page.'
				: `Request failed (${res.status})`;
		// (FastAPI's own "that isn't a valid value" answer has a list here, not a sentence.)
		const detail = typeof body.detail === 'string' ? body.detail : null;
		const invalid = res.status === 422 ? "Something you typed isn't valid. Check it?" : null;
		throw new ApiError(
			res.status,
			body.code ?? 'error',
			String(body.message ?? detail ?? invalid ?? fallback)
		);
	}
	return body as T;
}

function json(method: string, data: unknown): RequestInit {
	return {
		method,
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(data)
	};
}

export function getMeta(): Promise<Meta> {
	meta ??= fetch('/api/meta')
		.then((r) => {
			if (!r.ok) throw new ApiError(r.status, 'error', `Request failed (${r.status})`);
			return r.json() as Promise<Meta>;
		})
		.catch(() => {
			meta = null; // ask again next time
			throw new ApiError(0, 'offline', "Can't reach the Paimon's Planner server. Is it running?");
		});
	return meta;
}

export const api = {
	accounts: () => request<AccountSummary[]>('/api/accounts'),
	overview: (uid: string) => request<Overview>(`/api/accounts/${uid}/overview`),
	wishes: (
		uid: string,
		params: { track?: TrackId | ''; min_rank?: number; q?: string; limit?: number; offset?: number }
	) => {
		const qs = new URLSearchParams();
		for (const [k, v] of Object.entries(params)) {
			if (v !== undefined && v !== '' && v !== null) qs.set(k, String(v));
		}
		return request<{ total: number; items: WishRow[] }>(`/api/accounts/${uid}/wishes?${qs}`);
	},
	startImport: (url: string) => request<{ id: string }>('/api/imports', json('POST', { url })),
	importStatus: (id: string) => request<ImportStatus>(`/api/imports/${id}`),
	importUigf: (file: File) => {
		const form = new FormData();
		form.append('file', file);
		return request<{
			accounts: { uid: string; records: number; added: number; skipped: number }[];
		}>('/api/imports/uigf', { method: 'POST', body: form });
	},
	setTarget: (uid: string, banner_id: string, target: string | null) =>
		request<Overview>(`/api/accounts/${uid}/targets`, json('PUT', { banner_id, target })),
	setTrack: (
		uid: string,
		track: TrackId,
		body: { history_complete: boolean; guarantee: 'yes' | 'no' | null; radiance: number | null }
	) => request<Overview>(`/api/accounts/${uid}/tracks/${track}`, json('PUT', body)),
	deleteAccount: (uid: string) => request<void>(`/api/accounts/${uid}`, { method: 'DELETE' }),
	// The owner only: a private link that opens their own data on the friends' site.
	makePhoneLink: () => request<{ key: string }>('/api/profile/phone-link', { method: 'POST' }),
	removePhoneLink: () => request<void>('/api/profile/phone-link', { method: 'DELETE' }),
	admin: () => request<AdminOverview>('/api/admin'),
	adminUnlock: (passcode: string) =>
		request<{ token: string | null }>('/api/admin/session', json('POST', { passcode })),
	adminLock: () => request<void>('/api/admin/session', { method: 'DELETE' }),
	grantAdmin: (id: string, passcode: string) =>
		request<{ ok: true }>(`/api/admin/people/${id}/admin`, json('POST', { passcode })),
	revokeAdmin: (id: string) => request<void>(`/api/admin/people/${id}/admin`, { method: 'DELETE' }),
	adminBackup: () =>
		request<{ file: string; bytes: number }>('/api/admin/backup', { method: 'POST' }),
	exportUrl: (uid: string) => `/api/accounts/${uid}/export`,
	plan: (body: unknown) => request<PlanResult>('/api/planner', json('POST', body)),
	links: () => request<{ secure_storage: boolean; links: LinkInfo[] }>('/api/link'),
	linkHandoff: () => request<{ key: string | null }>('/api/link/handoff'),
	profile: () => request<ProfileInfo>('/api/profile'),
	setUsername: (username: string) =>
		request<ProfileInfo>('/api/profile', json('PUT', { username })),
	scheduleDeletion: () => request<ProfileInfo>('/api/profile/deletion', { method: 'POST' }),
	cancelDeletion: () => request<ProfileInfo>('/api/profile/deletion', { method: 'DELETE' }),
	helperCode: () =>
		request<{ code: string; expires_in: number }>('/api/link/helper-code', { method: 'POST' }),
	login: (body: {
		account: string;
		password: string;
		flow_id?: string | null;
		captcha?: Record<string, string> | null;
		email_code?: string | null;
		new_code?: boolean;
	}) => request<LoginResponse>('/api/link/login', json('POST', body)),
	linkCookies: (cookies: string) =>
		request<{ status: 'linked'; link: LinkInfo }>('/api/link/cookies', json('POST', { cookies })),
	syncLink: (id: number) => request<{ id: string }>(`/api/link/${id}/sync`, { method: 'POST' }),
	unlink: (id: number) => request<void>(`/api/link/${id}`, { method: 'DELETE' }),
	characters: (uid: string) => request<Roster>(`/api/accounts/${uid}/characters`),
	/** `refresh: false`: the saved copy, at once (a fresh one may have to ask HoYoLAB). */
	status: (uid: string, refresh = true) =>
		request<LiveStatus>(`/api/accounts/${uid}/status?refresh=${refresh}`),
	teams: (uid: string) => request<TeamsResponse>(`/api/accounts/${uid}/teams`),
	playedTeams: (uid: string) => request<PlayedTeams>(`/api/accounts/${uid}/teams/played`),
	focusTeams: (uid: string, reaction: string) =>
		request<FocusedReaction>(
			`/api/accounts/${uid}/teams/focus?reaction=${encodeURIComponent(reaction)}`
		),
	teamsWith: (uid: string, name: string) =>
		request<TeamsWith>(`/api/accounts/${uid}/teams/with/${encodeURIComponent(name)}`),
	currentTeam: (uid: string) => request<CurrentTeam>(`/api/accounts/${uid}/teams/current`),
	setCurrentTeam: (uid: string, names: string[]) =>
		request<CurrentTeam>(`/api/accounts/${uid}/teams/current`, json('PUT', { names })),
	secondTeam: (uid: string) => request<SecondTeam>(`/api/accounts/${uid}/teams/second`),
	setSecondTeam: (uid: string, names: string[]) =>
		request<SecondTeam>(`/api/accounts/${uid}/teams/second`, json('PUT', { names })),
	rateTeam: (uid: string, names: string[]) =>
		request<RatedTeam>(
			`/api/accounts/${uid}/teams/rate?${names.map((n) => `names=${encodeURIComponent(n)}`).join('&')}`
		),
	whatIf: (uid: string, names: string[]) =>
		request<WhatIf>(
			`/api/accounts/${uid}/teams/whatif?${names.map((n) => `names=${encodeURIComponent(n)}`).join('&')}`
		),
	customTeams: (uid: string, names: string[], around: string[], needs: string[] = []) =>
		request<CustomTeams>(
			`/api/accounts/${uid}/teams/custom?${[
				...names.map((n) => `names=${encodeURIComponent(n)}`),
				...around.map((n) => `around=${encodeURIComponent(n)}`),
				...needs.map((n) => `needs=${encodeURIComponent(n)}`)
			].join('&')}`
		),
	artifacts: (uid: string) => request<ArtifactsView>(`/api/accounts/${uid}/artifacts`),
	importGood: (uid: string, file: File) => {
		const form = new FormData();
		form.append('file', file);
		return request<{ characters: number; weapons: number; artifacts: number; unknown: string[] }>(
			`/api/accounts/${uid}/good`,
			{ method: 'POST', body: form }
		);
	},
	forgetGood: (uid: string) =>
		request<{ ok: boolean }>(`/api/accounts/${uid}/good`, { method: 'DELETE' }),
	gamedata: () => request<GameDataInfo>('/api/gamedata'),
	refreshGamedata: () =>
		request<{ status: 'current' | 'updated' | 'rejected' | 'busy' }>('/api/gamedata/refresh', {
			method: 'POST'
		}),
	lookupUid: (uid: string) =>
		request<{
			uid: string;
			nickname: string | null;
			adventure_rank: number | null;
			characters: number;
			hidden: boolean;
			cached: boolean;
		}>(`/api/enka/${uid}`, { method: 'POST' }),
	feedback: (body: { message: string; page: string; contact: string }) =>
		request<void>('/api/feedback', json('POST', body)),
	farming: (uid: string) => request<FarmingPlan>(`/api/accounts/${uid}/farming`),
	endgame: (uid: string) => request<Endgame>(`/api/accounts/${uid}/endgame`),
	mapCatalog: () => request<MapCatalog>('/api/map'),
	mapSpots: (mapId: number) => request<MapSpots>(`/api/map/${mapId}`),
	mapSpotNote: (mapId: number, id: number) =>
		request<{ note: string; image: string }>(`/api/map/${mapId}/spots/${id}`),
	accountMap: (uid: string) => request<AccountMap>(`/api/accounts/${uid}/map`),
	markSpots: (uid: string, mapId: number, ids: number[], done: boolean) =>
		request<{ done: AccountMap['done'] }>(
			`/api/accounts/${uid}/map/done`,
			json('PUT', { map_id: mapId, point_ids: ids, done })
		),
	catalogCharacters: () => request<CatalogCharacter[]>('/api/catalog/characters'),
	schedule: (uid: string) => request<Schedule>(`/api/accounts/${uid}/schedule`),
	wishlist: (uid: string) => request<WishlistItem[]>(`/api/accounts/${uid}/wishlist`),
	pullPlan: (uid: string, body: unknown) =>
		request<PullPlan>(`/api/accounts/${uid}/pull-plan`, json('POST', body)),
	pullGoals: (uid: string, body: unknown) =>
		request<GoalsResult>(`/api/accounts/${uid}/pull-plan/goals`, json('POST', body)),
	addWish: (
		uid: string,
		body: {
			name: string;
			copies: number;
			target_label: string | null;
			target_date: string | null;
			future?: boolean;
		}
	) => request<WishlistItem>(`/api/accounts/${uid}/wishlist`, json('POST', body)),
	removeWish: (uid: string, id: number) =>
		request<void>(`/api/accounts/${uid}/wishlist/${id}`, { method: 'DELETE' }),
	balance: (uid: string, refresh = true) =>
		request<Balances>(`/api/accounts/${uid}/balance?refresh=${refresh}`),
	setBalance: (uid: string, body: { primogems?: number; crystals?: number }) =>
		request<{ ok: boolean }>(`/api/accounts/${uid}/balance`, json('PUT', body)),
	clearBalance: (uid: string, kind: 'primogem' | 'crystal') =>
		request<void>(`/api/accounts/${uid}/balance/${kind}`, { method: 'DELETE' })
};

export async function downloadExport(uid: string): Promise<void> {
	const headers = await profileHeaders();
	const res = await fetch(api.exportUrl(uid), { headers });
	if (!res.ok) throw new ApiError(res.status, 'export', 'Export failed.');
	const blob = await res.blob();
	const a = document.createElement('a');
	a.href = URL.createObjectURL(blob);
	a.download = `paimons-planner_uigf_${uid}.json`;
	a.click();
	URL.revokeObjectURL(a.href);
}

export function iconUrl(icon: string | null | undefined): string | null {
	return icon ? `/api/icons/${icon}.png` : null;
}

/** Poll an import/sync run until it finishes, reporting progress along the way. */
export async function waitForRun(
	id: string,
	onUpdate: (s: ImportStatus) => void
): Promise<ImportStatus> {
	let failures = 0;
	for (;;) {
		try {
			const s = await api.importStatus(id);
			failures = 0;
			onUpdate(s);
			if (s.status !== 'running') return s;
		} catch (e) {
			// A locked phone or a weak signal misses a poll; the import carries on regardless.
			const brief =
				e instanceof ApiError && (e.status === 0 || e.status === 429 || e.status >= 500);
			if (!brief || ++failures >= 5) throw e;
		}
		await new Promise((r) => setTimeout(r, 800 * (1 + failures)));
	}
}
