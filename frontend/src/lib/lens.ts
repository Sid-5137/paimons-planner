/**
 * The sliding lens: in capsule tabs (`.segmented`) and glass navigation (`[data-lens]`), the
 * chosen item's pill is one element that glides to whichever item is chosen, instead of each
 * item switching its own background on and off. `watchLenses` attaches it everywhere, now and
 * as pages render, so no component has to opt in.
 */

const SEGMENTED_ACTIVE = "[aria-current='page'], [aria-selected='true'], [aria-pressed='true']";

type Lens = { update: () => void; destroy: () => void };

function attach(host: HTMLElement): Lens {
	const selector = host.dataset.lensSelector ?? SEGMENTED_ACTIVE;
	const lens = document.createElement('span');
	lens.className = 'lens-indicator';
	lens.setAttribute('aria-hidden', 'true');
	host.classList.add('has-lens');
	host.prepend(lens);
	let placed = false;

	function update() {
		const active = [...host.querySelectorAll<HTMLElement>(selector)].find(
			(el) => el.parentElement === host || el.closest('[data-lens], .segmented') === host
		);
		if (!active || !active.offsetWidth) {
			lens.style.opacity = '0';
			return;
		}
		const box = host.getBoundingClientRect();
		const at = active.getBoundingClientRect();
		const x = at.left - box.left - host.clientLeft + host.scrollLeft;
		const y = at.top - box.top - host.clientTop + host.scrollTop;
		if (!placed) lens.style.transition = 'none'; // the first placement doesn't slide in
		lens.style.width = `${at.width}px`;
		lens.style.height = `${at.height}px`;
		lens.style.transform = `translate(${x}px, ${y}px)`;
		lens.style.opacity = '1';
		if (!placed) {
			placed = true;
			requestAnimationFrame(() => requestAnimationFrame(() => (lens.style.transition = '')));
		}
	}

	const changes = new MutationObserver(update);
	changes.observe(host, {
		subtree: true,
		childList: true,
		attributes: true,
		attributeFilter: ['aria-current', 'aria-selected', 'aria-pressed', 'class']
	});
	const sizes = new ResizeObserver(update);
	sizes.observe(host);
	host.addEventListener('scroll', update, { passive: true });
	update();

	return {
		update,
		destroy() {
			changes.disconnect();
			sizes.disconnect();
			host.removeEventListener('scroll', update);
			lens.remove();
			host.classList.remove('has-lens');
		}
	};
}

/** Attach lenses to every capsule and glass nav under `root`, and keep doing so as the page
 *  changes. Returns a function that removes them all. */
export function watchLenses(root: HTMLElement = document.body): () => void {
	const lenses = new Map<HTMLElement, Lens>();

	function scan() {
		for (const host of root.querySelectorAll<HTMLElement>('.segmented, [data-lens]')) {
			if (!lenses.has(host)) lenses.set(host, attach(host));
		}
		for (const [host, lens] of lenses) {
			if (!host.isConnected) {
				lens.destroy();
				lenses.delete(host);
			}
		}
	}

	let queued = false;
	const pages = new MutationObserver(() => {
		if (queued) return;
		queued = true;
		requestAnimationFrame(() => {
			queued = false;
			scan();
		});
	});
	pages.observe(root, { childList: true, subtree: true });
	const resize = () => lenses.forEach((lens) => lens.update());
	window.addEventListener('resize', resize);
	document.fonts?.ready.then(resize); // web fonts change item widths
	scan();

	return () => {
		pages.disconnect();
		window.removeEventListener('resize', resize);
		lenses.forEach((lens) => lens.destroy());
		lenses.clear();
	};
}
