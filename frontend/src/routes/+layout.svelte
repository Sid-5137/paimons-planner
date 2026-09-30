<script lang="ts">
	import './layout.css';
	import favicon from '$lib/assets/favicon.svg';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';
	import { session } from '$lib/session.svelte';

	let { children } = $props();
	let menuOpen = $state(false);

	onMount(() => {
		session.refresh();
	});

	const uid = $derived(session.current?.uid ?? null);
	const links = $derived(
		uid
			? [
					{ href: `/u/${uid}`, label: 'Dashboard' },
					{ href: `/u/${uid}/planner`, label: 'Planner' },
					{ href: `/u/${uid}/characters`, label: 'Characters' },
					{ href: `/u/${uid}/teams`, label: 'Teams' },
					{ href: `/u/${uid}/endgame`, label: 'Endgame' },
					{ href: `/u/${uid}/history`, label: 'History' },
					{ href: '/link', label: 'Account' },
					{ href: '/settings', label: 'Data' }
				]
			: [
					{ href: '/link', label: 'Link account' },
					{ href: '/import', label: 'Import' }
				]
	);

	function active(href: string): boolean {
		const path = page.url.pathname;
		if (href.endsWith('/characters') && path === `/u/${uid}/artifacts`) return true;
		return href === path || (href !== `/u/${uid}` && path.startsWith(href + '/'));
	}

	function switchAccount(next: string) {
		session.select(next);
		const rest = page.url.pathname.replace(/^\/u\/\d+/, '');
		goto(`/u/${next}${page.url.pathname.startsWith('/u/') ? rest : ''}`);
	}
</script>

<svelte:head><link rel="icon" href={favicon} /></svelte:head>

<div class="stars" aria-hidden="true"></div>

<div class="relative z-10 flex min-h-screen flex-col">
	<header class="sticky top-0 z-20 border-b border-gold-400/10 bg-night-950/70 backdrop-blur-md">
		<div class="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
			<a href={uid ? `/u/${uid}` : '/'} class="flex items-center gap-2.5">
				<svg viewBox="0 0 32 32" class="h-8 w-8" aria-hidden="true">
					<defs>
						<linearGradient id="logo" x1="0" y1="0" x2="1" y2="1">
							<stop offset="0" stop-color="#f6e7c3" />
							<stop offset="1" stop-color="#c29f5d" />
						</linearGradient>
					</defs>
					<path
						d="M16 2 L19.5 12.5 L30 16 L19.5 19.5 L16 30 L12.5 19.5 L2 16 L12.5 12.5 Z"
						fill="url(#logo)"
					/>
					<circle cx="16" cy="16" r="3.2" fill="#0b1020" />
				</svg>
				<span class="font-display text-lg tracking-wide whitespace-nowrap text-gold-200"
					>Paimon's Planner</span
				>
			</a>

			<nav class="ml-auto hidden items-center gap-1 lg:flex" aria-label="Main">
				{#each links as l (l.href)}
					<a
						href={l.href}
						class="rounded-full px-2.5 py-1.5 text-sm whitespace-nowrap transition lg:px-3.5 {active(
							l.href
						)
							? 'bg-gold-400/15 text-gold-200'
							: 'text-night-300 hover:text-gold-200'}"
						aria-current={active(l.href) ? 'page' : undefined}>{l.label}</a
					>
				{/each}
			</nav>

			{#if session.accounts.length > 1 && uid}
				<select
					class="input hidden w-auto py-1.5 text-sm xl:block"
					value={uid}
					onchange={(e) => switchAccount(e.currentTarget.value)}
					aria-label="Account"
				>
					{#each session.accounts as a (a.uid)}
						<option value={a.uid}>UID {a.uid}</option>
					{/each}
				</select>
			{:else if uid}
				<span class="hidden text-xs whitespace-nowrap text-night-400 xl:block">UID {uid}</span>
			{/if}

			<button
				class="ml-auto rounded-lg p-2 text-gold-200 lg:hidden"
				aria-label="Menu"
				aria-expanded={menuOpen}
				onclick={() => (menuOpen = !menuOpen)}
			>
				<svg viewBox="0 0 24 24" class="h-6 w-6" fill="none" stroke="currentColor" stroke-width="2">
					<path d="M4 7h16M4 12h16M4 17h16" stroke-linecap="round" />
				</svg>
			</button>
		</div>
		{#if menuOpen}
			<nav
				class="flex flex-col gap-1 border-t border-gold-400/10 px-4 py-3 lg:hidden"
				aria-label="Main"
			>
				{#each links as l (l.href)}
					<a
						href={l.href}
						onclick={() => (menuOpen = false)}
						class="rounded-lg px-3 py-2 {active(l.href)
							? 'bg-gold-400/15 text-gold-200'
							: 'text-night-300'}">{l.label}</a
					>
				{/each}
				{#if session.accounts.length > 1 && uid}
					<select
						class="input mt-1 py-2 text-sm"
						value={uid}
						onchange={(e) => {
							menuOpen = false;
							switchAccount(e.currentTarget.value);
						}}
						aria-label="Account"
					>
						{#each session.accounts as a (a.uid)}
							<option value={a.uid}>UID {a.uid}</option>
						{/each}
					</select>
				{/if}
			</nav>
		{/if}
	</header>

	<main class="mx-auto w-full max-w-6xl flex-1 px-4 py-8">
		{#if session.error}
			<div class="panel mb-6 border-lost/40 px-5 py-4 text-sm text-lost">{session.error}</div>
		{/if}
		{@render children()}
	</main>

	<footer class="border-t border-gold-400/10 py-6 text-center text-xs text-night-400">
		<div class="mx-auto max-w-6xl px-4">
			Fan-made and not affiliated with HoYoverse. Genshin Impact, its characters and artwork are
			trademarks and © of HoYoverse.
			{#if session.meta?.game_version}
				<span class="ml-1 text-night-400/80">· Game data {session.meta.game_version}</span>
			{/if}
			<span class="ml-1">·</span>
			<a
				href="/feedback?from={encodeURIComponent(page.url.pathname)}"
				class="ml-1 text-gold-400 underline">Report a problem</a
			>
		</div>
	</footer>
</div>
