<script lang="ts">
	import '@fontsource-variable/nunito/wght.css';
	import '@fontsource/zen-maru-gothic/latin-500.css';
	import '@fontsource/zen-maru-gothic/latin-700.css';
	import './layout.css';
	import favicon from '$lib/assets/favicon.svg';
	import { page } from '$app/state';
	import { goto, onNavigate } from '$app/navigation';
	import { onMount } from 'svelte';
	import { session } from '$lib/session.svelte';
	import { adoptKeyFromLink, api, ApiError } from '$lib/api';
	import Icon, { type IconName } from '$lib/components/Icon.svelte';
	import { watchLenses } from '$lib/lens';

	let { children } = $props();
	let moreOpen = $state(false);

	onMount(() => {
		session.refresh();
		// A private link pasted into a tab that's already here only changes the address's end.
		const onHash = () => {
			if (session.meta?.mode === 'hosted' && adoptKeyFromLink()) location.reload();
		};
		window.addEventListener('hashchange', onHash);
		const stopLenses = watchLenses();
		return () => {
			window.removeEventListener('hashchange', onHash);
			stopLenses();
		};
	});

	// Page transitions: the browser animates from the old page to the new one (layout.css,
	// "Page transitions"). Browsers without View Transitions, and reduced motion, just switch.
	onNavigate((navigation) => {
		if (
			!document.startViewTransition ||
			document.hidden ||
			matchMedia('(prefers-reduced-motion: reduce)').matches
		) {
			return;
		}
		return new Promise((resolve) => {
			// The browser starts the transition on its next frame. A throttled page may not draw
			// one for a while, and the navigation must never wait on it: go ahead without it.
			const late = setTimeout(resolve, 300);
			const transition = document.startViewTransition(async () => {
				clearTimeout(late);
				resolve();
				await navigation.complete;
			});
			transition.ready.catch(() => {}); // a skipped transition isn't an error
		});
	});

	// The page's own account is the one shown in the menu, however it was opened.
	$effect(() => {
		const here = page.params.uid;
		if (here && here !== session.uid && session.accounts.some((a) => a.uid === here))
			session.select(here);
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
		// (If the account list couldn't be read, nothing is known: stay put.)
		if (!session.loaded || !session.meta || session.error) return;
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
		try {
			session.profile = await api.cancelDeletion();
		} catch {
			goto('/settings'); // it can be cancelled there too, with what went wrong
		}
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
		<span class="medallion h-9 w-9 border-[1.5px]">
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
				<circle cx="16" cy="16" r="3.2" fill="#1a2040" />
			</svg>
		</span>
		<span class="font-display text-[1.05rem] font-bold text-night-100">Paimon's Planner</span>
	</a>
{/snippet}

{#snippet ground()}
	<div class="backdrop" aria-hidden="true"></div>
	<!-- A faint star chart in the top corner: rings, spokes and a few dashes. -->
	<svg class="star-chart" viewBox="0 0 300 300" aria-hidden="true">
		<g fill="none" stroke="#d3bc8e" stroke-opacity="0.09">
			<circle cx="150" cy="150" r="148" />
			<circle cx="150" cy="150" r="120" stroke-dasharray="2 6" />
			<circle cx="150" cy="150" r="92" />
			<circle cx="150" cy="150" r="40" stroke-dasharray="1 4" />
			<path d="M150 0v300M0 150h300M44 44l212 212M44 256 256 44" />
		</g>
	</svg>
{/snippet}

{#snippet ornament(cls: string)}
	<span
		class="pointer-events-none absolute left-1/2 h-3 w-16 -translate-x-1/2 bg-[image:var(--ornament)] bg-contain bg-center bg-no-repeat {cls}"
		aria-hidden="true"
	></span>
{/snippet}

{#snippet accountCard(compact: boolean)}
	{#if account}
		<label
			class="relative flex items-center gap-3 rounded-xl border border-trim/25 bg-night-950/45 {compact
				? 'px-1.5 py-1'
				: 'px-3 py-2.5'} {session.accounts.length > 1
				? 'cursor-pointer transition hover:border-trim/50'
				: ''}"
		>
			<span
				class="grid shrink-0 place-items-center rounded-full bg-paper font-display font-bold text-paper-ink ring-2 ring-trim/80 ring-offset-2 ring-offset-night-800 {compact
					? 'h-7 w-7 text-xs'
					: 'h-9 w-9 text-sm'}">{accountName.slice(0, 1).toUpperCase()}</span
			>
			<span class="min-w-0 flex-1 {compact ? 'hidden sm:block' : ''}">
				<span class="block truncate text-sm font-extrabold text-night-100">{accountName}</span>
				{#if !compact}
					<span class="block truncate text-xs text-night-400">{accountLine}</span>
				{/if}
			</span>
			{#if session.accounts.length > 1}
				<Icon name="chevronDown" size={16} class="text-trim" />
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
	{@render ground()}
	{@render children()}
{:else}
	{@render ground()}

	<!-- Desktop: sidebar -->
	<aside
		class="vt-chrome-side dock no-scrollbar fixed inset-y-3 left-3 z-30 hidden w-60 flex-col gap-5 overflow-y-auto rounded-[18px] px-3 py-4 outline-1 -outline-offset-6 outline-trim/12 lg:flex"
	>
		<div class="px-1">{@render logo('logo-side')}</div>
		{@render accountCard(false)}
		<div class="h-px bg-linear-to-r from-trim/0 via-trim/45 to-trim/0" aria-hidden="true"></div>
		<nav class="flex flex-col gap-0.5" aria-label="Main" data-lens data-lens-selector=".nav-on">
			{#each primary as l (l.href)}
				{@const on = active(l.href)}
				<a
					href={l.href}
					class="group relative flex items-center gap-3 rounded-full px-3.5 py-2 text-sm font-bold transition {on
						? 'nav-on font-extrabold'
						: 'text-night-300 hover:bg-white/[0.05] hover:text-night-100'}"
					aria-current={on ? 'page' : undefined}
				>
					<Icon
						name={l.icon}
						size={19}
						class={on ? '' : 'text-trim-soft/80 group-hover:text-trim'}
					/>
					{l.label}
				</a>
			{/each}
		</nav>
		<div class="mt-auto flex flex-col gap-0.5" data-lens data-lens-selector=".nav-on">
			{#each secondary as l (l.href)}
				{@const on = active(l.href)}
				<a
					href={l.href}
					class="flex items-center gap-3 rounded-full px-3.5 py-2 text-sm font-bold transition {on
						? 'nav-on font-extrabold'
						: 'text-night-300 hover:bg-white/[0.05] hover:text-night-100'}"
					aria-current={on ? 'page' : undefined}
				>
					<Icon name={l.icon} size={19} class={on ? '' : 'text-trim-soft/80'} />
					{l.label}
				</a>
			{/each}
			<a
				href={feedbackHref}
				class="flex items-center gap-3 rounded-full px-3.5 py-2 text-sm font-bold text-night-300 transition hover:bg-white/[0.05] hover:text-night-100"
			>
				<Icon name="message" size={19} class="text-trim-soft/80" />
				Report a problem
			</a>
			{#if signedIn}
				<button
					class="flex items-center gap-3 rounded-full px-3.5 py-2 text-left text-sm font-bold text-night-300 transition hover:bg-white/[0.05] hover:text-night-100"
					onclick={() => (session.askLogout = true)}
				>
					<Icon name="logout" size={19} class="text-trim-soft/80" />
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

	<div class="relative z-10 flex flex-col lg:pl-[16.5rem] {fullBleed ? 'h-dvh' : 'min-h-screen'}">
		<!-- Phones and tablets: top bar -->
		<header
			class="vt-chrome-top dock sticky top-0 z-20 flex items-center gap-3 border-x-0 border-t-0 px-4 py-2.5 shadow-none lg:hidden"
		>
			{@render logo('logo-top')}
			<div class="ml-auto max-w-[55%]">{@render accountCard(true)}</div>
		</header>

		<!-- The page (and its footer) is what changes between pages; the chrome stays. -->
		<div class="vt-page flex min-h-0 flex-1 flex-col">
			<main
				class={fullBleed
					? 'relative flex min-h-0 w-full flex-1 flex-col pb-[calc(4.75rem+env(safe-area-inset-bottom))] lg:pb-0'
					: 'mx-auto w-full max-w-6xl flex-1 px-4 pt-6 pb-28 sm:px-6 lg:px-10 lg:pt-10 lg:pb-12'}
			>
				{#if session.error}
					<div class="panel tile mb-6 border-lost/40 px-5 py-4 text-sm text-lost">
						{session.error}
					</div>
				{/if}
				{#if deleteOn}
					<div
						class="mb-6 flex flex-wrap items-center gap-3 rounded-[var(--radius-card)] border border-lost/35 bg-lost/[0.08] px-5 py-3 text-sm text-night-100"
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
				<a
					href={feedbackHref}
					class="ml-1 text-gold-400 underline-offset-2 hover:underline lg:hidden"
					>Report a problem</a
				>
			</footer>
		</div>
	</div>

	<!-- Phones: bottom tab bar -->
	<nav
		class="vt-chrome-tabs dock fixed inset-x-0 bottom-0 z-30 border-x-0 border-b-0 px-2 pt-2 pb-[calc(0.6rem+env(safe-area-inset-bottom))] shadow-none lg:hidden"
		aria-label="Main"
	>
		{@render ornament('-top-1.5')}
		<div class="mx-auto flex max-w-lg" data-lens data-lens-selector=".nav-on">
			{#each tabs as l (l.href)}
				{@const on = active(l.href)}
				<a
					href={l.href}
					class="flex flex-1 flex-col items-center gap-0.5 text-[10.5px] transition {on
						? 'font-extrabold text-night-100'
						: 'font-bold text-night-400'}"
					aria-current={on ? 'page' : undefined}
				>
					<span class="grid h-9 w-9 place-items-center rounded-full {on ? 'nav-on' : ''}">
						<Icon name={l.icon} size={20} stroke={on ? 2 : 1.8} />
					</span>
					{l.label.replace(' account', '').replace(' wishes', '').replace('Dashboard', 'Home')}
				</a>
			{/each}
			{#if overflow.length}
				{@const on = overflowActive || moreOpen}
				<button
					class="flex flex-1 flex-col items-center gap-0.5 text-[10.5px] transition {on
						? 'font-extrabold text-night-100'
						: 'font-bold text-night-400'}"
					aria-expanded={moreOpen}
					onclick={() => (moreOpen = !moreOpen)}
				>
					<span class="grid h-9 w-9 place-items-center rounded-full {on ? 'nav-on' : ''}">
						<Icon name="more" size={20} />
					</span>
					More
				</button>
			{/if}
		</div>
	</nav>

	{#if moreOpen}
		<button
			class="fixed inset-0 z-30 bg-night-950/60 lg:hidden"
			aria-label="Close menu"
			onclick={() => (moreOpen = false)}
		></button>
		<div
			class="dock rise fixed inset-x-3 bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-40 rounded-2xl p-2 outline-1 -outline-offset-6 outline-trim/12 lg:hidden"
		>
			{@render ornament('-top-1.5')}
			{#each overflow as l (l.href)}
				{@const on = active(l.href)}
				<a
					href={l.href}
					class="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-bold {on
						? 'nav-on'
						: 'text-night-200'}"
				>
					<Icon name={l.icon} size={20} class={on ? '' : 'text-trim-soft/80'} />
					{l.label}
				</a>
			{/each}
			<a
				href={feedbackHref}
				class="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-bold text-night-200"
			>
				<Icon name="message" size={20} class="text-trim-soft/80" />
				Report a problem
			</a>
			{#if signedIn}
				<button
					class="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-bold text-night-200"
					onclick={() => (session.askLogout = true)}
				>
					<Icon name="logout" size={20} class="text-trim-soft/80" />
					Log out
				</button>
			{/if}
		</div>
	{/if}

	{#if session.askLogout}
		<div class="fixed inset-0 z-50 grid place-items-center bg-night-950/70 p-4" role="presentation">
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
		<div class="fixed inset-0 z-50 grid place-items-center bg-night-950/70 p-4" role="presentation">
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
