# Look and feel

**Feel:** "in-game menus": the warmth of a game's own menus, in our own drawing: deep navy cards with a fine gold trim, cream "paper" for anything chosen, small gold ornaments, element and rarity colours only for data. Original work, not a copy: no game assets, logos or fonts.

- **Palette** (all tokens and shared classes in `frontend/src/routes/layout.css`):
  - Ground: `.backdrop` (navy #12162B with a few tiny stars) and `.star-chart`, a faint ring chart in the top right, fixed behind everything.
  - Cards: `.panel` / `.parchment` are an opaque navy gradient (#283050 → #1D2340) with a trim border (`trim` #D3BC8E), an inner hairline (`outline` at -6px) and a small diamond ornament on the top edge (`::before`; left off on `.tile`, `.overflow-hidden` and skeletons, so give small tiles `.tile`). `.parchment` has a brighter gold edge and a warm glow, for highlight cards.
  - Chosen things are cream paper (`paper` #ECE5D8, ink `paper-ink` #353B50): the chosen tab in `.segmented`, nav items (`.nav-on`), toggle chips, `.btn-gold` (cream with a dark star disc in front when it has no icon), `.name-strip` under portraits. Unchosen controls are dark with a `trim` ring.
  - Ornaments: a four-point gold star before every `h2` in `main` and in dialogs, a round star emblem before `.page-title` (`.plain` leaves it off), gold diamond bullets in `.diamonds` lists, `.medallion` (a round gold-framed coin) for scores and grades.
  - Accent gold (`gold-*`, `gold-400` = #F1C570) for scores and highlights; `eyebrow`/`label` text is `trim-soft` uppercase.
  - Rarity: icon backgrounds run from `r5-deep`→`r5` (5★) and `r4-deep`→`r4` (4★) at 160°; stars use `star5` / `star4`. Elements are small rotated diamonds in their colour.
  - Chrome (desktop sidebar; phone top bar, full-width bottom tab bar, its More menu) is `.dock`: a darker navy with a trim edge; the phone tab bar has the ornament on top and the chosen tab is a cream circle around its icon.
- **Layout:** a sidebar with icons (`lib/components/Icon.svelte`, our own line icons) and an account switcher on desktop; a top bar and a bottom tab bar (4 tabs + More) on phones. In-page sections are `.segmented` tabs kept in the address (`?tab=`). The chosen tab and nav item get a sliding cream lens (`lib/lens.ts`: `.segmented` and `[data-lens]`).
- **Characters:** `lib/components/Portrait.svelte` is the framed character card (icon on its rarity background, element diamond, optional badge, name or level on a cream strip): roster tiles, team members, the character page header.
- **Type:** Zen Maru Gothic (headings, numbers) and Nunito (body), both OFL, served from our own site (`@fontsource`, imported in `+layout.svelte`). No proprietary game fonts and no official logos.
- **Imagery:** character and weapon icons fetched once through `/api/icons/{name}.png` (Enka, with Yatta as fallback) and cached in `backend/var/icons/`, with an initials fallback.
- **Motion:** light touches only, such as cards rising in and smooth pity-bar fills. Page changes use the View Transitions API (`onNavigate` in `+layout.svelte`, never holding navigation more than 300 ms): the page (`.vt-page`, footer included) fades out quickly and the new one rises in; the chrome (`.vt-chrome-*`) stays put above it; a character's portrait glides between the roster and their page (`view-transition-name: portrait`, set from `lib/morph.svelte.ts`). No blur in transitions (it looks muddy mid-way). Respect `prefers-reduced-motion`.
- **UX rules:**
  - Mobile first; every page must work at 390 px wide.
  - One primary action per screen.
  - Numbers explained in plain words ("21 pulls until soft pity").
  - Rarity shown with stars, not only color.
  - Good contrast. Dark is the only theme.

**Pages:** Home → Link account / Import → Dashboard → Planner → Characters (Builds, Artifacts; a compact roster grouped by role, and a page per character at `/u/[uid]/characters/[name]` with Build / Teams / Artifacts tabs) → Teams (tabs: My team, Best, Build, Pull) → Map → Endgame → History → Account → Data; the Admin console (`/admin`) has its own screen.
