<!-- The browser helper's privacy policy (the store listings link here). Keep it in step with
     extension/store/PRIVACY.md. -->
<svelte:head><title>Helper privacy policy · Paimon's Planner</title></svelte:head>

<article class="mx-auto max-w-2xl space-y-6 text-sm leading-relaxed text-night-300">
	<header>
		<p class="eyebrow">Browser helper</p>
		<h1 class="page-title mt-1.5">Privacy policy</h1>
		<p class="page-sub">Last updated: 1 October 2026</p>
	</header>

	<p>
		Paimon's Planner helper ("the helper") is a free, fan-made browser extension for Chrome and
		Edge. It is not made by, endorsed by or affiliated with HoYoverse. Its only job is to link your
		HoYoLAB login to a Paimon's Planner site that you choose, so that site can read your Genshin
		Impact wishes and characters.
	</p>

	<section class="panel space-y-2 p-5">
		<h2 class="text-base">What the helper reads</h2>
		<ul class="list-disc space-y-1.5 pl-5">
			<li>
				<b class="text-night-100">Your HoYoLAB sign-in cookies</b>, from hoyolab.com and
				hoyoverse.com in your own browser. Only these six: <code>ltoken_v2</code>,
				<code>ltuid_v2</code>,
				<code>ltmid_v2</code>, <code>cookie_token_v2</code>, <code>account_id_v2</code> and
				<code>account_mid_v2</code>. Only while its window is open.
			</li>
			<li>
				<b class="text-night-100">The address of the tab you're on</b>, only at the moment you click
				the helper's icon. It looks for a Paimon's Planner address and the one-time linking code the
				planner puts in it. It doesn't read the page itself and never sees your browsing history.
			</li>
		</ul>
	</section>

	<section class="panel space-y-2 p-5">
		<h2 class="text-base">What it sends, and where</h2>
		<ul class="list-disc space-y-1.5 pl-5">
			<li>
				Only when you press <b class="text-night-100">Link my account</b>, the helper sends those
				cookies and the one-time code to the Paimon's Planner site whose address it shows you on
				that screen. That address must use https, or be a planner on your own computer (localhost).
			</li>
			<li>
				For a page on your own computer (localhost), it first asks that page whether it's a Paimon's
				Planner. That check carries no personal data and never leaves your computer.
			</li>
			<li>
				It sends nothing anywhere else: no analytics, ads, tracking or crash reports, and no
				requests to the helper's developer or any third party. All of its code is in the extension;
				it loads no code from the internet.
			</li>
			<li>
				If you never press <b class="text-night-100">Link my account</b>, nothing leaves your
				browser.
			</li>
		</ul>
	</section>

	<section class="panel space-y-2 p-5">
		<h2 class="text-base">What it stores</h2>
		<ul class="list-disc space-y-1.5 pl-5">
			<li>
				Only the address of the last planner site you linked to, in the browser's extension storage
				on your computer, so it can offer to open that site next time.
			</li>
			<li>It never stores your cookies or any other part of your login.</li>
			<li>Uninstalling the helper removes what it stored.</li>
		</ul>
	</section>

	<section class="panel space-y-2 p-5">
		<h2 class="text-base">On the planner site</h2>
		<p>
			The planner site is run by whoever set it up (for a friends' site, the friend who shared the
			link with you; for your own copy, you). When you link:
		</p>
		<ul class="list-disc space-y-1.5 pl-5">
			<li>
				The site uses your login only to read your Genshin Impact data from HoYoverse (wish history,
				characters, account stats). It is read-only: nothing in your game changes.
			</li>
			<li>
				The site stores your login encrypted. Unlink your account on the site's Account page at any
				time to delete it, and you can delete all your data on the Data page (backup copies are
				removed within 14 days).
			</li>
		</ul>
	</section>

	<section class="space-y-2">
		<h2 class="text-base">Sharing and selling</h2>
		<p>
			Your data is never sold, never shared with anyone other than the planner site you choose, and
			never used for anything except linking your account. Its use follows the Chrome Web Store User
			Data Policy, including the Limited Use requirements.
		</p>
		<h2 class="pt-2 text-base">Changes and contact</h2>
		<p>
			If this policy changes, the new version will be posted here with a new date. Questions or
			problems: use <a href="/feedback?from=/helper-privacy" class="text-gold-300 underline"
				>Report a problem</a
			>.
		</p>
	</section>
</article>
