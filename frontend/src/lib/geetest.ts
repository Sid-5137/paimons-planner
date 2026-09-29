// Shows HoYoverse's Geetest captcha and returns its answer. Mirrors the page genshin.py uses
// for the same login flow; the script itself is served by our backend (/api/link/gt/...).
import type { CaptchaInfo } from './types';

type GeetestWindow = Window & {
	initGeetest?: (params: Record<string, unknown>, cb: (captcha: GeetestCaptcha) => void) => void;
	initGeetest4?: (params: Record<string, unknown>, cb: (captcha: GeetestCaptcha) => void) => void;
};

interface GeetestCaptcha {
	onReady(cb: () => void): GeetestCaptcha;
	onSuccess(cb: () => void): GeetestCaptcha;
	onError(cb: (e: unknown) => void): GeetestCaptcha;
	onClose?(cb: () => void): GeetestCaptcha;
	verify?(): void;
	showCaptcha?(): void;
	getValidate(): Record<string, string>;
}

const loaded = new Map<number, Promise<void>>();

function loadScript(version: 3 | 4): Promise<void> {
	let p = loaded.get(version);
	if (!p) {
		p = new Promise((resolve, reject) => {
			const s = document.createElement('script');
			s.src = `/api/link/gt/v${version}.js`;
			s.onload = () => resolve();
			s.onerror = () => {
				loaded.delete(version);
				reject(new Error("Couldn't load the captcha."));
			};
			document.head.appendChild(s);
		});
		loaded.set(version, p);
	}
	return p;
}

export async function solveCaptcha(c: CaptchaInfo): Promise<Record<string, string>> {
	await loadScript(c.version);
	const w = window as GeetestWindow;
	return new Promise((resolve, reject) => {
		const wire = (captcha: GeetestCaptcha) => {
			captcha.onReady(() => (c.version === 3 ? captcha.verify?.() : captcha.showCaptcha?.()));
			captcha.onSuccess(() => resolve(captcha.getValidate()));
			captcha.onError((e) => reject(e instanceof Error ? e : new Error('Captcha error.')));
			captcha.onClose?.(() => reject(new Error('Captcha closed.')));
		};
		if (c.version === 3) {
			if (!w.initGeetest) return reject(new Error("Couldn't start the captcha."));
			w.initGeetest(
				{
					gt: c.gt,
					challenge: c.challenge,
					new_captcha: c.new_captcha,
					api_server: c.api_server,
					https: /^https/i.test(location.protocol),
					product: 'bind',
					lang: 'en'
				},
				wire
			);
		} else {
			if (!w.initGeetest4) return reject(new Error("Couldn't start the captcha."));
			const userInfo = c.session_id
				? JSON.stringify(
						c.for_new_os_app ? { session_id: c.session_id } : { mmt_key: c.session_id }
					)
				: undefined;
			w.initGeetest4(
				{
					captchaId: c.captcha_id,
					riskType: c.risk_type,
					userInfo,
					apiServers: [c.api_server],
					product: 'bind',
					language: 'en'
				},
				wire
			);
		}
	});
}
