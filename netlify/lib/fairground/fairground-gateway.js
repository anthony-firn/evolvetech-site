import { _ as e, d as t, f as n, m as r, o as i, p as a, s as o, u as s, v as c, y as l } from "./pq-Dea4j2eJ.js";
import { a as u, n as d } from "./pricing-Dk-wzCdh.js";
// node_modules/nostr-tools/node_modules/@scure/base/index.js
function f(e) {
	return e instanceof Uint8Array || ArrayBuffer.isView(e) && e.constructor.name === "Uint8Array";
}
function p(e, t) {
	return Array.isArray(t) ? t.length === 0 ? !0 : e ? t.every((e) => typeof e == "string") : t.every((e) => Number.isSafeInteger(e)) : !1;
}
function m(e) {
	if (typeof e != "function") throw Error("function expected");
	return !0;
}
function h(e, t) {
	if (typeof t != "string") throw Error(`${e}: string expected`);
	return !0;
}
function g(e) {
	if (!Number.isSafeInteger(e)) throw Error(`invalid integer: ${e}`);
}
function _(e) {
	if (!Array.isArray(e)) throw Error("array expected");
}
function v(e, t) {
	if (!p(!0, t)) throw Error(`${e}: array of strings expected`);
}
function y(e, t) {
	if (!p(!1, t)) throw Error(`${e}: array of numbers expected`);
}
function b(...e) {
	let t = (e) => e, n = (e, t) => (n) => e(t(n));
	return {
		encode: e.map((e) => e.encode).reduceRight(n, t),
		decode: e.map((e) => e.decode).reduce(n, t)
	};
}
function x(e) {
	let t = typeof e == "string" ? e.split("") : e, n = t.length;
	v("alphabet", t);
	let r = new Map(t.map((e, t) => [e, t]));
	return {
		encode: (r) => (_(r), r.map((r) => {
			if (!Number.isSafeInteger(r) || r < 0 || r >= n) throw Error(`alphabet.encode: digit index outside alphabet "${r}". Allowed: ${e}`);
			return t[r];
		})),
		decode: (t) => (_(t), t.map((t) => {
			h("alphabet.decode", t);
			let n = r.get(t);
			if (n === void 0) throw Error(`Unknown letter: "${t}". Allowed: ${e}`);
			return n;
		}))
	};
}
function S(e = "") {
	return h("join", e), {
		encode: (t) => (v("join.decode", t), t.join(e)),
		decode: (t) => (h("join.decode", t), t.split(e))
	};
}
function C(e, t = "=") {
	return g(e), h("padding", t), {
		encode(n) {
			for (v("padding.encode", n); n.length * e % 8;) n.push(t);
			return n;
		},
		decode(n) {
			v("padding.decode", n);
			let r = n.length;
			if (r * e % 8) throw Error("padding: invalid, string should have whole number of bytes");
			for (; r > 0 && n[r - 1] === t; r--) if ((r - 1) * e % 8 == 0) throw Error("padding: invalid, string has too much padding");
			return n.slice(0, r);
		}
	};
}
function w(e) {
	return m(e), {
		encode: (e) => e,
		decode: (t) => e(t)
	};
}
var T = (e, t) => t === 0 ? e : T(t, e % t), E = /* @__NO_SIDE_EFFECTS__ */ (e, t) => e + (t - T(e, t)), D = /* @__PURE__ */ (() => {
	let e = [];
	for (let t = 0; t < 40; t++) e.push(2 ** t);
	return e;
})();
function O(e, t, n, r) {
	if (_(e), t <= 0 || t > 32) throw Error(`convertRadix2: wrong from=${t}`);
	if (n <= 0 || n > 32) throw Error(`convertRadix2: wrong to=${n}`);
	if (/* @__PURE__ */ E(t, n) > 32) throw Error(`convertRadix2: carry overflow from=${t} to=${n} carryBits=${/* @__PURE__ */ E(t, n)}`);
	let i = 0, a = 0, o = D[t], s = D[n] - 1, c = [];
	for (let r of e) {
		if (g(r), r >= o) throw Error(`convertRadix2: invalid data word=${r} from=${t}`);
		if (i = i << t | r, a + t > 32) throw Error(`convertRadix2: carry overflow pos=${a} from=${t}`);
		for (a += t; a >= n; a -= n) c.push((i >> a - n & s) >>> 0);
		let e = D[a];
		if (e === void 0) throw Error("invalid carry");
		i &= e - 1;
	}
	if (i = i << n - a & s, !r && a >= t) throw Error("Excess padding");
	if (!r && i > 0) throw Error(`Non-zero padding: ${i}`);
	return r && a > 0 && c.push(i >>> 0), c;
}
function k(e, t = !1) {
	if (g(e), e <= 0 || e > 32) throw Error("radix2: bits should be in (0..32]");
	if (/* @__PURE__ */ E(8, e) > 32 || /* @__PURE__ */ E(e, 8) > 32) throw Error("radix2: carry overflow");
	return {
		encode: (n) => {
			if (!f(n)) throw Error("radix2.encode input should be Uint8Array");
			return O(Array.from(n), 8, e, !t);
		},
		decode: (n) => (y("radix2.decode", n), Uint8Array.from(O(n, e, 8, t)))
	};
}
function A(e) {
	return m(e), function(...t) {
		try {
			return e.apply(null, t);
		} catch {}
	};
}
b(k(4), x("0123456789ABCDEF"), S("")), b(k(5), x("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"), C(5), S("")), b(k(5), x("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"), S("")), b(k(5), x("0123456789ABCDEFGHIJKLMNOPQRSTUV"), C(5), S("")), b(k(5), x("0123456789ABCDEFGHIJKLMNOPQRSTUV"), S("")), b(k(5), x("0123456789ABCDEFGHJKMNPQRSTVWXYZ"), S(""), w((e) => e.toUpperCase().replace(/O/g, "0").replace(/[IL]/g, "1")));
var j = typeof Uint8Array.from([]).toBase64 == "function" && typeof Uint8Array.fromBase64 == "function";
j || b(k(6), x("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"), C(6), S("")), b(k(6), x("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"), S("")), j || b(k(6), x("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"), C(6), S("")), b(k(6), x("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"), S(""));
var M = b(x("qpzry9x8gf2tvdw0s3jn54khce6mua7l"), S("")), N = [
	996825010,
	642813549,
	513874426,
	1027748829,
	705979059
];
function P(e) {
	let t = e >> 25, n = (e & 33554431) << 5;
	for (let e = 0; e < N.length; e++) (t >> e & 1) == 1 && (n ^= N[e]);
	return n;
}
function F(e, t, n = 1) {
	let r = e.length, i = 1;
	for (let t = 0; t < r; t++) {
		let n = e.charCodeAt(t);
		if (n < 33 || n > 126) throw Error(`Invalid prefix (${e})`);
		i = P(i) ^ n >> 5;
	}
	i = P(i);
	for (let t = 0; t < r; t++) i = P(i) ^ e.charCodeAt(t) & 31;
	for (let e of t) i = P(i) ^ e;
	for (let e = 0; e < 6; e++) i = P(i);
	return i ^= n, M.encode(O([i % D[30]], 30, 5, !1));
}
function ee(e) {
	let t = e === "bech32" ? 1 : 734539939, n = k(5), r = n.decode, i = n.encode, a = A(r);
	function o(e, n, r = 90) {
		h("bech32.encode prefix", e), f(n) && (n = Array.from(n)), y("bech32.encode", n);
		let i = e.length;
		if (i === 0) throw TypeError(`Invalid prefix length ${i}`);
		let a = i + 7 + n.length;
		if (r !== !1 && a > r) throw TypeError(`Length ${a} exceeds limit ${r}`);
		let o = e.toLowerCase(), s = F(o, n, t);
		return `${o}1${M.encode(n)}${s}`;
	}
	function s(e, n = 90) {
		h("bech32.decode input", e);
		let r = e.length;
		if (r < 8 || n !== !1 && r > n) throw TypeError(`invalid string length: ${r} (${e}). Expected (8..${n})`);
		let i = e.toLowerCase();
		if (e !== i && e !== e.toUpperCase()) throw Error("String must be lowercase or uppercase");
		let a = i.lastIndexOf("1");
		if (a === 0 || a === -1) throw Error("Letter \"1\" must be present between prefix and data only");
		let o = i.slice(0, a), s = i.slice(a + 1);
		if (s.length < 6) throw Error("Data must be at least 6 characters long");
		let c = M.decode(s).slice(0, -6), l = F(o, c, t);
		if (!s.endsWith(l)) throw Error(`Invalid checksum in ${e}: expected "${l}"`);
		return {
			prefix: o,
			words: c
		};
	}
	let c = A(s);
	function l(e) {
		let { prefix: t, words: n } = s(e, !1);
		return {
			prefix: t,
			words: n,
			bytes: r(n)
		};
	}
	function u(e, t) {
		return o(e, i(t));
	}
	return {
		encode: o,
		decode: s,
		encodeFromBytes: u,
		decodeToBytes: l,
		decodeUnsafe: c,
		fromWords: r,
		fromWordsUnsafe: a,
		toWords: i
	};
}
var I = ee("bech32");
ee("bech32m"), typeof Uint8Array.from([]).toHex == "function" && typeof Uint8Array.fromHex == "function" || b(k(4), x("0123456789abcdef"), S(""), w((e) => {
	if (typeof e != "string" || e.length % 2 != 0) throw TypeError(`hex.decode: expected string, got ${typeof e} with length ${e.length}`);
	return e.toLowerCase();
}));
// node_modules/nostr-tools/lib/esm/nip19.js
var L = new TextDecoder("utf-8");
new TextEncoder();
var te = 5e3;
function ne(e) {
	let { prefix: t, words: n } = I.decode(e, te), r = new Uint8Array(I.fromWords(n));
	switch (t) {
		case "nprofile": {
			let e = R(r);
			if (!e[0]?.[0]) throw Error("missing TLV 0 for nprofile");
			if (e[0][0].length !== 32) throw Error("TLV 0 should be 32 bytes");
			return {
				type: "nprofile",
				data: {
					pubkey: c(e[0][0]),
					relays: e[1] ? e[1].map((e) => L.decode(e)) : []
				}
			};
		}
		case "nevent": {
			let e = R(r);
			if (!e[0]?.[0]) throw Error("missing TLV 0 for nevent");
			if (e[0][0].length !== 32) throw Error("TLV 0 should be 32 bytes");
			if (e[2] && e[2][0].length !== 32) throw Error("TLV 2 should be 32 bytes");
			if (e[3] && e[3][0].length !== 4) throw Error("TLV 3 should be 4 bytes");
			return {
				type: "nevent",
				data: {
					id: c(e[0][0]),
					relays: e[1] ? e[1].map((e) => L.decode(e)) : [],
					author: e[2]?.[0] ? c(e[2][0]) : void 0,
					kind: e[3]?.[0] ? parseInt(c(e[3][0]), 16) : void 0
				}
			};
		}
		case "naddr": {
			let e = R(r);
			if (!e[0]?.[0]) throw Error("missing TLV 0 for naddr");
			if (!e[2]?.[0]) throw Error("missing TLV 2 for naddr");
			if (e[2][0].length !== 32) throw Error("TLV 2 should be 32 bytes");
			if (!e[3]?.[0]) throw Error("missing TLV 3 for naddr");
			if (e[3][0].length !== 4) throw Error("TLV 3 should be 4 bytes");
			return {
				type: "naddr",
				data: {
					identifier: L.decode(e[0][0]),
					pubkey: c(e[2][0]),
					kind: parseInt(c(e[3][0]), 16),
					relays: e[1] ? e[1].map((e) => L.decode(e)) : []
				}
			};
		}
		case "nsec": return {
			type: t,
			data: r
		};
		case "npub":
		case "note": return {
			type: t,
			data: c(r)
		};
		default: throw Error(`unknown prefix ${t}`);
	}
}
function R(e) {
	let t = {}, n = e;
	for (; n.length > 0;) {
		if (n.length < 2) throw Error("not enough data to read TLV");
		let e = n[0], r = n[1], i = n.slice(2, 2 + r);
		if (n = n.slice(2 + r), i.length < r) throw Error(`not enough data to read on TLV ${e}`);
		t[e] = t[e] || [], t[e].push(i);
	}
	return t;
}
function z(e) {
	return ie("npub", l(e));
}
function re(e, t) {
	let n = I.toWords(t);
	return I.encode(e, n, te);
}
function ie(e, t) {
	return re(e, t);
}
// src/mp3.ts
var ae = (e, t) => e.version === t.version && e.sampleRate === t.sampleRate && e.channels === t.channels, B = (e, t) => `${r.show}:${e}:${t}`;
function oe(e) {
	let i = n(e, "d"), a = n(e, "title"), o = n(e, "image"), [, s, c] = t(e, "category") ?? [], l = n(e, "guid");
	if (e.kind !== r.show || !i || !a || !o || !s || !l) return;
	let [, u, d] = t(e, "owner") ?? [], f = n(e, "type");
	return {
		event: e,
		creator: e.pubkey,
		address: B(e.pubkey, i),
		slug: i,
		title: a,
		description: e.content,
		image: o,
		author: n(e, "author") ?? a,
		category: s,
		subcategory: c || void 0,
		explicit: n(e, "explicit") === "true",
		language: n(e, "language") ?? "en",
		type: f === "serial" ? "serial" : "episodic",
		ownerName: u || void 0,
		ownerEmail: d || void 0,
		link: n(e, "r"),
		copyright: n(e, "copyright"),
		guid: l
	};
}
function se(e) {
	if (!e) return;
	let [t, n, r, i, a, o] = e.slice(1).map(Number);
	if ([
		1,
		2,
		2.5
	].includes(t) && n > 0 && (r === 1 || r === 2) && [
		i,
		a,
		o
	].every(Number.isSafeInteger) && 0 <= i && i <= a && a < o) return {
		version: t,
		sampleRate: n,
		channels: r,
		id3End: i,
		audioStart: a,
		audioEnd: o
	};
}
function ce(e) {
	return e.tags.filter((e) => e[0] === "break").map((e) => ({
		at: Number(e[1]),
		byteOffset: e[2] === void 0 ? void 0 : Number(e[2])
	})).filter((e) => Number.isFinite(e.at) && e.at > 0 && (e.byteOffset === void 0 || Number.isSafeInteger(e.byteOffset))).sort((e, t) => e.at - t.at);
}
var V = (e) => e && /^\d+(\.\d+)?$/.test(e) && Number(e) > 0 ? Number(e) : void 0;
function le(e) {
	let i = n(e, "a"), a = n(e, "guid"), o = n(e, "title"), [, s, c = "audio/mpeg"] = t(e, "audio") ?? [];
	if (e.kind !== 54 || !i?.startsWith(`${r.show}:${e.pubkey}:`) || !a || !o || !s?.startsWith("https://")) return;
	let [, l, u] = t(e, "transcript") ?? [], d = n(e, "episode_type");
	return {
		event: e,
		creator: e.pubkey,
		published: e.created_at,
		show: i,
		guid: a,
		title: o,
		description: e.content || n(e, "description") || "",
		audio: {
			url: s,
			type: c,
			size: V(n(e, "size")),
			duration: V(n(e, "duration"))
		},
		image: n(e, "image"),
		episode: V(n(e, "episode")),
		season: V(n(e, "season")),
		episodeType: d === "trailer" || d === "bonus" ? d : "full",
		explicit: n(e, "explicit") === "true",
		hls: n(e, "hls"),
		transcript: l ? {
			url: l,
			type: u ?? "text/plain"
		} : void 0,
		breaks: ce(e),
		mp3: se(t(e, "mp3"))
	};
}
function ue(e, t) {
	let n = /* @__PURE__ */ new Map();
	for (let r of e) {
		let e = le(r);
		if (!e || e.show !== t) continue;
		let i = n.get(e.guid);
		(!i || r.created_at > i.event.created_at) && n.set(e.guid, e);
	}
	return [...n.values()].sort((e, t) => t.published - e.published);
}
var H = (e) => e.replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&apos;"
})[e]), U = (e, t) => t === void 0 || t === "" ? "" : `<${e}>${H(String(t))}</${e}>`, de = (e) => e.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f￾￿]/g, "");
function fe(e, t, n) {
	let r = (e) => (/* @__PURE__ */ new Date(e * 1e3)).toUTCString(), i = e.subcategory ? `<itunes:category text="${H(e.category)}"><itunes:category text="${H(e.subcategory)}"/></itunes:category>` : `<itunes:category text="${H(e.category)}"/>`, a = e.ownerEmail ? `<itunes:owner>${U("itunes:name", e.ownerName ?? e.author)}${U("itunes:email", e.ownerEmail)}</itunes:owner>` : "", o = t.map((t) => [
		"<item>",
		U("title", t.title),
		U("description", t.description),
		U("link", n.pageUrl(t)),
		`<guid isPermaLink="false">${H(t.guid)}</guid>`,
		U("pubDate", r(t.published)),
		`<enclosure url="${H(n.enclosureUrl(t))}" length="${t.audio.size ?? 0}" type="${H(t.audio.type)}"/>`,
		U("itunes:duration", t.audio.duration ? Math.round(t.audio.duration) : void 0),
		U("itunes:episode", t.episode),
		U("itunes:season", t.season),
		U("itunes:episodeType", t.episodeType ?? "full"),
		U("itunes:explicit", t.explicit || e.explicit ? "true" : "false"),
		t.image ? `<itunes:image href="${H(t.image)}"/>` : "",
		t.transcript ? `<podcast:transcript url="${H(t.transcript.url)}" type="${H(t.transcript.type)}"/>` : "",
		t.hls ? `<podcast:alternateEnclosure type="application/x-mpegURL"><podcast:source uri="${H(t.hls)}"/></podcast:alternateEnclosure>` : "",
		"</item>"
	].join(""));
	return de([
		"<?xml version=\"1.0\" encoding=\"UTF-8\"?>",
		"<rss version=\"2.0\" xmlns:itunes=\"http://www.itunes.com/dtds/podcast-1.0.dtd\" xmlns:podcast=\"https://podcastindex.org/namespace/1.0\" xmlns:atom=\"http://www.w3.org/2005/Atom\">",
		"<channel>",
		`<atom:link href="${H(n.feedUrl)}" rel="self" type="application/rss+xml"/>`,
		U("title", e.title),
		U("link", e.link ?? n.pageUrl()),
		U("language", e.language),
		U("description", e.description),
		U("itunes:author", e.author),
		`<itunes:image href="${H(e.image)}"/>`,
		`<image>${U("url", e.image)}${U("title", e.title)}${U("link", e.link ?? n.pageUrl())}</image>`,
		i,
		U("itunes:explicit", e.explicit ? "true" : "false"),
		U("itunes:type", e.type ?? "episodic"),
		a,
		U("copyright", e.copyright),
		U("podcast:guid", e.guid),
		e.ownerEmail ? `<podcast:locked owner="${H(e.ownerEmail)}">yes</podcast:locked>` : "",
		U("generator", "Fairground"),
		U("lastBuildDate", r(n.generatedAt ?? s())),
		...o,
		"</channel>",
		"</rss>"
	].join("\n"));
}
var pe = (e) => a(o(new TextEncoder().encode(e)));
function me(t, n, r, a = "", o = Math.floor(Date.now() / 1e3)) {
	if (!t?.startsWith("Nostr ")) return { error: "missing Nostr authorization" };
	let s;
	try {
		s = JSON.parse(new TextDecoder().decode(i.decode(t.slice(6).trim())));
	} catch {
		return { error: "malformed authorization" };
	}
	let c = (e) => s.tags?.find((t) => t[0] === e)?.[1];
	return s.kind !== 27235 || !e(s) ? { error: "authorization is not a valid signed request" } : Math.abs(o - s.created_at) > 60 ? { error: "authorization has expired" } : c("u") !== n || c("method") !== r.toUpperCase() ? { error: "authorization is for another request" } : a && c("payload") !== pe(a) ? { error: "authorization doesn’t match the request body" } : { pubkey: s.pubkey };
}
// src/network.ts
var he = 2604, ge = (e) => e.kind === r.pqBinding && n(e, "alg") === "ml-dsa-65" && n(e, "key")?.length === he;
function W(e) {
	return new Set(e.filter(ge).map((e) => e.pubkey));
}
// src/ramp.ts
var G = {
	sandbox: "https://api-sb.meld.io",
	production: "https://api.meld.io"
}, K = /^[A-Za-z0-9_-]{6,128}$/, _e = (e) => `fairground-${e}-`, q = (e) => e && typeof e == "object" && !Array.isArray(e) ? e : {}, J = (e) => typeof e == "string" ? e : "";
function ve(e) {
	if (!G[e.environment]) throw Error("invalid Meld environment");
	let t = [
		e.sellProvider,
		e.usdcCurrencyCode,
		e.sellPaymentMethod
	], n = t.every((e) => e !== void 0);
	if (!n && t.some((e) => e !== void 0)) throw Error("configure all of the cash-out supplier, payment method and USDC currency ID, or none");
	for (let r of [
		e.buyProvider,
		e.algoCurrencyCode,
		...n ? t : []
	]) if (!/^[A-Z0-9_:-]+$/.test(r)) throw Error("configure the approved Meld suppliers, payment method and Algorand currency IDs");
	if (e.algoCurrencyCode === e.usdcCurrencyCode) throw Error("ALGO and Algorand USDC need distinct Meld currency IDs");
	let r = e.fetch ?? ((...e) => fetch(...e)), i = e.checkoutOrigins ?? ["https://meldcrypto.com"], a = /* @__PURE__ */ new Map();
	async function o(t, n) {
		let i = await r(G[e.environment] + t, {
			method: n === void 0 ? "GET" : "POST",
			headers: {
				Authorization: `BASIC ${e.apiKey}`,
				"Meld-Version": "2026-02-03",
				Accept: "application/json",
				...n === void 0 ? {} : { "Content-Type": "application/json" }
			},
			...n === void 0 ? {} : { body: JSON.stringify(n) },
			redirect: "error",
			signal: AbortSignal.timeout(2e4)
		});
		if (!i.ok) {
			let e = q(await i.json().catch(() => ({}))), t = /^[A-Z0-9_]{1,100}$/.test(J(e.code)) ? `: ${e.code}` : "", n = /^[A-Za-z0-9_-]{1,100}$/.test(J(e.requestId)) ? ` (reference ${e.requestId})` : "";
			throw Error(`Meld could not complete this request (${i.status}${t})${n}`);
		}
		return q(await i.json());
	}
	async function s(e, t, n, r) {
		let i = e.side === "BUY" ? "CRYPTO_ONRAMP" : "CRYPTO_OFFRAMP", s = new URLSearchParams({
			category: i,
			country: e.countryCode,
			type: "CRYPTO",
			partner: r
		}), c = `${s}:${n}`;
		if ((a.get(c) ?? 0) > Date.now()) return;
		let l = await o(`/network-partner/supported/currencies?${s}`), u = (Array.isArray(l.currencies) ? l.currencies : []).map(q).filter((e) => e.currencyCode === n);
		if (!u.length || u.some((e) => !["ALGO", "ALGORAND"].includes(J(e.chainCode).toUpperCase()) || (t === "USDC" ? String(e.contract) !== "31566704" : !!e.contract))) throw Error("Meld currency metadata does not uniquely identify the requested native Algorand asset");
		a.set(c, Date.now() + 3e5);
	}
	return {
		async session(t) {
			if (!u(t.walletAddress) || !Number.isFinite(t.amount) || t.amount <= 0 || t.amount > 1e6 || !/^[A-Z]{2}$/.test(t.countryCode)) throw Error("invalid checkout request");
			try {
				if (d(String(t.amount)) <= 0n) throw Error();
			} catch {
				throw Error("invalid checkout amount");
			}
			let r = t.side === "BUY";
			if (!r && !n) throw Error("cashing out isn’t set up yet");
			if (!r && t.asset !== void 0 && t.asset !== "USDC") throw Error("cash out USDC on Algorand only");
			if (t.receive !== void 0 && (!r || !Number.isFinite(t.receive) || t.receive <= 0 || t.receive > 1e9)) throw Error("invalid checkout request");
			let a = r ? e.algoCurrencyCode : e.usdcCurrencyCode, c = r ? e.buyProvider : e.sellProvider;
			await s(t, r ? "ALGO" : "USDC", a, c);
			let l = r ? "CREDIT_DEBIT_CARD" : e.sellPaymentMethod, f = {
				sourceCurrencyCode: r ? "USD" : a,
				destinationCurrencyCode: r ? a : "USD"
			}, p = async (e) => {
				let n = await o("/payments/crypto/quote", {
					...f,
					countryCode: t.countryCode,
					...t.subdivision ? { subdivision: t.subdivision } : {},
					sourceAmount: e,
					paymentMethodType: l,
					walletAddress: t.walletAddress,
					externalCustomerId: t.customer,
					serviceProviders: [c]
				}), i = (Array.isArray(n.quotes) ? n.quotes : []).map(q).find((e) => e.serviceProvider === c && e.transactionType === (r ? "CRYPTO_PURCHASE" : "CRYPTO_SELL") && e.sourceCurrencyCode === f.sourceCurrencyCode && e.destinationCurrencyCode === f.destinationCurrencyCode && e.paymentMethodType === l && Number(e.destinationAmount) > 0);
				if (!i) throw Error("No eligible Meld quote for this amount, location and Algorand asset. Try a different amount or contact support.");
				return i;
			}, m = t.amount, h = await p(m);
			for (let e = 0; t.receive !== void 0 && Number(h.destinationAmount) < t.receive; e++) {
				let n = Math.max(0, Number(h.totalFee) || 0), r = (m - n) / Number(h.destinationAmount), i = t.receive * r, a = Math.ceil((i + n) * 1.005 * 100) / 100;
				if (e === 3 || !(r > 0) || !Number.isFinite(a)) throw Error("Meld couldn’t quote a card amount that covers this payment. Try again in a moment.");
				if (a > i * 2 + 10) throw Error("Card fees would be more than this payment. Pay a larger amount, or pay another way.");
				m = Math.max(a, m + .01), h = await p(m);
			}
			let g = _e(t.customer) + crypto.randomUUID(), _ = await o("/crypto/session/widget", {
				sessionType: t.side,
				externalCustomerId: t.customer,
				externalSessionId: g,
				sessionData: {
					...f,
					countryCode: t.countryCode,
					sourceAmount: String(m),
					paymentMethodType: l,
					serviceProvider: c,
					walletAddress: t.walletAddress,
					clientIpAddress: t.userIp,
					redirectUrl: t.redirectURL,
					lockFields: [
						"walletAddress",
						"sourceCurrencyCode",
						"destinationCurrencyCode",
						"sourceAmount",
						"paymentMethodType"
					],
					...r ? {} : { redirectFlow: !0 }
				}
			}), v = new URL(J(_.widgetUrl));
			if (v.protocol !== "https:" || v.username || v.password || !i.includes(v.origin)) throw Error("Meld returned an unexpected checkout origin");
			if (!K.test(J(_.id)) || _.externalSessionId !== g || _.externalCustomerId !== t.customer) throw Error("Meld returned a different checkout session");
			return {
				id: J(_.id),
				externalSessionId: g,
				url: v.href,
				environment: e.environment,
				amount: m
			};
		},
		async order(t) {
			if (!K.test(t)) throw Error("not a Meld session id");
			let r = q((await o(`/payments/transactions/sessions/${encodeURIComponent(t)}`)).transaction), i = q(r.cryptoDetails);
			if (!J(r.id) || r.sessionId !== t) throw Error("Meld returned a different transaction session");
			let a = r.transactionType === "CRYPTO_SELL" ? "SELL" : r.transactionType === "CRYPTO_PURCHASE" ? "BUY" : "UNKNOWN", s = a === "SELL" ? r.sourceCurrencyCode : r.destinationCurrencyCode;
			return {
				id: J(r.id),
				sessionId: t,
				externalSessionId: J(r.externalSessionId),
				status: J(r.status),
				side: a,
				cryptoCurrency: n && s === e.usdcCurrencyCode ? "USDC" : s === e.algoCurrencyCode ? "ALGO" : J(s),
				network: n && s === e.usdcCurrencyCode || s === e.algoCurrencyCode ? "algorand" : "",
				cryptoAmount: String((a === "SELL" ? r.sourceAmount : r.destinationAmount) ?? ""),
				fiatAmount: Number(a === "SELL" ? r.destinationAmount : r.sourceAmount),
				fiatCurrency: J(a === "SELL" ? r.destinationCurrencyCode : r.sourceCurrencyCode),
				walletAddress: J(i.destinationWalletAddress),
				sourceWalletAddress: J(i.sourceWalletAddress),
				customer: J(r.externalCustomerId),
				provider: J(r.serviceProvider),
				environment: e.environment
			};
		},
		sellProvider: e.sellProvider,
		canSell: n
	};
}
function ye(e, t) {
	if (e.side !== "SELL") return "that isn’t a cash-out order";
	if (e.customer !== t || !e.externalSessionId.startsWith(_e(t))) return "that order belongs to someone else or has no verified owner";
	if (e.cryptoCurrency !== "USDC" || e.network !== "algorand" || e.fiatCurrency !== "USD") return "that order isn’t for USDC on Algorand to USD";
	if (e.status !== "PENDING") return `that order isn’t waiting for payment (${e.status.toLowerCase().replace(/_/g, " ")})`;
	if (!u(e.walletAddress) || !u(e.sourceWalletAddress) || e.walletAddress === e.sourceWalletAddress) return "that order has no valid provider deposit address";
	try {
		if (d(e.cryptoAmount) <= 0n) return "that order has no valid crypto amount";
	} catch {
		return "that order has no valid crypto amount";
	}
	if (!Number.isFinite(e.fiatAmount) || e.fiatAmount <= 0) return "that order has no fiat payout";
}
// src/safety.ts
var be = (e) => [
	e.content,
	...e.tags.filter((e) => [
		"title",
		"summary",
		"description",
		"alt"
	].includes(e[0])).map((e) => e[1] ?? ""),
	...e.tags.filter((e) => e[0] === "imeta").flatMap((e) => e.filter((e) => e.startsWith("alt ")).map((e) => e.slice(4)))
].join(" ").trim(), Y = (e) => `${be(e)} ${e.tags.filter((e) => e[0] === "t").map((e) => `#${e[1]}`).join(" ")}`.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, ""), xe = /\b(teen(s|age|ager|agers)?|young(er)?|underage|minors?|child(ren)?|kids?|kiddies|pre-?teens?|infants?|babies|toddlers?|lolita|schoolgirls?|schoolboys?|schoolthot|pyt|(1[0-7]|[1-9]) ?(yo|y\/o|years? old))\b/, Se = /\b(sex|sexy|nudes?|naked|porn\w*|xxx|nsfw|horny|blowjobs?|cum|dicks?|cocks?|pussy|tits?|boobs?|nipples?|lewd|rape\w*|cnc\w*|fetish\w*|onlyfans|explicit|erotic\w*|incest|bestiality|snapleak|nolimit|taboo|momson)\b/, Ce = /\b(pthc|child ?porn\w*|csam|jailbait|loli|shota)\b/, we = /(t\.me\/|telegram|dm me|\bcontents?\b|\bleaks?\b)/, Te = /\b(porn\w*|xxx|nsfw|nudes?|naked|horny|blowjobs?|onlyfans|lewd|erotic\w*|cum|dicks?|cocks?|pussy|tits|boobs|nipples?|fetish\w*)\b/, Ee = /\b(bestiality|zoophil\w*)\b/, De = /\b(revenge ?porn|hidden ?cams?|spy ?cams?|upskirts?|creepshots?|leaked ?nudes|deepfake ?(porn|nudes?))\b/, Oe = /\b(fag(got)?s?|homos|n[i1y]gg(a|as|er|ers|ah)|kikes?|retards?|trann(y|ies)|chinks?|spics?|wetbacks?|kys)\b|you('| ha)ve been warned|i('| wi)ll kill you|kill yourself/;
function ke(e) {
	let t = Y(e);
	return !!(Ce.test(t) || xe.test(t) && Se.test(t) || /\b(cp|pedo\w*)\b/.test(t) && (Se.test(t) || xe.test(t) || we.test(t)));
}
function Ae(e) {
	if (ke(e)) return !0;
	let t = Y(e);
	return Ee.test(t) || De.test(t);
}
var je = (e) => new Set([...e.content.matchAll(/#[\p{L}\p{N}_]+/gu)].map((e) => e[0].toLowerCase()).concat(e.tags.filter((e) => e[0] === "t").map((e) => `#${e[1]}`))).size;
function Me(e) {
	let t = e.trim();
	if (!/^[{[]/.test(t)) return !1;
	try {
		return JSON.parse(t), !0;
	} catch {
		return !1;
	}
}
function X(e, t) {
	if (Ae(e)) return { block: !0 };
	let n = Y(e);
	return e.tags.some((e) => e[0] === "content-warning") || Te.test(n) ? {
		block: !1,
		hide: "sexual"
	} : Oe.test(n) ? {
		block: !1,
		hide: "hate"
	} : je(e) > 10 ? {
		block: !1,
		hide: "spam"
	} : Me(e.content) || be(e).length < 2 ? {
		block: !1,
		hide: "junk"
	} : t?.bot ? {
		block: !1,
		hide: "bot"
	} : { block: !1 };
}
// src/gateway.ts
var Ne = () => import("./ads-S5i8ocB_.js"), Pe = () => import("./pq-Dea4j2eJ.js").then((e) => e.t);
async function Z(t, n, r = WebSocket, i = 4e3) {
	let a = /* @__PURE__ */ new Map();
	return await Promise.all(t.map((t) => new Promise((o) => {
		let s, c = Math.random().toString(36).slice(2, 10), l = () => {
			clearTimeout(u);
			try {
				s.close();
			} catch {}
			o();
		}, u = setTimeout(l, i);
		try {
			s = new r(t);
		} catch {
			clearTimeout(u), o();
			return;
		}
		s.onopen = () => s.send(JSON.stringify([
			"REQ",
			c,
			n
		])), s.onerror = l, s.onclose = l, s.onmessage = (t) => {
			let n;
			try {
				n = JSON.parse(String(t.data));
			} catch {
				return;
			}
			Array.isArray(n) && n[1] === c && (n[0] === "EOSE" || n[0] === "CLOSED" ? l() : n[0] === "EVENT" && !a.has(n[2]?.id) && e(n[2]) && a.set(n[2].id, n[2]));
		};
	}))), [...a.values()];
}
var Q = {
	episodeBytes: 5e8,
	readBytes: 1e7,
	reads: 12,
	discardBytes: 1e7,
	redirects: 3,
	dailyBytesPerCreator: 1e10
};
function Fe(e) {
	let [t, n] = e;
	return !(t === 0 || t === 10 || t === 127 || t >= 224 || t === 100 && n >= 64 && n < 128 || t === 169 && n === 254 || t === 172 && n >= 16 && n < 32 || t === 192 && n === 168 || t === 192 && n === 0 && e[2] === 0 || t === 198 && (n === 18 || n === 19));
}
function $(e) {
	let t;
	try {
		t = new URL(e);
	} catch {
		return !1;
	}
	if (t.protocol !== "https:" || t.port || t.username || t.password) return !1;
	let n = t.hostname.toLowerCase().replace(/\.$/, "");
	if (n.startsWith("[")) {
		let e = parseInt(n.slice(1).split(":")[0] || "0", 16);
		return e >= 8192 && e < 16384 && !/^\[(2001:db8|2002):/.test(n);
	}
	let r = /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/.exec(n);
	return r ? Fe(r.slice(1).map(Number)) : n.includes(".") && !/(^|\.)(localhost|local|localdomain|internal|intranet|lan|home|corp|home\.arpa)$/.test(n);
}
async function Ie(e, t, n) {
	for (let r = 0;; r++) {
		if (!$(e)) throw Error("upstream is not a public HTTPS address");
		let i = await n(e, {
			...t,
			redirect: "manual"
		});
		if (i.status < 300 || i.status > 399) return i;
		await i.body?.cancel().catch(() => void 0);
		let a = i.headers.get("Location");
		if (!a || r >= Q.redirects) throw Error("upstream redirects too many times");
		e = new URL(a, e).toString();
	}
}
function Le(e, t) {
	let n = e.mp3, r = e.audio.url;
	if (!n || !$(r) || n.audioEnd > Q.episodeBytes || e.audio.size && n.audioEnd > e.audio.size) return;
	let i = [], a = 0, o = (e) => e.audioStart >= 0 && e.audioStart <= Q.discardBytes && e.audioEnd - e.audioStart <= Q.readBytes, s = (e) => e.ads.map((e) => e.spot.mp3 && ae(e.spot.mp3, n) && o(e.spot.mp3) && $(e.spot.url) ? {
		url: e.spot.url,
		start: e.spot.mp3.audioStart,
		end: e.spot.mp3.audioEnd
	} : void 0).filter((e) => !!e).slice(0, Q.reads - a), c = (e) => {
		i.push(...e), a += e.length;
	};
	n.id3End > 0 && i.push({
		url: r,
		start: 0,
		end: n.id3End
	});
	for (let e of t.filter((e) => e.slot === "pre")) c(s(e));
	let l = n.audioStart;
	for (let e of t.filter((e) => e.slot === "mid").sort((e, t) => e.at - t.at)) {
		if (e.byteOffset === void 0 || e.byteOffset <= l || e.byteOffset >= n.audioEnd) continue;
		let t = s(e);
		t.length && (i.push({
			url: r,
			start: l,
			end: e.byteOffset
		}), c(t), l = e.byteOffset);
	}
	i.push({
		url: r,
		start: l,
		end: n.audioEnd
	});
	for (let e of t.filter((e) => e.slot === "post")) c(s(e));
	return a ? i : void 0;
}
function Re(e, t) {
	let n = /^bytes=(\d*)-(\d*)$/.exec((e ?? "").split(",")[0].trim());
	if (!n || !n[1] && !n[2]) return;
	let r, i;
	return n[1] ? (r = Number(n[1]), i = n[2] ? Math.min(Number(n[2]), t - 1) : t - 1) : (r = Math.max(0, t - Number(n[2])), i = t - 1), r > i || r >= t ? "unsatisfiable" : [r, i];
}
function ze(e, t, n, r) {
	let i = [], a = 0;
	for (let r of e) {
		let e = r.end - r.start, o = Math.max(t, a), s = Math.min(n + 1, a + e);
		o < s && i.push({
			url: r.url,
			start: r.start + (o - a),
			end: r.start + (s - a)
		}), a += e;
	}
	let o = 0, s, c = 0, l = 0;
	return new ReadableStream({
		async pull(e) {
			for (;;) {
				if (!s) {
					if (o >= i.length) return e.close();
					let t = i[o++], n = await Ie(t.url, { headers: { Range: `bytes=${t.start}-${t.end - 1}` } }, r);
					if (n.status !== 206 && n.status !== 200) return e.error(/* @__PURE__ */ Error(`upstream returned ${n.status}`));
					let a = (n.headers.get("Content-Type") ?? "").split(";")[0].trim().toLowerCase();
					if (!a.startsWith("audio/") && a !== "application/octet-stream") return await n.body?.cancel().catch(() => void 0), e.error(/* @__PURE__ */ Error(`upstream sent ${a || "no content type"}, not audio`));
					if (c = n.status === 200 ? t.start : 0, c > Q.discardBytes) return await n.body?.cancel().catch(() => void 0), e.error(/* @__PURE__ */ Error("upstream ignores Range, and the part needed starts too far into the file"));
					l = t.end - t.start, s = n.body.getReader();
				}
				let { done: t, value: n } = await s.read();
				if (t) {
					if (s = void 0, l > 0) return e.error(/* @__PURE__ */ Error("upstream file ended early"));
					continue;
				}
				let a = n;
				if (c) {
					let e = Math.min(c, a.length);
					a = a.subarray(e), c -= e;
				}
				if (a.length > l && (a = a.subarray(0, l)), l -= a.length, l === 0 && (await s.cancel().catch(() => void 0), s = void 0), a.length) return e.enqueue(a);
			}
		},
		async cancel() {
			await s?.cancel().catch(() => void 0);
		}
	});
}
function Be(e, t) {
	let n = e.getReader(), r = 0, i = !1, a = () => {
		i || t(r), i = !0;
	};
	return new ReadableStream({
		async pull(e) {
			try {
				let { done: t, value: i } = await n.read();
				if (t) return a(), e.close();
				r += i.length, e.enqueue(i);
			} catch (t) {
				a(), e.error(t);
			}
		},
		async cancel(e) {
			a(), await n.cancel(e).catch(() => void 0);
		}
	});
}
async function Ve(e) {
	let t = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(e)));
	return `"${[...new Uint8Array(t)].slice(0, 12).map((e) => e.toString(16).padStart(2, "0")).join("")}"`;
}
var He = (e) => /mpeg|mp3/.test(e) ? "mp3" : /mp4|m4a|aac/.test(e) ? "m4a" : "audio";
function Ue(e) {
	let t = e.base.replace(/\/+$/, ""), n = e.fetch ?? ((...e) => fetch(...e)), i = e.WebSocket ?? WebSocket, a = e.now ?? (() => Math.floor(Date.now() / 1e3)), o = (e.cacheSeconds ?? 120) * 1e3, s = /* @__PURE__ */ new Map(), c = {
		"Access-Control-Allow-Origin": "*",
		"Access-Control-Expose-Headers": "Content-Length, Content-Range, Accept-Ranges, ETag"
	}, l = (t) => Z(e.relays, t, i);
	async function u(e, t) {
		let n = B(e, t), [i, a, o, s] = await Promise.all([
			l({
				kinds: [r.show],
				authors: [e],
				"#d": [t]
			}),
			l({
				kinds: [54],
				authors: [e],
				"#a": [n],
				limit: 1e3
			}),
			l({
				kinds: [r.placement],
				authors: [e],
				limit: 500
			}),
			l({
				kinds: [r.pqBinding],
				authors: [e]
			})
		]);
		if (!W(s).has(e)) return;
		let c = i.map(oe).filter((e) => !!e).sort((e, t) => t.event.created_at - e.event.created_at)[0];
		if (!c || X(c.event).block) return;
		let u = ue(a.filter((e) => !X(e).block), n);
		!c.explicit && [c.event, ...u.map((e) => e.event)].some((e) => {
			let t = X(e);
			return !t.block && t.hide === "sexual";
		}) && (c.explicit = !0);
		let d = o.length ? o.map((await Ne()).parsePlacement).filter((e) => !!e) : [], [f, p, m] = d.length ? await Promise.all([
			l({ ids: [...new Set(d.map((e) => e.acceptanceId))] }),
			l({
				kinds: [r.approval],
				"#e": d.map((e) => e.event.id)
			}),
			l({
				kinds: [r.pqBinding],
				authors: [...new Set(d.map((e) => e.advertiser))]
			})
		]) : [
			[],
			[],
			[]
		];
		return {
			show: c,
			episodes: u,
			placements: d,
			acceptances: f,
			approvals: p,
			bindings: [...m, ...s]
		};
	}
	function d(e, t) {
		let n = `${e}:${t}`, r = s.get(n);
		if (r && Date.now() - r.at < o) return r.data;
		let i = u(e, t).catch(() => void 0);
		return s.set(n, {
			at: Date.now(),
			data: i
		}), s.size > 500 && s.delete(s.keys().next().value), i;
	}
	let f = e.dailyStitchBytes ?? Q.dailyBytesPerCreator, p = /* @__PURE__ */ new Map();
	function m(e, t) {
		let n = Math.floor(a() / 86400), r = p.get(e)?.day === n ? p.get(e).bytes : 0;
		return r + t > f ? !1 : (p.set(e, {
			day: n,
			bytes: r + t
		}), p.size > 1e4 && p.delete(p.keys().next().value), !0);
	}
	function h(e, t) {
		let n = p.get(e);
		n?.day === Math.floor(a() / 86400) && (n.bytes = Math.max(0, n.bytes - t));
	}
	let g, _ = (e) => new Response(`${e} not found\n`, {
		status: 404,
		headers: {
			...c,
			"Content-Type": "text/plain"
		}
	}), v = e.ramp && ve({
		fetch: n,
		...e.ramp
	}), y = (e, t = 200) => Response.json(e, {
		status: t,
		headers: {
			...c,
			"Cache-Control": "no-store"
		}
	});
	async function b(t, n = "") {
		let i = me(t.headers.get("Authorization"), t.url, t.method, n);
		return "error" in i ? y({ error: i.error }, 401) : W(await l({
			kinds: [r.pqBinding],
			authors: [i.pubkey]
		})).has(i.pubkey) ? e.blocked?.includes(i.pubkey) ? y({ error: "this account can’t use this gateway" }, 403) : i.pubkey : y({ error: "not a Fairground account" }, 403);
	}
	async function x(t, n, r) {
		if (n === "/wallet/config" && t.method === "GET") return y({
			ramp: !!v,
			...e.ramp && v ? {
				provider: "meld",
				environment: e.ramp.environment,
				sell: v.canSell
			} : {}
		});
		if (n === "/ramp/session" && t.method === "POST") {
			if (!v) return y({ error: "buying and selling aren’t set up on this gateway yet" }, 503);
			let n = await t.text(), i = await b(t, n);
			if (i instanceof Response) return i;
			let a;
			try {
				a = JSON.parse(n || "{}");
			} catch {
				return y({ error: "bad request" }, 400);
			}
			if (!a || typeof a != "object" || a.asset !== void 0 && a.asset !== "ALGO" && a.asset !== "USDC" || !/^[A-Z]{2}$/.test(a.countryCode ?? "") || a.subdivision !== void 0 && !/^[A-Z]{2}-[A-Z0-9]{1,3}$/.test(a.subdivision) || a.side !== "BUY" && a.side !== "SELL" || !/^[A-Z2-7]{58}$/.test(a.walletAddress ?? "") || !/^(https:\/\/|http:\/\/localhost[:/])/.test(a.redirectURL ?? "")) return y({ error: "bad request" }, 400);
			let o;
			try {
				o = new URL(a.redirectURL);
			} catch {
				return y({ error: "bad return URL" }, 400);
			}
			let s = new URL(e.appUrl);
			if (o.origin !== s.origin || o.pathname !== s.pathname) return y({ error: "return to this app only" }, 400);
			if (!r.ip || r.ip === "0.0.0.0") return y({ error: "the gateway could not determine your IP address" }, 503);
			if (typeof a.amount != "number" || !Number.isFinite(a.amount) || a.amount <= 0 || a.amount > 1e6) return y({ error: "enter a valid amount" }, 400);
			if (a.receive !== void 0 && (a.side !== "BUY" || typeof a.receive != "number" || !Number.isFinite(a.receive) || a.receive <= 0 || a.receive > 1e9)) return y({ error: "bad request" }, 400);
			if (a.side === "SELL" && !v.canSell) return y({ error: "cashing out isn’t set up on this gateway yet" }, 503);
			let c = a.amount;
			try {
				let e = await v.session({
					side: a.side,
					walletAddress: a.walletAddress,
					customer: i,
					redirectURL: a.redirectURL,
					userIp: r.ip,
					asset: a.side === "BUY" ? "ALGO" : "USDC",
					amount: c,
					countryCode: a.countryCode,
					subdivision: a.subdivision,
					receive: a.receive
				});
				return y(e);
			} catch (e) {
				return y({ error: e.message }, 502);
			}
		}
		let i = /^\/ramp\/order\/([A-Za-z0-9_-]{6,128})$/.exec(n);
		if (i && t.method === "GET") {
			if (!v) return y({ error: "buying and selling aren’t set up on this gateway yet" }, 503);
			let e = await b(t);
			if (e instanceof Response) return e;
			try {
				let t = await v.order(i[1]);
				return t.customer === e ? t.side === "SELL" && t.provider !== v.sellProvider ? y({ error: "cash-out supplier changed" }, 409) : y({
					order: t,
					problem: t.side === "SELL" ? ye(t, e) ?? null : null
				}) : y({ error: "that order belongs to someone else" }, 403);
			} catch (e) {
				return y({ error: e.message }, 502);
			}
		}
	}
	return async function(o, s = {}) {
		let l = new URL(o.url), u = l.pathname.startsWith(t) ? l.pathname.slice(t.length) : l.pathname;
		if (u.startsWith("/wallet/") || u.startsWith("/ramp/")) {
			let t = e.walletOrigins ?? [new URL(e.appUrl).origin], n = o.headers.get("Origin");
			if (n && !t.includes(n)) return Response.json({ error: "origin not allowed" }, {
				status: 403,
				headers: {
					"Cache-Control": "no-store",
					Vary: "Origin"
				}
			});
			let r = o.method === "OPTIONS" ? new Response(null, {
				status: 204,
				headers: {
					"Access-Control-Allow-Headers": "Authorization, Content-Type",
					"Access-Control-Allow-Methods": "GET, POST"
				}
			}) : await x(o, u, s) ?? _("page");
			return r.headers.set("Access-Control-Allow-Origin", n ?? t[0]), r.headers.set("Vary", "Origin"), r.headers.set("Cache-Control", "no-store"), r;
		}
		if (o.method === "OPTIONS") return new Response(null, {
			status: 204,
			headers: {
				...c,
				"Access-Control-Allow-Headers": "Range, Authorization, Content-Type",
				"Access-Control-Allow-Methods": "GET, HEAD, POST"
			}
		});
		if (o.method !== "GET" && o.method !== "HEAD") return new Response("method not allowed\n", {
			status: 405,
			headers: c
		});
		if (u === "/health") {
			(!g || Date.now() - g.at >= 3e4) && (g = {
				at: Date.now(),
				relays: Promise.all(e.relays.map(async (e) => {
					let t = Date.now();
					return {
						relay: e,
						ok: (await Z([e], {
							kinds: [r.pqBinding],
							limit: 1
						}, i, 3e3)).length > 0,
						ms: Date.now() - t
					};
				}))
			});
			let t = await g.relays;
			return Response.json({
				gateway: "fairground",
				relays: t
			}, {
				status: t.some((e) => e.ok) ? 200 : 503,
				headers: {
					...c,
					"Cache-Control": "no-store"
				}
			});
		}
		let f = /^\/podcast\/(npub1[02-9ac-hj-np-z]+)\/([A-Za-z0-9_-]{1,64})(?:\.xml|\/([^/]{1,200})\.(mp3|m4a|audio))$/.exec(u);
		if (!f) return _("page");
		let p;
		try {
			let e = ne(f[1]);
			if (e.type !== "npub") return _("show");
			p = e.data;
		} catch {
			return _("show");
		}
		let v = f[2];
		if (e.blocked?.includes(p)) return _("show");
		let y = await d(p, v);
		if (!y) return _("show");
		let b = `${`${l.protocol}//${l.host}`}${t}/podcast/${z(p)}/${v}`;
		if (!f[3]) {
			let t = fe(y.show, y.episodes, {
				feedUrl: `${b}.xml`,
				enclosureUrl: (e) => `${b}/${encodeURIComponent(e.guid)}.${He(e.audio.type)}`,
				pageUrl: (t) => t ? `${e.appUrl}#/media/${t.event.id}` : `${e.appUrl}#/show/${z(p)}/${v}`,
				generatedAt: a()
			});
			return new Response(o.method === "HEAD" ? null : t, { headers: {
				...c,
				"Content-Type": "application/rss+xml; charset=utf-8",
				"Cache-Control": "public, max-age=300",
				...e.feedHeaders
			} });
		}
		let S;
		try {
			S = decodeURIComponent(f[3]);
		} catch {
			return _("episode");
		}
		let C = y.episodes.find((e) => e.guid === S);
		if (!C) return _("episode");
		let w = y.placements.length ? (await Ne()).breaksFor({
			creator: p,
			kind: "audio",
			show: y.show.address,
			duration: C.audio.duration,
			marks: C.breaks ?? []
		}, y.placements, {
			now: a(),
			acceptances: y.acceptances,
			approvals: y.approvals,
			pqKeyOf: (await Pe()).keyLookup(y.bindings)
		}) : [], T = Le(C, w), E = (e = "public, max-age=300") => new Response(null, {
			status: 302,
			headers: {
				...c,
				Location: C.audio.url,
				"Cache-Control": e
			}
		});
		if (!T) return E();
		let D = T.reduce((e, t) => e + t.end - t.start, 0), O = await Ve(T), k = {
			...c,
			"Content-Type": "audio/mpeg",
			"Accept-Ranges": "bytes",
			ETag: O,
			"Cache-Control": "private, max-age=0",
			"X-Fairground-Ads": String(w.reduce((e, t) => e + t.ads.length, 0))
		}, A = o.headers.get("If-Range"), j = A && A !== O ? void 0 : Re(o.headers.get("Range"), D);
		if (j === "unsatisfiable") return new Response(null, {
			status: 416,
			headers: {
				...k,
				"Content-Range": `bytes */${D}`
			}
		});
		let [M, N] = j ?? [0, D - 1], P = j ? 206 : 200;
		if (j && (k["Content-Range"] = `bytes ${M}-${N}/${D}`), k["Content-Length"] = String(N - M + 1), o.method === "HEAD") return new Response(null, {
			status: P,
			headers: k
		});
		let F = N - M + 1;
		return m(p, F) ? new Response(Be(ze(T, M, N, n), (e) => h(p, F - e)), {
			status: P,
			headers: k
		}) : E("no-store");
	};
}
// src/defaults.ts
var We = [
	"wss://relay.damus.io",
	"wss://nos.lol",
	"wss://relay.primal.net",
	"wss://offchain.pub"
];
export { We as DEFAULT_RELAYS, Ue as createGateway, Z as queryRelays };
