// Mirrors the backend JSON (backend/app/api/views.py). Wish ids are strings: they're
// 19 digits, beyond JavaScript's safe integer range.

export type TrackId = 'character' | 'weapon' | 'chronicled' | 'standard' | 'beginner';
export type Outcome =
	'won' | 'lost' | 'guaranteed' | 'featured' | 'target' | 'off_target' | 'none' | 'unknown';
export type Tri = 'yes' | 'no' | 'unknown';

export interface GameDataInfo {
	date: string | null; // when the loaded game data was generated
	refreshed: boolean; // from the app's daily refresh (not the files shipped with the app)
	checking: boolean;
	auto_hours: number;
}

export interface Meta {
	mode: 'local' | 'hosted';
	app_version: string;
	game_version: string | null;
	items: number;
	banners: number;
	extension_dir: string | null;
	/** The owner only: the friends' site address while host.cmd runs. */
	public_url: string | null;
	/** The owner only: whether a phone link to their own profile is turned on. */
	phone_link: boolean | null;
}

export interface AccountSummary {
	uid: string;
	region: string | null;
	region_label: string;
	wish_count: number;
	last_import_at: string | null;
	link_id: number | null;
	nickname: string | null;
	adventure_rank: number | null;
	has_characters: boolean;
}

export interface ItemRef {
	name: string;
	icon: string | null;
	side_icon: string | null;
	rarity: number | null;
	element: string | null;
	kind: 'character' | 'weapon' | null;
}

export interface BannerInfo {
	id: string;
	gacha_type: string;
	name: string | null;
	version: string | null;
	start: string;
	end: string;
	days_left: number;
	featured5: ItemRef[];
	featured4: ItemRef[];
	target: string | null;
}

export interface WishRow {
	id: string;
	time: string;
	name: string;
	item_type: string;
	rank: number;
	gacha_type: string;
	track: TrackId;
	pity: number | null;
	outcome: Outcome | null;
	banner_id: string | null;
	icon: string | null;
	element: string | null;
}

export interface TrackStats {
	five_count: number;
	avg_pity5: number | null;
	known_pity_count: number;
	pity_luck: number | null;
	fifty_fifty_won: number;
	fifty_fifty_lost: number;
	fifty_fifty_luck: number | null;
	four_count: number;
	avg_pity4: number | null;
}

export interface TrackView {
	track: TrackId;
	label: string;
	total_pulls: number;
	pity5: number;
	pity5_exact: boolean;
	pity4: number;
	pity4_exact: boolean;
	hard_pity5: number;
	soft_pity5: number;
	hard_pity4: number;
	guarantee: Tri | null;
	radiance: { possible: number[]; value: number | null; max: number } | null;
	fate_points: number | null;
	fate_points_max: number | null;
	banners: BannerInfo[];
	needs_target: boolean;
	five_stars: WishRow[];
	anomalies: string[];
	stats: TrackStats | null;
	override: { history_complete: boolean; guarantee: 'yes' | 'no' | null; radiance: number | null };
}

export interface Overview extends AccountSummary {
	server_time: string;
	full_history_detected: boolean;
	tracks: TrackView[];
}

export interface ImportStatus {
	id: string;
	status: 'running' | 'done' | 'error';
	stage: string | null;
	pages: number;
	fetched: number;
	added: number;
	uid: string | null;
	error: { code: string; message: string } | null;
}

export interface PlanResult {
	available_pulls: number;
	probability: number;
	expected_pulls: number;
	worst_case_pulls: number;
	pulls_for: Record<string, number>;
	curve: { pulls: number; p: number }[];
}

export interface LinkedGameAccount {
	uid: string;
	nickname: string | null;
	adventure_rank: number | null;
	region_label: string;
}

export interface LinkInfo {
	id: number;
	method: 'password' | 'cookies' | 'helper';
	hoyolab_id: string;
	created_at: string | null;
	last_sync_at: string | null;
	last_error: string | null;
	can_fetch_wishes: boolean | null;
	can_fetch_roster: boolean | null;
	accounts: LinkedGameAccount[];
	/** Logging in brought back this HoYoverse account's earlier planner: this device's key. */
	signed_in_key?: string;
}

/** This browser's profile: the name chosen at setup, and a pending "delete my account". */
export interface ProfileInfo {
	mode: 'local' | 'hosted';
	username: string | null;
	delete_after: string | null;
	/** Made admin by the owner (unlocks the admin console on the public site with a passcode). */
	is_admin: boolean;
}

export interface CaptchaInfo {
	version: 3 | 4;
	gt?: string;
	challenge?: string;
	new_captcha?: number;
	captcha_id?: string;
	risk_type?: string;
	session_id?: string;
	api_server: string;
	for_new_os_app?: boolean;
}

export type LoginResponse =
	| { status: 'captcha'; flow_id: string; captcha: CaptchaInfo }
	| { status: 'email_code'; flow_id: string; captcha: null; note?: string | null }
	| { status: 'linked'; link: LinkInfo };

export interface Artifact {
	slot: number;
	slot_name: string;
	name: string;
	set: string;
	rarity: number;
	level: number;
	main_stat: { name: string; value: string };
	sub_stats: { name: string; value: string; rolls: number }[];
	crit_value: number;
}

export interface Character {
	id: string;
	name: string;
	element: string;
	rarity: number;
	level: number;
	constellation: number;
	friendship: number;
	icon: string | null;
	side_icon: string | null;
	weapon: {
		name: string;
		rarity: number;
		level: number;
		refinement: number;
		icon: string | null;
		main_stat: { name: string; value: string };
		sub_stat: { name: string; value: string } | null;
	};
	talents: { name: string; level: number }[];
	artifacts: Artifact[];
	active_sets: { name: string; pieces: number }[];
	total_crit_value: number;
	stats: Record<string, string>;
	talent_levels: { normal?: number; skill?: number; burst?: number };
	build: BuildCheck;
	role: RoleView;
}

/** Main DPS, Sub-DPS or Support, with tags (Healer, Buffer…) and the reasons from the kit. */
export interface RoleView {
	role: 'dps' | 'sub_dps' | 'support';
	name: string;
	tags: { key: string; name: string }[];
	/** Other roles their kit supports, e.g. Mizuki: Sub-DPS, also Main DPS. */
	also: { key: 'dps' | 'sub_dps' | 'support'; name: string }[];
	reasons: string[];
	/** Set by us (a hand-written profile or override) rather than read from the kit text. */
	ours: boolean;
}

export interface BuildCheck {
	status: 'unbuilt' | 'early' | 'building' | 'built';
	score: number;
	grade: string;
	findings: { severity: 'high' | 'medium' | 'low'; area: string; message: string }[];
	good: string[];
	profile: {
		role: string;
		scaling: string;
		sands: string[];
		goblet: string[];
		circlet: string[];
		energy_recharge: number;
		sets: string[];
		source: 'curated' | 'derived';
		confidence: string;
	};
}

export interface Roster {
	source: string;
	fetched_at: string;
	adventure_rank: number | null;
	next_steps: { character: string; area: string; message: string }[];
	characters: Character[];
}

export interface LiveStatus {
	available: boolean;
	linked: boolean;
	fetched_at?: string;
	notes?: {
		resin: number;
		max_resin: number;
		resin_full_at: string | null;
		commissions_done: number;
		commissions_total: number;
		commission_reward_claimed: boolean;
		weekly_boss_discounts_left: number;
		weekly_boss_discounts_max: number;
		realm_currency: number;
		max_realm_currency: number;
		realm_full_at: string | null;
		expeditions_done: number;
		expeditions_active: number;
		max_expeditions: number;
		transformer_ready_at: string | null;
	};
	notes_error?: string;
	diary?: {
		month: number | null;
		month_primogems: number;
		last_month_primogems: number;
		month_mora: number;
		today_primogems: number;
	};
	diary_error?: string;
}

export interface TeamMemberRef {
	name: string;
	icon: string | null;
	element: string | null;
	rarity: number;
	owned: boolean;
	level: number | null;
	trial?: boolean; // a trial character the game lends you (Imaginarium Theater)
	target_level?: number; // in "if everyone were built" teams: the level imagined
}

export interface TeamView {
	members: TeamMemberRef[];
	score: number;
	label: string;
	pros: string[];
	cons: string[];
	/** S–D on the build check's scale (rated teams only). */
	grade?: string;
}

/** A team built around one reaction, with what each member does in it. */
export type FocusedTeam = TeamView & { jobs: Record<string, string[]> };

/** Your best teams built around one reaction, and who would lift them. */
export interface FocusedReaction {
	reaction: string;
	shown: string;
	needs: string[];
	converters: string[];
	teams: FocusedTeam[];
	yours: FocusedTeam | null;
	upgrades: {
		name: string;
		icon: string | null;
		rarity: number;
		element: string | null;
		converter: boolean;
		delta: number;
		after: FocusedTeam;
	}[];
}

/** Best teams from your characters that include one of them. */
export interface TeamsWith {
	name: string;
	teams: (TeamView & { carry: string; role_here: string })[];
}

export interface TeamSwap {
	out: string;
	in: string;
	delta: number;
	after: TeamView;
}

/** A team the player used, rated: where (e.g. "Floor 12 · Chamber 3 · 2nd half"). */
export interface PlayedEntry {
	team: TeamView;
	where: string;
	swap?: TeamSwap | null;
}

export interface PlayedTeams {
	linked: boolean;
	available: boolean;
	fetched_at?: string;
	abyss?: {
		max_floor: string;
		stars: number;
		start: number;
		end: number;
		teams: PlayedEntry[];
		pair: { floor: number; chamber: number; yours: TeamView[]; best: TeamView[] | null } | null;
	};
	theater?: {
		difficulty: number;
		best_act: number;
		medals: number;
		start: number;
		teams: PlayedEntry[];
	};
	onslaught?: { name: string; difficulty: number; seconds: number; teams: PlayedEntry[] };
	abyss_error?: string;
	theater_error?: string;
	onslaught_error?: string;
}

export interface RatedTeam {
	team: TeamView;
	swaps: TeamSwap[];
}

/** The party the player says they use now (HoYoLAB doesn't share it). */
export interface CurrentTeam {
	names: string[] | null;
	team?: TeamView & { grade: string };
	swaps?: TeamSwap[];
	/** Team 2's names (the Abyss's second half): never in Team 1 too. */
	second?: string[] | null;
}

/** A suggested team for one Abyss half, with why it fits that half's disorder. */
export interface TeamOption {
	team: TeamView & { grade: string };
	fit: string[];
	fit_bonus: number;
}

/** Team 2 for Spiral Abyss: never shares a character with Team 1 (`first`). */
export interface SecondTeam extends CurrentTeam {
	first: string[] | null;
	/** Built characters on the account (Spiral needs 8 different ones). */
	built: number;
	/** This period's floor 12 second-half disorder, or null with no period in the data. */
	half: { text: string[] } | null;
	/** The best Team 2s from the built characters Team 1 leaves; empty without Team 1. */
	options: TeamOption[];
	fit?: string[];
	fit_bonus?: number;
	/** A Team 2 from your characters that beats the saved one, if any. */
	better?: (TeamOption & { delta: number }) | null;
}

export interface Addition extends TeamMemberRef {
	delta: number;
	replaces: string[];
	on_banner: boolean;
	after: TeamView;
}

/** The best team built around one reaction (Teams page, sorted best first). */
export interface ReactionTeam {
	/** The reaction's name for the API (e.g. "Stellar-Swirl"); `reaction` is how it's shown. */
	key: string;
	reaction: string;
	weight: number;
	/** A Lunar or Stellar reaction (needs a converter in the party). */
	special: boolean;
	team: TeamView;
}

export interface TeamsResponse {
	by_reaction: ReactionTeam[];
	fetched_at: string;
	teams: TeamView[];
	best_additions: Addition[];
	/** Featured characters (5★ and 4★) you don't have yet, rated; the 5★ first. */
	current_banner: Addition[];
	/** Featured characters you already have: another copy is a constellation (not rated). */
	banner_owned: TeamMemberRef[];
	banner_all: BannerHaul | null;
	roster: RosterEntry[];
	potential: PotentialTeams;
}

/** Everyone new on the character banners at once: your best team using whoever fits. */
export interface BannerHaul {
	names: string[];
	used: string[];
	delta: number;
	replaces: string[];
	after: TeamView;
}

/** What to pull: the banners open now against what's coming (Planner page). */
export interface PullPlan {
	server_time: string;
	verdict: {
		kind: 'pull' | 'maybe' | 'save' | 'choose' | 'unknown';
		title: string;
		lines: string[];
		about?: string;
	};
	now: PullNow[];
	everyone: BannerHaul | null;
	coming: PullComing[];
	best_for_teams: {
		name: string;
		icon: string | null;
		element: string | null;
		rarity: number;
		delta: number;
		replaces: string[];
		when: string;
	}[];
	/** False until characters are synced: odds only, no team ratings. */
	rated: boolean;
	notes: string[];
}

export interface PullNow {
	name: string;
	icon: string | null;
	element: string | null;
	rarity: number;
	banner: string | null;
	ends: string;
	days_left: number;
	owned: boolean;
	/** Points your best team gains (null: owned, or no characters synced). */
	delta: number | null;
	replaces: string[];
	after: { label: string; score: number } | null;
	/** 5★ only: pulls you'll have by the banner's end, and the chance they're enough. */
	pulls_by_end?: number;
	chance?: number;
}

export interface PullComing {
	name: string;
	title: string;
	element: string | null;
	icon: string | null;
	rarity: number | null;
	/** "banner": announced in the game data; "revealed": HoYoverse's HoYoLAB reveal post;
	 *  "wishlist": a name you typed. */
	source: 'banner' | 'revealed' | 'wishlist';
	url: string | null;
	revealed_at?: string;
	/** Server-local: the end of the banner they're on (pulls count until then). */
	deadline: string;
	when: string;
	/** When the banner opens, if HoYoverse has said (server-local). */
	opens?: string | null;
	/** Not announced: counted in the next version, phase 1 unless the player picks phase 2. */
	expected: boolean;
	phases: { label: string; start: string; end: string }[];
	pulls_by_then: number;
	if_you_save: number;
	if_you_pull: { name: string; later: number; both: number }[];
}

/** Best teams if every owned character were built well up to the Adventure Rank's level cap. */
export interface PotentialTeams {
	adventure_rank: number | null;
	level_cap: number;
	teams: TeamView[];
	build_next: (TeamMemberRef & { power: number; potential: number; teams: number })[];
}

/** An owned character as the team builder sees it. `ready` = levelled and geared enough to use. */
export interface RosterEntry {
	name: string;
	icon: string | null;
	element: string;
	rarity: number;
	level: number;
	constellation: number;
	status: 'unbuilt' | 'early' | 'building' | 'built';
	grade: string;
	ready: boolean;
}

export interface CustomTeams {
	teams: TeamView[];
	pool_capped: boolean;
}

export interface WhatIf {
	before: TeamView | null;
	after: TeamView | null;
	delta: number;
	replaces: string[];
}

export interface CatalogCharacter {
	name: string;
	element: string | null;
	rarity: number;
	icon: string | null;
	weapon_type: string | null;
	/** "YYYY-MM-DD" they came out. */
	release: string | null;
}

export interface ProjectedVersion {
	version: string;
	phase1_start: string;
	phase2_start: string;
	end: string;
	days_until_phase1: number;
	days_until_phase2: number;
	announced: boolean;
}

export interface Schedule {
	server_time: string;
	current: BannerInfo[];
	upcoming: BannerInfo[];
	projected: ProjectedVersion[];
	note: string;
}

export interface WishlistItem {
	id: number;
	name: string;
	kind: 'character' | 'weapon';
	copies: number;
	icon: string | null;
	rarity: number | null;
	element: string | null;
	/** False for a character that isn't in the game yet (typed by the player). */
	released: boolean;
	target_label: string | null;
	target_date: string | null;
	days_left: number | null;
}

export interface BalanceView {
	value: number | null;
	source: 'log' | 'anchor' | null;
	as_of: string | null;
	entries: number;
	needs_anchor: boolean;
	note: string;
	log_total: number | null;
}

export interface Balances {
	linked: boolean;
	primogems: BalanceView;
	crystals: BalanceView;
}

export interface EnemyCount {
	name: string;
	count: number;
}

export interface AbyssChamber {
	chamber: number;
	enemy_level: number;
	first_half: EnemyCount[];
	second_half: EnemyCount[];
}

export interface AbyssFloor {
	floor: number;
	disorders: string[];
	first_half: string[];
	second_half: string[];
	chambers: AbyssChamber[];
}

export interface AbyssHalf {
	team: TeamView;
	fit_bonus: number;
	fit: string[];
}

export interface EndgamePeriod {
	id: number;
	start: string; // server-local
	end: string;
	days_left: number;
	days_until: number;
}

export interface AbyssPeriod extends EndgamePeriod {
	blessing: string | null;
	blessing_text: string[];
	floors: AbyssFloor[];
	plan: { first: AbyssHalf | null; second: AbyssHalf | null; note: string | null };
}

export interface TheaterPerson extends TeamMemberRef {
	trial: boolean;
}

export interface TheaterDifficulty {
	name: string;
	acts: number;
	needed: number;
	min_level: number;
	have: number;
	ok: boolean;
	level_up: (TeamMemberRef & { level: number })[];
}

export interface TheaterSeason extends EndgamePeriod {
	elements: string[];
	opening: TheaterPerson[];
	special_guests: TheaterPerson[];
	difficulties: TheaterDifficulty[];
	cast_count: number;
	teams: TeamView[];
	missing_guests: string[];
}

export interface Endgame {
	server_time: string;
	abyss: { current: AbyssPeriod | null; next: AbyssPeriod | null };
	theater: {
		current: TheaterSeason | null;
		next: TheaterSeason | null;
		opening_bonus: string | null;
	};
	onslaught: (EndgamePeriod & { name: string; team: TeamView | null }) | null;
}

export type FarmKind = 'boss' | 'weekly' | 'talent' | 'weapon' | 'artifacts' | 'exp';

export interface FarmTask {
	key: string;
	kind: FarmKind;
	title: string;
	where: string;
	resin: number; // per run
	runs: number; // suggested today
	days: string[] | null; // null: any day
	next_day: string | null;
	characters: { name: string; why: string; icon: string | null }[];
}

export interface FarmingPlan {
	today: string;
	resin: number | null; // null when Real-Time Notes are hidden
	max_resin: number | null;
	weekly_boss_discounts_left: number | null;
	budget: number;
	left_over: number;
	tasks: FarmTask[];
	later: FarmTask[];
	week: { day: string; domains: string[] }[];
}

export interface ArtifactView {
	id: string;
	icon: string | null;
	slot: number;
	slot_name: string;
	set: string;
	rarity: number;
	level: number;
	main: string;
	subs: { stat: string; value: number; useful: boolean }[];
	location: string | null;
	grade: string | null; // roll quality for its rarity, S–D
	rolls: number | null;
	projected: number | null;
	main_ok: boolean | null;
}

export interface ArtifactChange {
	slot_name: string;
	piece: ArtifactView;
	from: string | null; // null: from your bag
	replaces: ArtifactView | null;
}

export interface ArtifactCharacter {
	name: string;
	icon: string | null;
	element: string;
	pieces: (ArtifactView | null)[]; // Flower, Plume, Sands, Goblet, Circlet
	empty_slots: string[];
	weakest: { slot_name: string; grade: string; rarity: number; main_ok: boolean } | null;
	value: number;
	best_value: number;
	changes: ArtifactChange[];
	sets: string[];
}

export interface SparePiece extends ArtifactView {
	verdict: 'keep' | 'level' | 'fodder';
	for: string | null;
	why: string;
}

export interface ArtifactsView {
	source: 'good' | 'hoyolab';
	good: { imported_at: string | null; source: string; artifacts: number; unknown: string[] } | null;
	characters: ArtifactCharacter[];
	spare: SparePiece[];
	spare_counts: { keep: number; level: number; fodder: number };
}

/** The owner's admin page (their own address only). People appear by username only. */
export interface AdminOverview {
	/** "owner" on the owner's own address (all controls); "admin" on the public site. */
	access: 'owner' | 'admin';
	site: {
		public_url: string | null;
		app_version: string;
		started_at: string;
		game_data_date: string | null;
		phone_link: boolean;
		auto_sync_hours: number;
	};
	counts: {
		people: number;
		visitors_without_data: number;
		game_accounts: number;
		linked: number;
		wishes: number;
	};
	people: {
		id: string;
		is_admin: boolean;
		/** The username, or a neutral "Visitor ab12" tag until they choose one. */
		name: string;
		named: boolean;
		yours: boolean;
		joined: string | null;
		delete_after: string | null;
		game_accounts: number;
		wishes: number;
		data_from: string[];
		logins: { method: string; last_sync_at: string | null; last_error: string | null }[];
	}[];
	runs: {
		who: string;
		source: string;
		status: string;
		added: number;
		error: string | null;
		started_at: string;
	}[];
	feedback: { who: string; at: string; page: string; message: string; contact: string }[];
	database: {
		engine: string;
		path: string;
		bytes: number;
		journal: string;
		tables: { name: string; rows: number }[];
		backups: { file: string; bytes: number; at: string }[];
		backups_dir: string;
	};
}

// --- Map page (HoYoLAB Interactive Map) ---

export interface MapInfo {
	id: number;
	name: string;
	/** Tile folder on HoYoverse's CDN: {x}_{y}_P0.webp at zoom 0, _N1…_N3 zoomed out. */
	tiles: string;
	size: [number, number];
	/** A spot's (x, y) plus this is its pixel on the full-size map. */
	origin: [number, number];
	padding: [number, number];
	content: [number, number];
	min_zoom: number;
	max_zoom: number;
}

export interface MapLayer {
	key: string;
	name: string;
	/** What ticking a spot off means: "Opened", "Collected", … */
	done: string;
	/** A spot's name from its category's, e.g. "Shrine of Depths · {name}". */
	title: string;
	show: boolean;
	/** How "Only what's left" can tell these are done, beyond ticks (Battle Chronicle). */
	done_when?: 'explored' | 'all_found' | null;
	labels: { id: number; name?: string; stat?: string }[];
}

export interface MapCatalog {
	maps: MapInfo[];
	layers: MapLayer[];
	source: string;
}

export interface MapLabel {
	id: number;
	name: string;
	icon: string;
	/** 0 for a top-level group. */
	parent: number;
	count: number;
}

export interface MapSpots {
	id: number;
	updated: string;
	/** Numbers per spot in `points` (missing in copies cached before areas: 4). */
	stride?: number;
	labels: MapLabel[];
	/** Category id → flat [id, x, y, floor, area, id, x, …]. */
	points: Record<string, number[]>;
	floors: Record<string, string>;
}

export interface MapRegion {
	id: number;
	parent: number;
	name: string;
	explored: number;
	areas: { name: string; explored: number }[];
}

export interface AccountMap {
	linked: boolean;
	/** Map id → ticked-off spot ids. */
	done: Record<string, number[]>;
	progress: {
		fetched_at: string;
		/** Category id → the Battle Chronicle's count (chests opened, oculi found). */
		have: Record<string, number>;
		regions: MapRegion[];
	} | null;
	progress_error: string | null;
	/** What the Battle Chronicle proves is done: fully explored areas of one map, and kinds
	 * (oculi) with every spot found. */
	left: { map: number; areas: number[]; names: string[]; all_found: number[] };
}

/** "Can I get all of these?": goals in deadline order from one budget (Planner page). */
export interface GoalsResult {
	/** In the order they're pulled for; `all_so_far`: the chance of everything up to here. */
	goals: {
		name: string;
		kind: 'character' | 'weapon';
		deadline: string;
		pulls_by_then: number;
		all_so_far: number;
	}[];
	all: number;
	/** The chance of all the other goals if you skip this one. */
	skip: { name: string; kind: 'character' | 'weapon'; rest: number }[];
	expected_pulls: number;
	pulls_available: number;
}
