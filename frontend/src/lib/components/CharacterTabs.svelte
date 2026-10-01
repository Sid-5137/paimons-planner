<script lang="ts">
	import { page } from '$app/state';

	interface Props {
		uid: string;
	}

	let { uid }: Props = $props();
	const tabs = $derived([
		{ href: `/u/${uid}/characters`, label: 'Builds' },
		{ href: `/u/${uid}/artifacts`, label: 'Artifacts' }
	]);
</script>

<nav
	class="mt-4 inline-flex gap-1 rounded-xl bg-night-950/60 p-1 ring-1 ring-white/[0.07]"
	aria-label="Characters"
>
	{#each tabs as t (t.href)}
		<a
			href={t.href}
			class="rounded-lg px-4 py-1.5 text-sm transition {page.url.pathname === t.href
				? 'bg-night-700 text-gold-200'
				: 'text-night-300 hover:text-night-100'}"
			aria-current={page.url.pathname === t.href ? 'page' : undefined}>{t.label}</a
		>
	{/each}
</nav>
