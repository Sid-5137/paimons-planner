<script lang="ts">
	import './layout.css';
	import favicon from '$lib/assets/favicon.svg';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';
	import { session } from '$lib/session.svelte';
	import { api, ApiError } from '$lib/api';
	import Icon, { type IconName } from '$lib/components/Icon.svelte';

	let { children } = $props();
	let moreOpen = $state(false);

	onMount(() => {
		session.refresh();
	});

	type NavLink = { href: string; label: string; icon: IconName };

	// Before the account list arrives, the address already says which account this is.
	const uid = $derived(session.current?.uid ?? page.params.uid ?? null);
	const primary = $derived<NavLink[]>(
		uid
			? [
					{ href: `/u/${uid}`, label: 'Dashboard', icon: 'home' },
					{ href: `/u/${uid}/planner`, label: 'Planner', icon: 'star' },
					{ href: `/u/${uid}/characters`, label: 'Characters', icon: 'users' },
					{ href: `/u/${uid}/teams`, label: 'Teams', icon: 'layers' },
					{ href: `/u/${uid}/map`, label: 'Map', icon: 'map' },
					{ href: `/u/${uid}/endgame`, label: 'Endgame', icon: 'trophy' },
					{ href: `/u/${uid}/history`, label: 'History', icon: 'clock' }
				]
			: [
					{ href: '/', label: 'Home', icon: 'home' },
					{ href: '/link', label: 'Link account', icon: 'link' },
					{ href: '/import', label: 'Import wishes', icon: 'download' }
				]
	);
	// Admin only on the owner's own address (the server refuses everyone else too).
	const admin = $derived<NavLink[]>(
		(session.meta?.mode === 'local' && !session.signedOut) || session.profile?.is_admin
			? [{ href: '/admin', label: 'Admin', icon: 'shield' }]
			: []
	);
	const secondary = $derived<NavLink[]>(
		uid
			? [
					{ href: '/link', label: 'Account', icon: 'link' },
					{ href: '/settings', label: 'Data', icon: 'database' },
					...admin
				]
			: [{ href: '/settings', label: 'Data', icon: 'database' }, ...admin]
	);
	// Phones: four tabs and "More" for the rest.
	const tabs = $derived(uid ? primary.slice(0, 4) : [...primary, ...secondary]);
	const overflow = $derived(uid ? [...primary.slice(4), ...secondary] : []);
	const overflowActive = $derived(overflow.some((l) => active(l.href)));

	function active(href: string): boolean {
		const path = page.url.pathname;
		if (href.endsWith('/characters') && path === `/u/${uid}/artifacts`) return true;
		if (href === '/' || href === `/u/${uid}`) return path === href;
		return href === path || path.startsWith(href + '/');
	}

	function switchAccount(next: string) {
		session.select(next);
		const rest = page.url.pathname.replace(/^\/u\/\d+/, '');
		goto(`/u/${next}${page.url.pathname.startsWith('/u/') ? rest : ''}`);
	}

	const account = $derived(session.current);
	// People appear by the username they chose, never by their in-game name.
	const accountName = $derived(session.displayName);
	const accountLine = $derived(
		account
			? [
					`UID ${account.uid}`,
					account.adventure_rank ? `AR ${account.adventure_rank}` : null,
					account.region_label
				]
					.filter(Boolean)
					.join(' · ')
			: ''
	);
	const hosted = $derived(session.meta?.mode === 'hosted');
	const signedIn = $derived(!!(session.accounts.length || session.profile?.username));

	// Log out: the planner disappears from this browser; the data stays saved.
	async function logout() {
		moreOpen = false;
		await session.logout();
		goto('/');
	}

	// Logged out: no account pages (an old link goes back to the start), and on the owner's
	// address nothing but the start page until "Log in".
	$effect(() => {
		if (!session.loaded || !session.meta) return;
		const path = page.url.pathname;
		const open = path === '/' || path === '/helper-privacy' || path.startsWith('/feedback');
		const account = /^\/u\/(\d+)/.exec(path);
		if (
			(session.meta.mode === 'local' && session.signedOut && !open) ||
			(account && !session.accounts.some((a) => a.uid === account[1]))
		) {
			goto('/', { replaceState: true });
		}
	});

	// Pending "delete my account".
	const deleteOn = $derived(
		session.profile?.delete_after
			? new Date(session.profile.delete_after).toLocaleDateString(undefined, {
					weekday: 'long',
					day: 'numeric',
					month: 'long'
				})
			: null
	);
	async function cancelDeletion() {
		session.profile = await api.cancelDeletion();
	}

	// The admin console has its own screen, without the planner's navigation.
	const adminConsole = $derived(
		page.url.pathname === '/admin' || page.url.pathname.startsWith('/admin/')
	);
	// The map uses the whole screen: no page width limit, padding or footer.
	const fullBleed = $derived(/^\/u\/\d+\/map\/?$/.test(page.url.pathname));

	// Account setup: everyone chooses a username (required) once they have something here.
	let nameDraft = $state('');
	let nameError = $state<string | null>(null);
	const askName = $derived(
		session.loaded &&
			!!session.profile &&
			!session.profile.username &&
			session.accounts.length > 0 &&
			!adminConsole &&
			page.url.pathname !== '/helper-privacy'
	);
	async function saveName(e: Event) {
		e.preventDefault();
		nameError = null;
		try {
			session.profile = await api.setUsername(nameDraft);
		} catch (err) {
			nameError = err instanceof ApiError ? err.message : 'Could not save that name.';
		}
	}
	const feedbackHref = $derived(`/feedback?from=${encodeURIComponent(page.url.pathname)}`);

	$effect(() => {
		page.url.pathname;
		moreOpen = false;
	});
</script>

<svelte:head><link rel="icon" href={favicon} /></svelte:head>

{#snippet logo(id: string)}
	<a href={uid ? `/u/${uid}` : '/'} class="flex items-center gap-2.5">
		<span
			class="grid h-9 w-9 place-items-center rounded-xl border border-gold-400/25 bg-linear-to-br from-gold-400/20 to-transparent"
		>
			<svg viewBox="0 0 32 32" class="h-5 w-5" aria-hidden="true">
				<defs>
					<linearGradient {id} x1="0" y1="0" x2="1" y2="1">
						<stop offset="0" stop-color="#fbe8bd" />
						<stop offset="1" stop-color="#d4a24c" />
					</linearGradient>
				</defs>
				<path
					d="M16 2 L19.5 12.5 L30 16 L19.5 19.5 L16 30 L12.5 19.5 L2 16 L12.5 12.5 Z"
					fill="url(#{id})"
				/>
				<circle cx="16" cy="16" r="3.2" fill="#0a0c13" />
			</svg>
		</span>
		<span class="font-display text-[1.05rem] font-semibold text-night-100">Paimon's Planner</span>
	</a>
{/snippet}

{#snippet accountCard(compact: boolean)}
	{#if account}
		<label
			class="relative flex items-center gap-3 rounded-xl border border-white/[0.07] bg-white/[0.03] {compact
				? 'px-2 py-1.5'
				: 'px-3 py-2.5'} {session.accounts.length > 1
				? 'cursor-pointer transition hover:border-white/15'
				: ''}"
		>
			<span
				class="grid shrink-0 place-items-center rounded-full bg-linear-to-br from-gold-300 to-gold-600 font-display font-semibold text-[#17120a] {compact
					? 'h-7 w-7 text-xs'
					: 'h-9 w-9 text-sm'}">{accountName.slice(0, 1).toUpperCase()}</span
			>
			<span class="min-w-0 flex-1 {compact ? 'hidden sm:block' : ''}">
				<span class="block truncate text-sm font-semibold text-night-100">{accountName}</span>
				{#if !compact}
					<span class="block truncate text-xs text-night-400">{accountLine}</span>
				{/if}
			</span>
			{#if session.accounts.length > 1}
				<Icon name="chevronDown" size={16} class="text-night-400" />
				<select
					class="absolute inset-0 cursor-pointer opacity-0"
					value={account.uid}
					onchange={(e) => switchAccount(e.currentTarget.value)}
					aria-label="Switch account"
				>
					{#each session.accounts as a (a.uid)}
						<option value={a.uid}>UID {a.uid} · {a.region_label}</option>
					{/each}
				</select>
			{/if}
		</label>
	{/if}
{/snippet}

{#if adminConsole}
	<div class="aurora" aria-hidden="true"></div>
	{@render children()}
{:else}
	<div class="aurora" aria-hidden="true"></div>

	<!-- Desktop: sidebar -->
	<aside
		class="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col gap-6 border-r border-white/[0.06] bg-night-950/70 px-4 py-5 lg:flex"
	>
		<div class="px-1">{@render logo('logo-side')}</div>
		{@render accountCard(false)}
		<nav class="flex flex-col gap-0.5" aria-label="Main">
			{#each primary as l (l.href)}
				{@const on = active(l.href)}
				<a
					href={l.href}
					class="group relative flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition {on
						? 'bg-white/[0.06] text-night-100'
						: 'text-night-300 hover:bg-white/[0.03] hover:text-night-100'}"
					aria-current={on ? 'page' : undefined}
				>
					{#if on}
						<span class="absolute top-2 bottom-2 left-0 w-0.5 rounded-full bg-gold-400"></span>
					{/if}
					<Icon
						name={l.icon}
						size={19}
						class={on ? 'text-gold-300' : 'text-night-400 group-hover:text-night-200'}
					/>
					{l.label}
				</a>
			{/each}
		</nav>
		<div class="mt-auto flex flex-col gap-0.5">
			{#each secondary as l (l.href)}
				{@const on = active(l.href)}
				<a
					href={l.href}
					class="flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition {on
						? 'bg-white/[0.06] text-night-100'
						: 'text-night-300 hover:bg-white/[0.03] hover:text-night-100'}"
					aria-current={on ? 'page' : undefined}
				>
					<Icon name={l.icon} size={19} class={on ? 'text-gold-300' : 'text-night-400'} />
					{l.label}
				</a>
			{/each}
			<a
				href={feedbackHref}
				class="flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium text-night-300 transition hover:bg-white/[0.03] hover:text-night-100"
			>
				<Icon name="message" size={19} class="text-night-400" />
				Report a problem
			</a>
			{#if signedIn}
				<button
					class="flex items-center gap-3 rounded-xl px-3 py-2 text-left text-sm font-medium text-night-300 transition hover:bg-white/[0.03] hover:text-night-100"
					onclick={() => (session.askLogout = true)}
				>
					<Icon name="logout" size={19} class="text-night-400" />
					Log out
				</button>
			{/if}
			{#if session.meta?.game_version}
				<p class="mt-3 px-3 text-[11px] text-night-400/80">
					Game data {session.meta.game_version} · v{session.meta.app_version}
				</p>
			{/if}
		</div>
	</aside>

	<div class="relative z-10 flex flex-col lg:pl-64 {fullBleed ? 'h-dvh' : 'min-h-screen'}">
		<!-- Phones and tablets: top bar -->
		<header
			class="sticky top-0 z-20 flex items-center gap-3 border-b border-white/[0.06] bg-night-900/85 px-4 py-2.5 backdrop-blur-md lg:hidden"
		>
			{@render logo('logo-top')}
			<div class="ml-auto max-w-[55%]">{@render accountCard(true)}</div>
		</header>

		<main
			class={fullBleed
				? 'relative flex min-h-0 w-full flex-1 flex-col pb-[calc(4rem+env(safe-area-inset-bottom))] lg:pb-0'
				: 'mx-auto w-full max-w-6xl flex-1 px-4 pt-6 pb-28 sm:px-6 lg:px-10 lg:pt-10 lg:pb-12'}
		>
			{#if session.error}
				<div class="panel mb-6 border-lost/40 px-5 py-4 text-sm text-lost">{session.error}</div>
			{/if}
			{#if deleteOn}
				<div
					class="mb-6 flex flex-wrap items-center gap-3 rounded-[var(--radius-card)] border border-lost/30 bg-lost/[0.08] px-5 py-3 text-sm text-night-100"
				>
					<span class="min-w-0 flex-1">
						Your account and all its data will be deleted on <b>{deleteOn}</b>.
					</span>
					<button class="btn btn-ghost py-1.5" onclick={cancelDeletion}>Cancel deletion</button>
				</div>
			{/if}
			{@render children()}
		</main>

		<footer
			class="mx-auto w-full max-w-6xl px-4 pb-28 text-center text-xs text-night-400/80 sm:px-6 lg:px-10 lg:pb-8 lg:text-left {fullBleed
				? 'hidden'
				: ''}"
		>
			Fan-made and not affiliated with HoYoverse. Genshin Impact, its characters and artwork are
			trademarks and © of HoYoverse.
			<a href={feedbackHref} class="ml-1 text-gold-400 underline-offset-2 hover:underline lg:hidden"
				>Report a problem</a
			>
		</footer>
	</div>

	<!-- Phones: bottom tab bar -->
	<nav
		class="fixed inset-x-0 bottom-0 z-30 border-t border-white/[0.07] bg-night-950/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-md lg:hidden"
		aria-label="Main"
	>
		<div class="mx-auto flex max-w-lg">
			{#each tabs as l (l.href)}
				{@const on = active(l.href)}
				<a
					href={l.href}
					class="flex flex-1 flex-col items-center gap-1 py-2.5 text-[11px] font-medium transition {on
						? 'text-gold-300'
						: 'text-night-400'}"
					aria-current={on ? 'page' : undefined}
				>
					<Icon name={l.icon} size={22} stroke={on ? 2 : 1.8} />
					{l.label.replace(' account', '').replace(' wishes', '')}
				</a>
			{/each}
			{#if overflow.length}
				<button
					class="flex flex-1 flex-col items-center gap-1 py-2.5 text-[11px] font-medium transition {overflowActive ||
					moreOpen
						? 'text-gold-300'
						: 'text-night-400'}"
					aria-expanded={moreOpen}
					onclick={() => (moreOpen = !moreOpen)}
				>
					<Icon name="more" size={22} />
					More
				</button>
			{/if}
		</div>
	</nav>

	{#if moreOpen}
		<button
			class="fixed inset-0 z-30 bg-black/50 lg:hidden"
			aria-label="Close menu"
			onclick={() => (moreOpen = false)}
		></button>
		<div
			class="rise fixed inset-x-3 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-40 rounded-2xl border border-white/10 bg-night-800 p-2 shadow-2xl lg:hidden"
		>
			{#each overflow as l (l.href)}
				<a
					href={l.href}
					class="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-medium {active(l.href)
						? 'bg-white/[0.06] text-night-100'
						: 'text-night-200'}"
				>
					<Icon name={l.icon} size={20} class="text-night-400" />
					{l.label}
				</a>
			{/each}
			<a
				href={feedbackHref}
				class="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-medium text-night-200"
			>
				<Icon name="message" size={20} class="text-night-400" />
				Report a problem
			</a>
			{#if signedIn}
				<button
					class="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-medium text-night-200"
					onclick={() => (session.askLogout = true)}
				>
					<Icon name="logout" size={20} class="text-night-400" />
					Log out
				</button>
			{/if}
		</div>
	{/if}

	{#if session.askLogout}
		<div class="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" role="presentation">
			<div
				class="panel rise w-full max-w-sm p-5"
				role="dialog"
				aria-modal="true"
				aria-labelledby="logout-title"
			>
				<h2 id="logout-title" class="text-lg">Log out?</h2>
				<p class="mt-2 text-sm text-night-300">
					{#if hosted}
						Your planner disappears from this browser but stays saved. To come back, log in with the
						same HoYoverse account, or open your private link from the Data page.
					{:else}
						Your planner disappears from this browser until you log back in. Everything stays saved
						on this computer.
					{/if}
				</p>
				<div class="mt-5 flex justify-end gap-2">
					<button class="btn btn-ghost" onclick={() => (session.askLogout = false)}>Stay</button>
					<button class="btn btn-gold" onclick={logout}>Log out</button>
				</div>
			</div>
		</div>
	{/if}

	{#if askName}
		<div class="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" role="presentation">
			<div
				class="panel rise w-full max-w-sm p-5"
				role="dialog"
				aria-modal="true"
				aria-labelledby="name-title"
			>
				<form onsubmit={saveName}>
					<p class="eyebrow">Account setup</p>
					<h2 id="name-title" class="mt-1 text-lg">Choose a username</h2>
					<p class="mt-2 text-sm text-night-300">
						Pick a name to finish setting up. It's how the planner greets you, instead of your
						in-game name. You can change it later on the Data page.
					</p>
					<input
						class="input mt-4"
						placeholder="e.g. Traveler"
						maxlength="24"
						autocomplete="nickname"
						bind:value={nameDraft}
					/>
					{#if nameError}<p class="mt-2 text-xs text-lost">{nameError}</p>{/if}
					<button class="btn btn-gold mt-5 w-full" disabled={nameDraft.trim().length < 2}
						>Continue</button
					>
				</form>
			</div>
		</div>
	{/if}
{/if}
