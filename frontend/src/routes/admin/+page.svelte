<script lang="ts">
	import { adminSession, api, ApiError, setAdminSession } from '$lib/api';
	import { timeAgo } from '$lib/format';
	import { session } from '$lib/session.svelte';
	import Icon, { type IconName } from '$lib/components/Icon.svelte';
	import type { AdminOverview } from '$lib/types';

	type Tab = 'overview' | 'people' | 'activity' | 'system';
	const TABS: { key: Tab; label: string; icon: IconName }[] = [
		{ key: 'overview', label: 'Overview', icon: 'home' },
		{ key: 'people', label: 'People', icon: 'users' },
		{ key: 'activity', label: 'Activity', icon: 'clock' },
		{ key: 'system', label: 'System', icon: 'database' }
	];
	function readTab(): Tab {
		const h = typeof location !== 'undefined' ? location.hash.slice(1) : '';
		return (TABS.some((t) => t.key === h) ? h : 'overview') as Tab;
	}
	let tab = $state<Tab>(readTab());
	function show(next: Tab) {
		tab = next;
		history.replaceState(history.state, '', `#${next}`);
	}

	let data = $state<AdminOverview | null>(null);
	let error = $state<string | null>(null);
	let message = $state<string | null>(null);
	let copied = $state<string | null>(null);
	let phoneKey = $state<string | null>(null);
	let busy = $state<string | null>(null);

	// Who may open the console: the owner's own address, or (on the public site) a profile the
	// owner made admin, after entering its passcode.
	const ownerAddress = $derived(session.meta?.mode === 'local');
	const publicAdmin = $derived(session.meta?.mode === 'hosted' && !!session.profile?.is_admin);
	let locked = $state(false);
	let passcode = $state('');
	let unlockError = $state<string | null>(null);

	async function load() {
		try {
			data = await api.admin();
			error = null;
		} catch (e) {
			if (e instanceof ApiError && e.status === 403 && !ownerAddress) {
				setAdminSession(null); // expired or revoked: ask for the passcode again
				locked = true;
				data = null;
				return;
			}
			error = e instanceof ApiError ? e.message : 'Could not load the admin console.';
		}
	}

	$effect(() => {
		if (ownerAddress) load();
		else if (publicAdmin) {
			if (adminSession()) load();
			else locked = true;
		}
	});

	async function unlock(e: Event) {
		e.preventDefault();
		unlockError = null;
		try {
			const { token } = await api.adminUnlock(passcode);
			setAdminSession(token);
			passcode = '';
			locked = false;
			await load();
		} catch (err) {
			unlockError = err instanceof ApiError ? err.message : 'Could not unlock.';
		}
	}

	async function lock() {
		await api.adminLock().catch(() => {});
		setAdminSession(null);
		data = null;
		locked = true;
	}

	// The owner makes someone an admin (with a passcode) or removes it.
	let granting = $state<string | null>(null);
	let newPass = $state('');
	let newPassAgain = $state('');
	async function grant(id: string) {
		if (newPass !== newPassAgain) {
			message = "The two passcodes don't match.";
			return;
		}
		await act('grant', async () => {
			await api.grantAdmin(id, newPass);
			granting = null;
			newPass = newPassAgain = '';
			return 'Done. On the public site, that person now sees Admin and unlocks it with this passcode.';
		});
	}
	const revoke = (id: string) =>
		act('grant', async () => {
			await api.revokeAdmin(id);
			return 'Admin removed. Any open admin session for them has ended.';
		});

	const siteHost = $derived(data?.site.public_url?.replace(/^https:\/\//, '') ?? null);
	const phoneLink = $derived(
		data?.site.public_url && phoneKey ? `${data.site.public_url}/#key=${phoneKey}` : null
	);

	async function copy(text: string | null) {
		if (!text) return;
		try {
			await navigator.clipboard.writeText(text);
			copied = text;
			setTimeout(() => (copied = null), 2000);
		} catch {
			message = 'Copy failed; select it and copy by hand.';
		}
	}

	async function act(name: string, fn: () => Promise<string | void>) {
		busy = name;
		message = null;
		try {
			const result = await fn();
			if (result) message = result;
			await load();
		} catch (e) {
			message = e instanceof ApiError ? e.message : 'That did not work.';
		} finally {
			busy = null;
		}
	}

	const makePhoneLink = () =>
		act('phone', async () => {
			phoneKey = (await api.makePhoneLink()).key;
			await session.refresh();
		});
	const removePhoneLink = () =>
		act('phone', async () => {
			await api.removePhoneLink();
			phoneKey = null;
			await session.refresh();
			return 'Phone link turned off. Anyone who had it can no longer open that data.';
		});
	const backup = () =>
		act('backup', async () => {
			const r = await api.adminBackup();
			return `Backed up to ${r.file} (${bytes(r.bytes)}).`;
		});
	const CHECK: Record<string, string> = {
		current: 'Game data is already up to date.',
		updated: 'Downloaded new game data (banners, events, characters).',
		rejected: 'The new game data looked incomplete, so the current data was kept.',
		busy: 'Already checking…'
	};
	const checkGamedata = () =>
		act('gamedata', async () => CHECK[(await api.refreshGamedata()).status]);

	function bytes(n: number): string {
		if (n < 1024) return `${n} B`;
		if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
		return `${(n / 1024 / 1024).toFixed(1)} MB`;
	}
	function hoursSince(iso: string | null): number {
		return iso ? (Date.now() - new Date(iso).getTime()) / 3_600_000 : Infinity;
	}

	const SOURCE: Record<string, string> = {
		hoyolab: 'HoYoLAB',
		enka: 'Showcase',
		good: 'GOOD file',
		api: 'Wish link',
		uigf: 'UIGF file',
		auto: 'Auto-sync',
		link: 'Sync'
	};
	const METHOD: Record<string, string> = {
		password: 'email login',
		helper: 'browser helper',
		cookies: 'cookies'
	};
	const TABLES: Record<string, string> = {
		profile: 'People and browsers',
		profilekey: 'Extra device keys',
		account: 'Game UIDs',
		wish: 'Wish records',
		hoyolablink: 'Linked logins (encrypted)',
		rostersnapshot: 'Character rosters',
		accountstatus: 'Resin, commissions, diary',
		currencylog: 'Primogem / crystal / resin logs',
		balanceanchor: 'Saved balances',
		bannertarget: 'Charted weapons',
		tracksetting: 'Pity overrides',
		wishlistentry: 'Wishlists',
		importrun: 'Imports and syncs',
		feedback: 'Problem reports'
	};

	type Health = 'good' | 'stale' | 'error' | 'none';
	type Person = AdminOverview['people'][number];
	function health(p: Person): Health {
		if (!p.logins.length) return 'none';
		if (p.logins.some((l) => l.last_error)) return 'error';
		const limit = 2 * (data?.site.auto_sync_hours || 6);
		return p.logins.every((l) => hoursSince(l.last_sync_at) <= limit) ? 'good' : 'stale';
	}
	const DOT: Record<Health, string> = {
		good: 'bg-guaranteed',
		stale: 'bg-gold-400',
		error: 'bg-lost',
		none: 'bg-night-600'
	};
	const HEALTH_LABEL: Record<Health, string> = {
		good: 'Syncing normally',
		stale: 'Sync is behind',
		error: 'Sync failing',
		none: 'Not linked'
	};

	// What deserves a look, most urgent first.
	type Item = { tone: 'bad' | 'warn' | 'info'; text: string; to?: Tab };
	const attention = $derived.by<Item[]>(() => {
		if (!data) return [];
		const items: Item[] = [];
		for (const p of data.people) {
			for (const l of p.logins) {
				if (l.last_error)
					items.push({ tone: 'bad', text: `${p.name}: ${l.last_error}`, to: 'people' });
			}
			if (health(p) === 'stale') {
				const last = p.logins.map((l) => l.last_sync_at ?? '').sort()[0] || null;
				items.push({ tone: 'warn', text: `${p.name}: last synced ${timeAgo(last)}`, to: 'people' });
			}
			if (p.delete_after) {
				const on = new Date(p.delete_after).toLocaleDateString();
				items.push({
					tone: 'warn',
					text: `${p.name} asked to delete their account (on ${on})`,
					to: 'people'
				});
			}
		}
		const unnamed = data.people.filter((p) => !p.named && !p.yours).length;
		if (unnamed) {
			items.push({
				tone: 'info',
				text: `${unnamed} ${unnamed === 1 ? 'person hasn’t' : 'people haven’t'} chosen a username yet (they’re asked on their next visit)`,
				to: 'people'
			});
		}
		if (data.feedback.length) {
			const n = data.feedback.length;
			items.push({
				tone: 'info',
				text: `${n} problem ${n === 1 ? 'report' : 'reports'}`,
				to: 'activity'
			});
		}
		if (!data.site.public_url) {
			items.push({ tone: 'warn', text: 'The public link is offline', to: 'system' });
		}
		return items;
	});

	const stats = $derived<{ icon: IconName; label: string; value: number }[]>(
		data
			? [
					{ icon: 'users', label: 'People', value: data.counts.people },
					{ icon: 'link', label: 'Linked logins', value: data.counts.linked },
					{ icon: 'database', label: 'Game accounts', value: data.counts.game_accounts },
					{ icon: 'star', label: 'Wishes stored', value: data.counts.wishes }
				]
			: []
	);
</script>

<svelte:head><title>Admin console · Paimon's Planner</title></svelte:head>

<div class="relative z-10 min-h-screen">
	<header class="sticky top-0 z-20 border-b border-white/[0.07] bg-night-950/90 backdrop-blur-md">
		<div class="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 pt-3 sm:px-6">
			<span
				class="grid h-9 w-9 place-items-center rounded-xl border border-[#8b7cf6]/40 bg-[#8b7cf6]/15 text-[#b9adff]"
			>
				<Icon name="shield" size={19} />
			</span>
			<div class="min-w-0">
				<p class="font-display text-base leading-tight font-semibold text-night-100">
					Admin console
				</p>
				<p class="text-xs text-night-400">Paimon's Planner · only you can open this</p>
			</div>
			<div class="ml-auto flex flex-wrap items-center gap-2">
				{#if data}
					<span
						class="chip {siteHost
							? 'bg-guaranteed/10 text-guaranteed'
							: 'bg-white/[0.05] text-night-400'}"
					>
						<span class="h-1.5 w-1.5 rounded-full {siteHost ? 'bg-guaranteed' : 'bg-night-400'}"
						></span>
						{siteHost ?? 'Public link offline'}
					</span>
				{/if}
				<a
					href={data?.site.public_url ?? '/'}
					target={data?.site.public_url ? '_blank' : undefined}
					rel="noopener"
					class="btn btn-ghost px-3 py-1.5 text-xs"
				>
					Open the site <Icon name="chevronRight" size={14} />
				</a>
				{#if !ownerAddress && data}
					<button class="btn btn-ghost px-3 py-1.5 text-xs" onclick={lock}>Lock</button>
				{/if}
			</div>
		</div>
		<nav class="mx-auto mt-3 flex max-w-6xl gap-1 overflow-x-auto px-4 sm:px-6" aria-label="Admin">
			{#each TABS as t (t.key)}
				<button
					class="flex shrink-0 items-center gap-2 border-b-2 px-3 py-2.5 text-sm font-medium transition {tab ===
					t.key
						? 'border-[#8b7cf6] text-night-100'
						: 'border-transparent text-night-400 hover:text-night-200'}"
					aria-current={tab === t.key ? 'page' : undefined}
					onclick={() => show(t.key)}
				>
					<Icon name={t.icon} size={16} />
					{t.label}
					{#if t.key === 'overview' && attention.some((a) => a.tone !== 'info')}
						<span class="h-1.5 w-1.5 rounded-full bg-lost"></span>
					{/if}
				</button>
			{/each}
		</nav>
	</header>

	<main class="mx-auto max-w-6xl px-4 py-6 pb-16 sm:px-6">
		{#if session.loaded && !ownerAddress && !publicAdmin}
			<div class="panel p-6 text-sm text-night-300">
				The admin console is only for the site's admins. (The owner opens it with <b>admin.cmd</b>,
				or from their own profile once it's made admin.)
			</div>
		{:else if locked}
			<form class="panel rise mx-auto mt-6 max-w-sm p-6" onsubmit={unlock}>
				<span
					class="grid h-11 w-11 place-items-center rounded-xl border border-[#8b7cf6]/40 bg-[#8b7cf6]/15 text-[#b9adff]"
				>
					<Icon name="shield" size={22} />
				</span>
				<h1 class="mt-4 text-lg">Unlock the admin console</h1>
				<p class="mt-1 text-sm text-night-400">
					Enter the admin passcode. It stays unlocked in this tab for 12 hours.
				</p>
				<input
					class="input mt-4"
					type="password"
					autocomplete="current-password"
					placeholder="Admin passcode"
					bind:value={passcode}
				/>
				{#if unlockError}<p class="mt-2 text-xs text-lost">{unlockError}</p>{/if}
				<button class="btn btn-gold mt-4 w-full" disabled={!passcode}>Unlock</button>
			</form>
		{:else if error}
			<div class="panel p-6 text-lost">{error}</div>
		{:else if !data}
			<div class="grid gap-3 sm:grid-cols-4">
				{#each [0, 1, 2, 3] as i (i)}<div class="skeleton h-24"></div>{/each}
			</div>
		{:else}
			{#if message}
				<div class="panel mb-4 px-5 py-3 text-sm text-night-100">{message}</div>
			{/if}

			{#if tab === 'overview'}
				<section class="grid grid-cols-2 gap-3 lg:grid-cols-4">
					{#each stats as s (s.label)}
						<div class="panel p-4">
							<div class="flex items-center gap-2 text-xs font-medium text-night-400">
								<Icon name={s.icon} size={15} class="text-[#b9adff]" />
								{s.label}
							</div>
							<p
								class="mt-2 font-display text-3xl leading-none font-semibold text-night-100 tabular-nums"
							>
								{s.value.toLocaleString()}
							</p>
						</div>
					{/each}
				</section>

				<section class="mt-4 grid items-start gap-4 lg:grid-cols-3">
					<div class="panel p-5 lg:col-span-2">
						<h2 class="text-base">Needs attention</h2>
						{#if attention.length}
							<ul class="mt-3 space-y-2">
								{#each attention as item, i (i)}
									<li>
										<button
											class="well flex w-full items-start gap-3 px-3 py-2.5 text-left text-sm transition hover:border-white/15"
											onclick={() => item.to && show(item.to)}
										>
											<span
												class="mt-1.5 h-2 w-2 shrink-0 rounded-full {item.tone === 'bad'
													? 'bg-lost'
													: item.tone === 'warn'
														? 'bg-gold-400'
														: 'bg-[#8b7cf6]'}"
											></span>
											<span class="flex-1 text-night-200">{item.text}</span>
											<Icon name="chevronRight" size={16} class="mt-0.5 text-night-400" />
										</button>
									</li>
								{/each}
							</ul>
						{:else}
							<p class="mt-3 flex items-center gap-2 text-sm text-guaranteed">
								<Icon name="check" size={16} /> All good: no sync errors, nothing pending.
							</p>
						{/if}
						<div class="mt-5 flex items-baseline justify-between gap-3">
							<h3 class="text-sm">Latest activity</h3>
							<button
								class="text-xs text-[#b9adff] hover:underline"
								onclick={() => show('activity')}>See all</button
							>
						</div>
						<ul class="mt-2 space-y-1.5 text-sm">
							{#each data.runs.slice(0, 5) as r, i (i)}
								<li class="flex items-center gap-2.5">
									<span
										class="h-2 w-2 shrink-0 rounded-full {r.status === 'done'
											? 'bg-guaranteed'
											: r.status === 'error'
												? 'bg-lost'
												: 'bg-gold-400'}"
									></span>
									<span class="min-w-0 flex-1 truncate text-night-200"
										><b class="font-medium text-night-100">{r.who}</b> · {SOURCE[r.source] ??
											r.source}
										<span class="text-night-400"
											>· {r.status === 'done' ? `+${r.added} wishes` : r.status}</span
										></span
									>
									<span class="shrink-0 text-xs text-night-400">{timeAgo(r.started_at)}</span>
								</li>
							{:else}
								<li class="text-night-400">Nothing yet.</li>
							{/each}
						</ul>
					</div>

					<div class="panel flex flex-col gap-3 p-5 text-sm text-night-300">
						<h2 class="text-base">Server</h2>
						<dl class="space-y-2">
							<div class="flex justify-between gap-3">
								<dt class="text-night-400">Running since</dt>
								<dd class="text-right text-night-200">{timeAgo(data.site.started_at)}</dd>
							</div>
							<div class="flex justify-between gap-3">
								<dt class="text-night-400">Version</dt>
								<dd class="text-night-200">v{data.site.app_version}</dd>
							</div>
							<div class="flex justify-between gap-3">
								<dt class="text-night-400">Game data</dt>
								<dd class="text-night-200">{data.site.game_data_date ?? 'unknown'}</dd>
							</div>
							<div class="flex justify-between gap-3">
								<dt class="text-night-400">Auto-sync</dt>
								<dd class="text-night-200">every {data.site.auto_sync_hours} h</dd>
							</div>
							<div class="flex justify-between gap-3">
								<dt class="text-night-400">Database</dt>
								<dd class="text-night-200">{bytes(data.database.bytes)}</dd>
							</div>
						</dl>
						{#if data.site.public_url}
							<div class="mt-auto flex items-center gap-2">
								<code
									class="min-w-0 flex-1 truncate rounded-lg bg-night-950/80 px-3 py-2 text-xs text-gold-200"
									>{data.site.public_url}</code
								>
								<button
									class="btn btn-ghost px-3"
									onclick={() => copy(data!.site.public_url)}
									aria-label="Copy the public link"
								>
									<Icon name={copied === data.site.public_url ? 'check' : 'copy'} size={16} />
								</button>
							</div>
						{/if}
					</div>
				</section>
			{:else if tab === 'people'}
				<div class="flex flex-wrap items-baseline justify-between gap-2">
					<p class="text-sm text-night-400">
						People appear by the username they chose; in-game names and UIDs stay private.
					</p>
					{#if data.counts.visitors_without_data}
						<p class="text-xs text-night-400">
							+{data.counts.visitors_without_data} visitors who only looked around
						</p>
					{/if}
				</div>
				{#if data.people.length}
					<section class="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
						{#each data.people as p, i (i)}
							{@const h = health(p)}
							<article class="panel flex flex-col gap-3 p-4">
								<div class="flex items-center gap-3">
									<span
										class="grid h-10 w-10 shrink-0 place-items-center rounded-full font-display font-semibold {p.named
											? 'bg-linear-to-br from-[#b9adff] to-[#6d5fd6] text-[#120f24]'
											: 'border border-dashed border-white/20 text-night-400'}"
									>
										{p.named ? p.name.slice(0, 1).toUpperCase() : '?'}
									</span>
									<div class="min-w-0 flex-1">
										<p class="truncate font-medium text-night-100">
											{p.name}
											{#if p.yours}<span class="chip ml-1 bg-gold-400/15 text-gold-300">You</span
												>{/if}
											{#if p.is_admin}<span class="chip ml-1 bg-[#8b7cf6]/15 text-[#b9adff]"
													>Admin</span
												>{/if}
										</p>
										<p class="text-xs text-night-400">joined {timeAgo(p.joined)}</p>
									</div>
									<span class="flex items-center gap-1.5 text-[11px] text-night-400">
										<span class="h-2.5 w-2.5 rounded-full {DOT[h]}"></span>
										<span class="hidden sm:inline">{HEALTH_LABEL[h]}</span>
									</span>
								</div>
								<div class="grid grid-cols-2 gap-2 text-center">
									<div class="well py-2">
										<p class="font-display text-lg font-semibold text-night-100 tabular-nums">
											{p.game_accounts}
										</p>
										<p class="text-[11px] text-night-400">game accounts</p>
									</div>
									<div class="well py-2">
										<p class="font-display text-lg font-semibold text-night-100 tabular-nums">
											{p.wishes.toLocaleString()}
										</p>
										<p class="text-[11px] text-night-400">wishes</p>
									</div>
								</div>
								<div class="space-y-1 text-xs">
									{#each p.logins as l, k (k)}
										<p class="text-night-300">
											Linked by {METHOD[l.method] ?? l.method} · synced {timeAgo(l.last_sync_at)}
										</p>
										{#if l.last_error}<p class="text-lost">{l.last_error}</p>{/if}
									{:else}
										<p class="text-night-400">
											Not linked{p.data_from.length
												? ` · data from ${p.data_from.map((d) => SOURCE[d] ?? d).join(', ')}`
												: ''}
										</p>
									{/each}
									{#if p.delete_after}
										<p class="chip bg-lost/10 text-lost">
											Deleting on {new Date(p.delete_after).toLocaleDateString()}
										</p>
									{/if}
								</div>
								{#if data.access === 'owner' && !p.yours}
									<div class="border-t border-white/[0.06] pt-3">
										{#if p.is_admin}
											<button
												class="btn btn-ghost w-full py-1.5 text-xs"
												disabled={busy === 'grant'}
												onclick={() => revoke(p.id)}>Remove admin</button
											>
										{:else if granting === p.id}
											<form class="space-y-2" onsubmit={(e) => (e.preventDefault(), grant(p.id))}>
												<input
													class="input py-2 text-sm"
													type="password"
													autocomplete="new-password"
													placeholder="Admin passcode (8+ characters)"
													bind:value={newPass}
												/>
												<input
													class="input py-2 text-sm"
													type="password"
													autocomplete="new-password"
													placeholder="Same passcode again"
													bind:value={newPassAgain}
												/>
												<div class="flex gap-2">
													<button
														class="btn btn-gold flex-1 py-1.5 text-xs"
														disabled={newPass.length < 8 || busy === 'grant'}>Make admin</button
													>
													<button
														type="button"
														class="btn btn-ghost py-1.5 text-xs"
														onclick={() => ((granting = null), (newPass = newPassAgain = ''))}
														>Cancel</button
													>
												</div>
											</form>
										{:else}
											<button
												class="btn btn-ghost w-full py-1.5 text-xs"
												onclick={() => ((granting = p.id), (newPass = newPassAgain = ''))}
											>
												<Icon name="shield" size={14} /> Make admin
											</button>
										{/if}
									</div>
								{/if}
							</article>
						{/each}
					</section>
				{:else}
					<div class="panel mt-4 p-6 text-sm text-night-400">Nobody has joined yet.</div>
				{/if}
			{:else if tab === 'activity'}
				<section class="grid gap-4 lg:grid-cols-2">
					<div class="panel p-5">
						<div class="flex items-baseline justify-between gap-3">
							<h2 class="text-base">Problem reports</h2>
							<span class="text-xs text-night-400">{data.feedback.length}</span>
						</div>
						{#if data.feedback.length}
							<ul class="mt-3 space-y-2">
								{#each data.feedback as f, i (i)}
									<li class="well p-3 text-sm">
										<p class="whitespace-pre-line text-night-100">{f.message}</p>
										<p class="mt-1 text-xs text-night-400">
											{f.who} · {timeAgo(f.at)}{f.page ? ` · on ${f.page}` : ''}{f.contact
												? ` · contact: ${f.contact}`
												: ''}
										</p>
									</li>
								{/each}
							</ul>
						{:else}
							<p class="mt-3 text-sm text-night-400">No reports yet.</p>
						{/if}
					</div>
					<div class="panel p-5">
						<h2 class="text-base">Imports and syncs</h2>
						<ul class="mt-3 space-y-2 text-sm">
							{#each data.runs as r, i (i)}
								<li class="flex items-start gap-2.5">
									<span
										class="mt-1.5 h-2 w-2 shrink-0 rounded-full {r.status === 'done'
											? 'bg-guaranteed'
											: r.status === 'error'
												? 'bg-lost'
												: 'bg-gold-400'}"
									></span>
									<div class="min-w-0 flex-1">
										<p class="text-night-200">
											<b class="font-medium text-night-100">{r.who}</b> · {SOURCE[r.source] ??
												r.source}
											<span class="text-night-400"
												>· {r.status === 'done' ? `+${r.added} wishes` : r.status}</span
											>
										</p>
										{#if r.error}<p class="text-xs text-lost">{r.error}</p>{/if}
									</div>
									<span class="shrink-0 text-xs text-night-400">{timeAgo(r.started_at)}</span>
								</li>
							{:else}
								<li class="text-night-400">Nothing yet.</li>
							{/each}
						</ul>
					</div>
				</section>
			{:else}
				<section class="grid gap-4 lg:grid-cols-2">
					<div class="panel flex flex-col gap-3 p-5 text-sm text-night-300">
						<div class="flex items-center gap-2.5">
							<Icon name="refresh" size={18} class="text-[#b9adff]" />
							<h2 class="text-base">Game data</h2>
						</div>
						<p>
							From {data.site.game_data_date ?? 'an unknown date'}. Checked daily while the app
							runs.
						</p>
						<button
							class="btn btn-ghost self-start"
							disabled={busy === 'gamedata'}
							onclick={checkGamedata}
						>
							{busy === 'gamedata' ? 'Checking… (up to a minute)' : 'Check for updates'}
						</button>
					</div>

					{#if data.access === 'owner'}
						<div class="panel flex flex-col gap-3 p-5 text-sm text-night-300">
							<div class="flex items-center gap-2.5">
								<Icon name="phone" size={18} class="text-[#b9adff]" />
								<h2 class="text-base">Phone link to the admin's own data</h2>
								{#if data.site.phone_link}<span
										class="chip ml-auto bg-guaranteed/10 text-guaranteed">On</span
									>{/if}
							</div>
							{#if phoneLink}
								<div class="flex items-center gap-2">
									<code
										class="min-w-0 flex-1 truncate rounded-lg bg-night-950/80 px-3 py-2 text-xs text-gold-200"
										>{phoneLink}</code
									>
									<button
										class="btn btn-ghost px-3"
										onclick={() => copy(phoneLink)}
										aria-label="Copy"
									>
										<Icon name={copied === phoneLink ? 'check' : 'copy'} size={16} />
									</button>
								</div>
								<p class="text-xs text-lost">
									Like a password: anyone with it can see and change that data.
								</p>
							{:else}
								<p>
									Only needed for data kept in the admin profile itself (your PC's planner). On the
									server, just use the public site like everyone else.
								</p>
							{/if}
							<div class="flex flex-wrap gap-2">
								{#if data.site.public_url && !phoneLink}
									<button class="btn btn-ghost" disabled={busy === 'phone'} onclick={makePhoneLink}>
										{data.site.phone_link ? 'Make a new link' : 'Make a phone link'}
									</button>
								{/if}
								{#if data.site.phone_link}
									<button
										class="btn btn-ghost"
										disabled={busy === 'phone'}
										onclick={removePhoneLink}>Turn off</button
									>
								{/if}
							</div>
						</div>
					{/if}

					<div class="panel p-5 lg:col-span-2">
						<div class="flex flex-wrap items-start justify-between gap-3">
							<div>
								<h2 class="text-base">Database</h2>
								<p class="mt-1 text-sm text-night-400">
									{data.database.engine} · {bytes(data.database.bytes)} · {data.database.journal.toUpperCase()}
									journal
								</p>
							</div>
							<button class="btn btn-ghost" disabled={busy === 'backup'} onclick={backup}>
								<Icon name="download" size={16} />
								{busy === 'backup' ? 'Backing up…' : 'Back up now'}
							</button>
						</div>
						<code
							class="mt-3 block truncate rounded-lg bg-night-950/80 px-3 py-2 text-xs text-gold-200"
							>{data.database.path}</code
						>
						<div class="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
							{#each data.database.tables as t (t.name)}
								<div class="well flex items-center justify-between gap-3 px-3 py-2 text-sm">
									<div class="min-w-0">
										<p class="font-mono text-xs text-night-200">{t.name}</p>
										<p class="truncate text-xs text-night-400">{TABLES[t.name] ?? ''}</p>
									</div>
									<span class="font-semibold text-night-100 tabular-nums"
										>{t.rows.toLocaleString()}</span
									>
								</div>
							{/each}
						</div>
						<h3 class="mt-5 text-sm">Backups</h3>
						<p class="text-xs text-night-400">
							{data.database.backups_dir} · daily at 04:00 on the server, 14 days kept
						</p>
						{#if data.database.backups.length}
							<ul class="mt-2 space-y-1 text-xs">
								{#each data.database.backups as b (b.file)}
									<li class="flex justify-between gap-3 text-night-300">
										<span class="truncate font-mono">{b.file}</span>
										<span class="shrink-0 text-night-400">{bytes(b.bytes)} · {timeAgo(b.at)}</span>
									</li>
								{/each}
							</ul>
						{:else}
							<p class="mt-2 text-xs text-night-400">None yet.</p>
						{/if}
					</div>
				</section>
			{/if}
		{/if}
	</main>
</div>
