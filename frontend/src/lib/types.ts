// Mirrors the backend JSON (backend/app/api/views.py). Wish ids are strings: they're
// 19 digits, beyond JavaScript's safe integer range.

export type TrackId = 'character' | 'weapon' | 'chronicled' | 'standard' | 'beginner';
export type Outcome =
	'won' | 'lost' | 'guaranteed' | 'featured' | 'target' | 'off_target' | 'none' | 'unknown';
export type Tri = 'yes' | 'no' | 'unknown';

export interface Meta {
	mode: 'local' | 'hosted';
	app_version: string;
	game_version: string | null;
	items: number;
	banners: number;
}

export interface AccountSummary {
	uid: string;
	region: string | null;
	region_label: string;
	wish_count: number;
	last_import_at: string | null;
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
