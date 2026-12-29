import { a as e, c as t, o as n } from "./pq-Dea4j2eJ.js";
// src/rails/algorand.ts
var r = "algorand:usdc", i = 31566704, a = "https://mainnet-idx.4160.nodely.dev", o = (e) => t(e).slice(-4);
function s(t) {
	if (!/^[A-Z2-7]{58}$/.test(t)) return !1;
	try {
		let n = e.decode(t), r = o(n.slice(0, 32));
		return n.length === 36 && r.every((e, t) => e === n[32 + t]);
	} catch {
		return !1;
	}
}
var c = (e) => typeof e == "object" && !!e;
function l(e) {
	let t = c(e) ? e.transaction : void 0;
	if (!c(t)) throw Error("indexer response has no transaction");
	if (t["genesis-hash"] !== "wGHE2Pwdvd7S12BL5FaOP20EGYesN73ktiC1qzkkit8=") throw Error("transaction is not on Algorand mainnet");
	let r = t["asset-transfer-transaction"];
	if (t["tx-type"] !== "axfer" || !c(r)) throw Error("transaction is not an asset transfer");
	if (r["asset-id"] !== 31566704) throw Error("transaction does not transfer USDC");
	if (typeof t["confirmed-round"] != "number" || typeof t["round-time"] != "number") throw Error("transaction is not confirmed");
	if (typeof t.id != "string" || typeof t.sender != "string" || typeof r.receiver != "string" || typeof r.amount != "number") throw Error("transaction is missing its id, sender, receiver or amount");
	let i = typeof t.note == "string" ? new TextDecoder().decode(n.decode(t.note)) : "";
	return {
		id: t.id,
		sender: t.sender,
		receiver: r.receiver,
		amount: BigInt(r.amount),
		note: i,
		time: t["round-time"]
	};
}
var u = (e) => (/* @__PURE__ */ new Date(e * 1e3)).toISOString();
function d({ to: e, amount: t, memo: n }) {
	if (!s(e)) throw Error("not an Algorand address");
	let r = encodeURIComponent(n);
	return `algorand://${e}?amount=${t}&asset=${i}&xnote=${r}&note=${r}`;
}
function f(e = a, t = (...e) => fetch(...e)) {
	let o = async (n, r) => {
		let i = await t(`${e}${n}`);
		if (!i.ok) throw Error(`indexer returned ${i.status} for ${r}`);
		return i.json();
	};
	return {
		id: r,
		label: "USDC on Algorand",
		isAddress: s,
		paymentLink: d,
		async canReceive(e) {
			return s(e) ? ((await o(`/v2/accounts/${e}/assets?asset-id=31566704`, e)).assets ?? []).some((e) => e["asset-id"] === 31566704 && !e.deleted && !e["is-frozen"]) : !1;
		},
		async fetchTransfer(e) {
			if (!/^[A-Z2-7]{52}$/.test(e)) throw Error("not an Algorand transaction id");
			let t = l(await o(`/v2/transactions/${e}`, e));
			if (t.id !== e) throw Error("indexer returned a different transaction");
			return t;
		},
		async listTransfers({ address: e, role: t, notePrefix: r, from: a, to: c }) {
			if (!s(e)) throw Error("not an Algorand address");
			let d = new URLSearchParams({
				address: e,
				"address-role": t,
				"asset-id": String(i),
				"tx-type": "axfer",
				"after-time": u(a - 1),
				"before-time": u(c),
				limit: "1000"
			}), f = [];
			r && d.set("note-prefix", n.encode(new TextEncoder().encode(r)));
			for (let n = 0; n < 100; n++) {
				let n = await o(`/v2/transactions?${d}`, `transfers of ${e}`);
				for (let i of n.transactions ?? []) {
					let n = l({ transaction: i });
					(t === "receiver" ? n.receiver : n.sender) === e && n.note.startsWith(r) && n.time >= a && n.time < c && f.push(n);
				}
				if (!n["next-token"] || !n.transactions?.length) return f;
				d.set("next", n["next-token"]);
			}
			throw Error("too many transfers to list");
		}
	};
}
var p = f(), m = 1000000n, h = (e) => /^\d{4}-(0[1-9]|1[0-2])$/.test(e);
function g(e) {
	let t = /^(\d+)(?:\.(\d{1,6}))?$/.exec(e.trim());
	if (!t) throw Error(`not a dollar amount: ${e}`);
	return BigInt(t[1]) * m + BigInt((t[2] ?? "").padEnd(6, "0"));
}
export { s as a, p as i, g as n, r, h as t };
