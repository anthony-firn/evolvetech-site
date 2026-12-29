import { _ as e, d as t, f as n, g as r, i, l as a, m as o, n as s, r as c, u as l } from "./pq-Dea4j2eJ.js";
import { i as u, r as d, t as f } from "./pricing-Dk-wzCdh.js";
// src/rails/index.ts
var p = { [d]: u }, m = (e) => /(^|\s)#ad\b/i.test(e);
function h(e) {
	if (e.kind !== o.offer) return;
	let [, r = "", i, a, s = ""] = t(e, "price") ?? [], c = n(e, "d"), l = n(e, "title"), u = n(e, "rail"), d = Number(n(e, "deadline"));
	if (c && l && u && a && i === "USD" && f(s) && /^[1-9]\d*$/.test(r) && Number.isSafeInteger(d)) return {
		event: e,
		advertiser: e.pubkey,
		slug: c,
		title: l,
		brief: e.content,
		price: {
			amount: BigInt(r),
			currency: i,
			index: a,
			basePeriod: s
		},
		rail: u,
		deadline: d,
		creator: n(e, "p"),
		terms: g(e)
	};
}
function g(e) {
	let r = n(e, "format");
	if (r !== "host-read" && r !== "post") return;
	let i = (t) => e.tags.filter((e) => e[0] === t && e[1]).map((e) => e[1]), [, a, o] = t(e, "flight") ?? [];
	return {
		format: r,
		media: i("media").filter((e) => e === "audio" || e === "video"),
		slots: i("slot").filter((e) => C.includes(e)),
		flight: a && o && Number(o) > Number(a) ? {
			start: Number(a),
			end: Number(o)
		} : void 0,
		points: i("point"),
		avoid: i("avoid"),
		url: n(e, "r"),
		code: n(e, "code"),
		approval: n(e, "approval") === "read",
		campaign: n(e, "a")
	};
}
function _(e) {
	try {
		let t = JSON.parse(e.content);
		return t?.id === a(e, "offer") ? t : void 0;
	} catch {
		return;
	}
}
var v = (e, t, n) => {
	let r = n(t);
	return e.pubkey === t && r !== void 0 && c(e, r);
};
function y(e, r, i, s) {
	let [, c, l = ""] = t(e, "payto") ?? [];
	if (e.kind !== o.acceptance) return "acceptance has the wrong kind";
	if (!v(e, e.pubkey, s)) return "acceptance lacks the creator’s post-quantum signature";
	if (a(e, "offer") !== r.event.id) return "acceptance is for a different version of the offer";
	if (n(e, "p") !== r.advertiser) return "acceptance names a different advertiser";
	if (e.pubkey === r.advertiser) return "advertisers can’t sponsor themselves";
	if (r.creator && e.pubkey !== r.creator) return "offer was made to a different creator";
	if (c !== r.rail || !i.isAddress(l)) return "acceptance has no valid payment address";
	if (e.created_at > r.deadline) return "accepted after the deadline";
}
function b(t, n, r, s) {
	if (t.kind !== o.note || !e(t)) return "sponsored post is not a validly signed note";
	if (t.pubkey !== n.pubkey) return "sponsored post is by someone other than the creator";
	if (t.tags.some((e) => e[0] === "pq")) {
		let e = s(t.pubkey);
		if (!e || !i(t, e)) return "sponsored post has an invalid post-quantum signature";
	}
	if (a(t, "sponsorship") !== n.id) return "sponsored post doesn’t reference the acceptance";
	if (!t.tags.some((e) => e[0] === "t" && e[1]?.toLowerCase() === "ad") || !m(t.content)) return "sponsored post isn’t disclosed as an ad";
	if (t.created_at < n.created_at || t.created_at > r.deadline) return "posted outside the agreed window";
}
function x(e, r, i, s, c) {
	let [, l, u] = t(e, "tx") ?? [];
	if (e.kind !== o.payment) return "receipt has the wrong kind";
	if (!v(e, s.advertiser, c)) return "receipt lacks the advertiser’s post-quantum signature";
	if (a(e, "acceptance") !== r.id || a(e, "delivery") !== i.id) return "receipt is for a different deal";
	if (l !== s.rail || !u) return "receipt doesn’t name a transfer on the agreed rail";
	if (!/^\d+$/.test(n(e, "amount") ?? "") || !f(n(e, "period") ?? "")) return "receipt is missing its amount or index period";
}
function S(e, { pqKeyOf: t, rails: n = p }) {
	let r = h(e.offer);
	if (!r) return {
		stage: "invalid",
		problems: ["offer is malformed"]
	};
	let i = (e, t) => ({
		stage: e,
		offer: r,
		problems: t ? [t] : []
	});
	if (!v(e.offer, r.advertiser, t)) return i("invalid", "offer lacks the advertiser’s post-quantum signature");
	let a = n[r.rail];
	if (!a) return i("invalid", `offer uses an unsupported payment rail: ${r.rail}`);
	let { acceptance: o, delivery: s, payment: c } = e;
	if (!o) return i("offered");
	let l = y(o, r, a, t);
	if (l) return i("offered", l);
	if (!s) return i("accepted");
	let u = r.terms?.format === "host-read" ? z(s, o, r, t) : b(s, o, r, t);
	if (u) return i("accepted", u);
	if (!c) return i("delivered");
	let d = x(c, o, s, r, t);
	return d ? i("delivered", d) : i("receipted");
}
// src/ads.ts
var C = [
	"pre",
	"mid",
	"post"
], w = {
	adult: "Adult and explicit content",
	violence: "Violence, weapons and crime",
	drugs: "Drugs, alcohol and tobacco",
	politics: "Politics and elections",
	religion: "Religion",
	tragedy: "Death, injury and tragedy",
	profanity: "Strong language",
	gambling: "Gambling"
}, T = {
	low: 15,
	typical: 25,
	high: 50
}, E = (e, t) => `${o.campaign}:${e}:${t}`;
function D(e, t) {
	if (t.end <= t.start) throw Error("a campaign must end after it starts");
	let n = [
		["d", t.slug],
		["title", t.name],
		["objective", t.objective],
		["product", t.product],
		[
			"flight",
			String(t.start),
			String(t.end)
		],
		["budget", t.budget.toString()],
		["cpm", t.cpm.toString()],
		...t.formats.map((e) => ["format", e]),
		...t.media.map((e) => ["media", e]),
		...t.slots.map((e) => ["slot", e]),
		...t.points.map((e) => ["point", e]),
		...t.avoid.map((e) => ["avoid", e]),
		...t.topics.map((e) => ["t", e.toLowerCase()]),
		...t.regions.map((e) => ["region", e]),
		...t.languages.map((e) => ["language", e]),
		...t.exclude.map((e) => ["exclude", e])
	];
	return t.offer && n.push(["offer", t.offer]), t.url && n.push(["r", t.url]), t.promo && n.push(["code", t.promo]), t.approval && n.push(["approval", "read"]), r({
		kind: o.campaign,
		created_at: t.created_at ?? l(),
		content: t.brief ?? "",
		tags: n
	}, e);
}
var O = (e, t) => e.tags.filter((e) => e[0] === t && e[1]).map((e) => e[1]), k = (e) => e && /^\d+$/.test(e) ? BigInt(e) : 0n;
function A(r) {
	let i = n(r, "d"), a = n(r, "title"), [, s, c] = t(r, "flight") ?? [], l = n(r, "objective");
	if (r.kind === o.campaign && i && a && s && c && e(r)) return {
		event: r,
		advertiser: r.pubkey,
		address: E(r.pubkey, i),
		slug: i,
		name: a,
		brief: r.content || void 0,
		objective: l === "awareness" || l === "consideration" ? l : "conversions",
		product: n(r, "product") ?? a,
		offer: n(r, "offer"),
		url: n(r, "r"),
		promo: n(r, "code"),
		points: O(r, "point"),
		avoid: O(r, "avoid"),
		formats: O(r, "format").filter((e) => e === "host-read" || e === "post"),
		media: O(r, "media").filter((e) => e === "audio" || e === "video"),
		slots: O(r, "slot").filter((e) => C.includes(e)),
		start: Number(s),
		end: Number(c),
		budget: k(n(r, "budget")),
		cpm: k(n(r, "cpm")),
		topics: O(r, "t"),
		regions: O(r, "region"),
		languages: O(r, "language"),
		exclude: O(r, "exclude"),
		approval: n(r, "approval") === "read"
	};
}
function j(e, t) {
	let n = t.normalize("NFKD").replace(/[^A-Za-z0-9]/g, "").toUpperCase().slice(0, 10) || "FG";
	return `${e.replace(/[^A-Za-z0-9]/g, "").toUpperCase()}${n}`;
}
function M(e, t, n) {
	let r = new URL(e);
	return r.searchParams.set("utm_source", "fairground"), r.searchParams.set("utm_medium", "host-read"), r.searchParams.set("utm_campaign", t), r.searchParams.set("utm_content", n.slice(0, 12)), r.toString();
}
function N(e, t, n) {
	let r = t > 0n ? Number(e * 1000n / t) : 0, i = n > 0 ? e / BigInt(n) : e, a;
	return n > 0 && n < 3 ? a = "Spread a test across at least three creators, so one show’s fit doesn’t decide the result." : r < 1e4 && (a = "This buys fewer than 10,000 listens; results may be too small to read."), {
		impressions: r,
		perCreator: i,
		warning: a
	};
}
var P = (e, t) => `${o.placement}:${e}:${t}`, F = (e) => [
	"spot",
	e.url,
	e.type,
	e.duration ? e.duration.toFixed(3) : "",
	...e.mp3 ? [
		String(e.mp3.version),
		String(e.mp3.sampleRate),
		String(e.mp3.channels),
		String(e.mp3.audioStart),
		String(e.mp3.audioEnd)
	] : []
];
function I(e) {
	let [, t, n, r, i, a, o, s, c] = e;
	if (!t?.startsWith("https://") || !/^(audio|video)\//.test(n ?? "") && !/mpegurl/i.test(n ?? "")) return;
	let l = {
		url: t,
		type: n,
		duration: Number(r) > 0 ? Number(r) : void 0
	}, u = [
		i,
		a,
		o,
		s,
		c
	].map(Number);
	return i && [
		1,
		2,
		2.5
	].includes(u[0]) && u[1] > 0 && (u[2] === 1 || u[2] === 2) && Number.isSafeInteger(u[3]) && u[3] >= 0 && Number.isSafeInteger(u[4]) && u[4] > u[3] && (l.mp3 = {
		version: u[0],
		sampleRate: u[1],
		channels: u[2],
		audioStart: u[3],
		audioEnd: u[4]
	}), l;
}
function L(e, t, i) {
	if (t.end <= t.start) throw Error("a placement must end after it starts");
	if (!t.spots.length || !t.slots.length) throw Error("a placement needs a recording and at least one slot");
	if (!/sponsor|paid|\bad\b/i.test(t.label)) throw Error("the label must disclose the sponsorship, e.g. “Sponsored by …”");
	let a = [
		["d", t.acceptance.id],
		[
			"e",
			t.acceptance.id,
			"",
			"sponsorship"
		],
		["p", n(t.acceptance, "p") ?? ""],
		[
			"flight",
			String(t.start),
			String(t.end)
		],
		["label", t.label],
		...t.slots.map((e) => ["slot", e]),
		...t.shows.map((e) => ["a", e]),
		...t.spots.map(F),
		["t", "ad"]
	];
	t.video && a.push(["scope", "video"]), t.link && a.push(["r", t.link]), t.code && a.push(["code", t.code]);
	let c = {
		kind: o.placement,
		created_at: t.created_at ?? l(),
		content: t.script ?? "",
		tags: a
	};
	return i ? s(c, e, i) : r(c, e);
}
function R(e) {
	let r = a(e, "sponsorship"), [, i, s] = t(e, "flight") ?? [], c = n(e, "label"), l = n(e, "p");
	if (e.kind !== o.placement || !r || n(e, "d") !== r || !c || !l || !i || !s) return;
	let u = e.tags.filter((e) => e[0] === "spot").map(I).filter((e) => !!e), d = O(e, "slot").filter((e) => C.includes(e));
	if (u.length && d.length) return {
		event: e,
		creator: e.pubkey,
		advertiser: l,
		acceptanceId: r,
		address: P(e.pubkey, r),
		slots: d,
		start: Number(i),
		end: Number(s),
		shows: O(e, "a"),
		video: O(e, "scope").includes("video"),
		spots: u,
		label: c,
		link: n(e, "r"),
		code: n(e, "code"),
		script: e.content || void 0
	};
}
function z(t, n, r, a) {
	let o = R(t);
	if (!o || !e(t)) return "placement is malformed or badly signed";
	if (t.tags.some((e) => e[0] === "pq")) {
		let e = a(t.pubkey);
		if (!e || !i(t, e)) return "placement has an invalid post-quantum signature";
	}
	if (o.creator !== n.pubkey) return "placement is by someone other than the creator";
	if (o.acceptanceId !== n.id) return "placement doesn’t reference the acceptance";
	if (o.advertiser !== r.advertiser) return "placement names a different advertiser";
	if (t.created_at < n.created_at || t.created_at > r.deadline) return "placed outside the agreed window";
	let s = r.terms;
	if (s?.flight && (o.start < s.flight.start - 86400 || o.end > s.flight.end + 86400)) return "placement runs outside the campaign dates";
	if (s?.slots.length && !o.slots.every((e) => s.slots.includes(e))) return "placement uses slots the offer didn’t include";
}
function B(e, t, r, i, a = "", c = l()) {
	let u = [
		[
			"e",
			r.id,
			"",
			"placement"
		],
		["a", `${o.placement}:${r.pubkey}:${n(r, "d")}`],
		["p", r.pubkey],
		["status", i]
	];
	return s({
		kind: o.approval,
		created_at: c,
		content: a,
		tags: u
	}, e, t);
}
function V(e, t, r) {
	let i = r(e.advertiser), s = t.filter((t) => t.kind === o.approval && t.pubkey === e.advertiser && a(t, "placement") === e.event.id).filter((e) => i && c(e, i)).sort((e, t) => t.created_at - e.created_at), l = s[0] && n(s[0], "status");
	return l === "approved" || l === "changes" ? l : void 0;
}
var H = 3;
function U(e, t) {
	let n = t.now ?? l();
	if (n < e.start || n >= e.end) return !1;
	let r = t.acceptances.find((t) => t.id === e.acceptanceId && t.pubkey === e.creator && t.kind === o.acceptance), i = r && _(r), a = i && h(i);
	if (!a || a.advertiser !== e.advertiser) return !1;
	let s = S({
		offer: i,
		acceptance: r,
		delivery: e.event
	}, { pqKeyOf: t.pqKeyOf });
	if (s.stage !== "delivered" || s.problems.length) return !1;
	let c = V(e, t.approvals, t.pqKeyOf);
	return c === "changes" ? !1 : !a.terms?.approval || c === "approved";
}
function W(e, t, n) {
	let r = t.filter((t) => t.creator === e.creator && U(t, n)).filter((t) => e.kind === "video" ? t.video : !t.shows.length || e.show !== void 0 && t.shows.includes(e.show)).sort((e, t) => e.start - t.start || (e.event.id < t.event.id ? -1 : 1)), i = (t) => e.kind === "video" ? t.spots.find((e) => e.type.startsWith("video/")) ?? t.spots.find((e) => e.type.startsWith("audio/")) : t.spots.find((e) => e.type.startsWith("audio/")), a = (e) => r.filter((t) => t.slots.includes(e) && i(t)).slice(0, 3).map((e) => ({
		placement: e,
		spot: i(e)
	})), o = [], s = a("pre");
	s.length && o.push({
		slot: "pre",
		at: 0,
		ads: s
	});
	let c = a("mid");
	if (c.length) for (let t of e.marks) o.push({
		slot: "mid",
		at: t.at,
		byteOffset: t.byteOffset,
		ads: c
	});
	let l = a("post");
	return l.length && o.push({
		slot: "post",
		at: e.duration ?? Infinity,
		ads: l
	}), o;
}
export { w as BRAND_SAFETY, T as CPM_GUIDE, H as MAX_ADS_PER_BREAK, C as SLOTS, V as approvalOf, W as breaksFor, E as campaignAddress, B as createApproval, D as createCampaign, L as createPlacement, U as isLive, A as parseCampaign, R as parsePlacement, P as placementAddress, z as placementProblem, N as planBudget, j as promoCodeFor, M as trackedUrl };
