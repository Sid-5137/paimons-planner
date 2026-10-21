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

<nav class="segmented mt-4" aria-label="Characters">
	{#each tabs as t (t.href)}
		<a href={t.href} aria-current={page.url.pathname === t.href ? 'page' : undefined}>{t.label}</a>
	{/each}
</nav>
