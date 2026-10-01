<script lang="ts">
	import { goto } from '$app/navigation';
	import { session } from '$lib/session.svelte';
	import UidLookup from '$lib/components/UidLookup.svelte';
	import Icon, { type IconName } from '$lib/components/Icon.svelte';

	$effect(() => {
		if (session.loaded && session.current) {
			goto(`/u/${session.current.uid}`, { replaceState: true });
		}
	});

	const features: { icon: IconName; title: string; body: string }[] = [
		{
			icon: 'star',
			title: 'Pity & guarantees',
			body: 'Exact 5★ and 4★ pity on every banner, Capturing Radiance, and your real odds by banner end.'
		},
		{
			icon: 'users',
			title: 'Builds that matter',
			body: 'Every character graded, the next upgrades worth doing, and who should wear which artifact.'
		},
		{
			icon: 'layers',
			title: 'Teams from your roster',
			body: 'The best teams from the characters you own today, and once everyone is built.'
		},
		{
			icon: 'trophy',
			title: 'Abyss & Theater',
			body: "Two teams for this period's Spiral Abyss and who can enter Imaginarium Theater."
		},
		{
			icon: 'moon',
			title: 'Spend your resin',
			body: "Today's domains and bosses, picked for the characters you actually use."
		},
		{
			icon: 'sparkle',
			title: 'Saving for someone?',
			body: 'Primogems, income and pity turned into a plain answer: will you make it?'
		}
	];
</script>

<svelte:head><title>Paimon's Planner</title></svelte:head>

{#if session.loaded && session.signedOut && session.meta?.mode === 'local'}
	<section class="rise mx-auto max-w-sm pt-16 text-center">
		<span
			class="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-gold-400/25 bg-gold-400/10 text-gold-300"
		>
			<Icon name="logout" size={26} />
		</span>
		<h1 class="page-title mt-5">You're logged out</h1>
		<p class="page-sub">Your planner is hidden on this browser. Everything is still saved.</p>
		<button class="btn btn-gold mt-6 px-8" onclick={() => session.logIn()}>Log in</button>
	</section>
{:else if !session.loaded || session.current}
	<div class="grid gap-4 py-16">
		<div class="skeleton mx-auto h-10 w-2/3 max-w-md"></div>
		<div class="skeleton mx-auto h-5 w-1/2 max-w-sm"></div>
	</div>
{:else}
	<section class="rise mx-auto max-w-3xl pt-4 pb-10 text-center sm:pt-10">
		<p
			class="mx-auto mb-5 inline-flex items-center gap-2 rounded-full border border-gold-400/25 bg-gold-400/[0.07] px-3 py-1 text-xs font-medium text-gold-300"
		>
			<Icon name="sparkle" size={14} /> Genshin Impact planner · free · read-only
		</p>
		<h1 class="font-display text-4xl leading-[1.05] font-semibold sm:text-6xl">
			Know your pity.<br />
			<span
				class="bg-linear-to-r from-gold-200 via-gold-300 to-gold-500 bg-clip-text text-transparent"
				>Plan your pulls.</span
			>
		</h1>
		<p class="mx-auto mt-5 max-w-xl text-base text-night-300">
			Your banners, characters, teams and resin in one place, worked out for your account. Not
			generic tier lists.
		</p>
	</section>

	<section class="grid gap-4 md:grid-cols-3">
		<a
			href="/link"
			class="panel group relative flex flex-col gap-3 overflow-hidden p-5 ring-1 ring-gold-400/30 transition hover:ring-gold-400/60"
		>
			<span
				class="chip absolute top-4 right-4 bg-gold-400/15 text-[10px] tracking-wide text-gold-300 uppercase"
				>Best</span
			>
			<span class="grid h-10 w-10 place-items-center rounded-xl bg-gold-400/15 text-gold-300">
				<Icon name="link" size={20} />
			</span>
			<div>
				<h2 class="text-lg">Link your account</h2>
				<p class="mt-1 text-sm text-night-400">
					Everything: wishes, all characters and artifacts, resin, primogems. Updates with one tap.
				</p>
			</div>
			<span class="mt-auto inline-flex items-center gap-1 text-sm font-semibold text-gold-300">
				Start <Icon name="chevronRight" size={16} class="transition group-hover:translate-x-0.5" />
			</span>
		</a>

		<div class="panel flex flex-col gap-3 p-5">
			<span class="grid h-10 w-10 place-items-center rounded-xl bg-white/[0.05] text-night-200">
				<Icon name="search" size={20} />
			</span>
			<div>
				<h2 class="text-lg">Just your UID</h2>
				<p class="mt-1 text-sm text-night-400">
					No login. Shows the characters in your in-game showcase, with builds and teams.
				</p>
			</div>
			<div class="mt-auto"><UidLookup compact /></div>
		</div>

		<a href="/import" class="panel group flex flex-col gap-3 p-5 transition hover:border-white/15">
			<span class="grid h-10 w-10 place-items-center rounded-xl bg-white/[0.05] text-night-200">
				<Icon name="download" size={20} />
			</span>
			<div>
				<h2 class="text-lg">Import wishes</h2>
				<p class="mt-1 text-sm text-night-400">
					Paste your wish-history link (PC), or bring a UIGF file from another tracker.
				</p>
			</div>
			<span class="mt-auto inline-flex items-center gap-1 text-sm font-semibold text-night-200">
				Import <Icon name="chevronRight" size={16} class="transition group-hover:translate-x-0.5" />
			</span>
		</a>
	</section>

	<p class="mt-4 text-center text-xs text-night-400">
		Read-only: nothing in your game changes. {session.meta?.mode === 'hosted'
			? 'Your password passes through this site to HoYoverse once and is never saved.'
			: 'Your password goes only to HoYoverse and is never saved.'}
	</p>

	<section class="mt-14">
		<h2 class="mb-4 text-center text-xl">What you get</h2>
		<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
			{#each features as f (f.title)}
				<div class="well flex gap-3 p-4">
					<span
						class="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-gold-400/10 text-gold-300"
					>
						<Icon name={f.icon} size={18} />
					</span>
					<div>
						<h3 class="text-sm font-semibold">{f.title}</h3>
						<p class="mt-0.5 text-sm text-night-400">{f.body}</p>
					</div>
				</div>
			{/each}
		</div>
	</section>
{/if}
