// Offer comparator math against hand-checked 2026 figures. Run: node tools/test_offer_compare.mjs
import assert from "node:assert/strict";
import { federalTax, ficaTax, stateTax, payrollTax, NO_TAX, STATES, LIMITS } from "../public/play/offer-compare/tax.mjs";
import { evaluate, equityIncome, vestedFraction, breakEven, defaultOffer, defaultGlobals } from "../public/play/offer-compare/model.mjs";

const near = (a, b, tol = 0.005, what = "") => assert.ok(Math.abs(a - b) <= tol, `${what} ${a} vs ${b}`);

// IRS Rev. Proc. 2025-32. Single, $100,000 wages: taxable 83,900 = 10% of 12,400 + 12% of 38,000 + 22% of 33,500.
near(federalTax(100000), 1240 + 4560 + 7370, 1e-9, "single 100k");
// Joint, $200,000: taxable 167,800 = 10% of 24,800 + 12% of 76,000 + 22% of 67,000.
near(federalTax(200000, "joint"), 2480 + 9120 + 14740, 1e-9, "joint 200k");
near(federalTax(16100), 0, 1e-9, "standard deduction"); near(federalTax(10000), 0, 1e-9, "under it");
// Top of the 24% bracket (single): taxable 201,775 -> 1,240 + 4,560 + 22% of 55,300 + 24% of 96,075.
near(federalTax(201775 + 16100), 1240 + 4560 + 12166 + 23058, 1e-6, "24% top");

// SSA 2026 wage base 184,500. Single 200,000: 6.2% of 184,500 + 1.45% of 200,000; additional 0.9% starts above 200,000.
near(ficaTax(200000).total, 11439 + 2900, 1e-9, "fica 200k");
near(ficaTax(250000).total, 11439 + 3625 + 450, 1e-9, "fica 250k single");
near(ficaTax(250000, "joint").total, 11439 + 3625, 1e-9, "fica 250k joint");
// Joint, one spouse $270,000 and the other $150,000: the 0.9% applies to combined wages over $250,000 (Form 8959): 0.9% of 170,000 = 1,530.
near(ficaTax(270000, "joint").total, 11439 + 3915 + 180, 1e-9, "fica 270k joint alone");
near(ficaTax(270000, "joint", 150000).total, 11439 + 3915 + 1530, 1e-9, "fica 270k joint with spouse");
near(ficaTax(100000, "joint", 300000).total, 6200 + 1450 + 900, 1e-9, "spouse already over the threshold");
near(ficaTax(270000, "single", 150000).total, 11439 + 3915 + 630, 1e-9, "single ignores other income as wages");
// Payroll programs: CA SDI 1.3% of all wages; NJ 0.42% to 171,100 (max 325.09 + 393.53); NY PFL capped at 411.91; WA Cares 0.58% plus PFML employee share; RI 1.1% to 100,000.
near(payrollTax("CA", 180000), 2340, 1e-9, "CA SDI"); near(payrollTax("CA", 1500000), 19500, 1e-9, "CA SDI no cap");
near(payrollTax("NJ", 400000), 325.09 + 393.53, 0.01, "NJ max"); near(payrollTax("NY", 300000), 411.91, 1e-9, "NY PFL cap");
near(payrollTax("WA", 150000), 870 + 150000 * 0.0113 * 0.7143, 1e-9, "WA"); near(payrollTax("RI", 200000), 1100, 1e-9, "RI");
assert.equal(payrollTax("TX", 200000), 0);
// Federal brackets, standard deduction and wage base rise with inflation: 3% index on $100,000 (taxable 83,417; brackets x 1.03).
near(federalTax(100000, "single", 1.03), 1277.2 + 4696.8 + 6931.1, 1e-6, "indexed federal");
near(ficaTax(300000, "single", 0, 1.03).ss, 184500 * 1.03 * 0.062, 1e-9, "indexed wage base");
assert.equal(LIMITS.k401, 24500); assert.equal(LIMITS.ssWageBase, 184500);

// States. California single, $180,000: FTB 2026 Schedule X (thresholds 11,456 / 27,157 / 42,861 / 59,498 / 75,197), $5,900 standard deduction,
// taxable 174,100, minus the $158 exemption credit. The 2025 table the page used before gave 12,663.42.
near(stateTax("CA", 180000), 114.56 + 314.02 + 628.16 + 998.22 + 1255.92 + 9197.979 - 158, 0.005, "CA 180k");
near(stateTax("CA", 180000), 12350.86, 0.005, "CA 180k reviewed figure");
// California joint $1.5M: Schedule Y, $11,800 deduction, taxable 1,488,200, the 1% surcharge over $1,000,000 is not doubled; the $316 credit is fully phased out
// (AGI over $504,411 loses $6 per $2,500 per exemption: 399 steps x $6 = $2,394 > $158) -> 148,783.00.
near(stateTax("CA", 1500000, "joint"), 148783.0, 0.005, "CA joint 1.5M reviewed figure");
// California single $300K: 20 steps of $2,500 over $252,203 cut the $158 credit by $120 to $38 -> 23,630.86.
near(stateTax("CA", 300000), 23630.86, 0.005, "CA single 300k");
near(stateTax("CA", 1500000, "joint"), 229.12 + 628.04 + 1256.32 + 1996.44 + 2511.84 + 57457.632 + 15824.508 + 63997.098 + 4882, 0.01, "CA joint 1.5M");
near(stateTax("IL", 100000), (100000 - 2925) * 0.0495, 1e-9, "IL");
near(stateTax("PA", 100000), 100000 * 0.0307, 1e-9, "PA");
// New Jersey joint $600,000 (Tax Foundation 2026 joint column: 2.45% from 50,000, 8.97% from 500,000): taxable 598,000.
near(stateTax("NJ", 600000, "joint"), 280 + 525 + 490 + 350 + 3867.5 + 22295 + 8790.6, 0.005, "NJ joint 600k");
// Maryland joint $600,000: joint brackets 5% from 150,000 ... 5.75% from 300,000; taxable 586,900 (13,100 deduction and exemptions).
near(stateTax("MD", 600000, "joint"), 20 + 30 + 40 + 6982.5 + 1250 + 2625 + 4125 + 16496.75, 0.005, "MD joint 600k");
// Massachusetts $1.5M: 5% plus the 4% surtax above $1,107,750 for single and joint alike.
near(stateTax("MA", 1500000, "joint"), 1491200 * 0.05 + (1491200 - 1107750) * 0.04, 0.005, "MA joint 1.5M");
near(stateTax("MA", 1500000), 1495600 * 0.05 + (1495600 - 1107750) * 0.04, 0.005, "MA single 1.5M");
// New York (single std deduction 8,000; joint 16,050; recapture per Tax Law 601(d-1)): full flat rate once AGI is $50,000 past the trigger.
near(stateTax("NY", 180000), 172000 * 0.059, 0.005, "NY single 180k"); near(stateTax("NY", 300000), 292000 * 0.0685, 0.005, "NY single 300k");
near(stateTax("NY", 270000, "joint"), 253950 * 0.059, 0.005, "NY joint 270k");
near(stateTax("NY", 420000, "joint"), 403950 * 0.0685, 0.005, "NY joint 420k");
near(stateTax("NY", 100000), 331.5 + 140.8 + 113.3 + 3604.5 + 0.059 * (92000 - 80650), 0.005, "NY below the recapture trigger");
// Halfway through the phase-in (AGI 132,650 single, TI 124,650): schedule + (flat - schedule) / 2.
const sched = 331.5 + 140.8 + 113.3 + 3604.5 + 0.059 * (124650 - 80650);
near(stateTax("NY", 132650), sched + (124650 * 0.059 - sched) / 2, 0.005, "NY half phase-in");
for (const c of ["TX", "FL", "WA", "NV", "TN", "NH", "SD", "WY", "AK"]) assert.equal(stateTax(c, 500000), 0, c);
assert.equal(NO_TAX.length, 9); assert.equal(Object.keys(STATES).length, 51);
for (const c of Object.keys(STATES)) if (STATES[c][1]) { assert.ok(STATES[c][2], c + " has its own joint table"); assert.ok(stateTax(c, 250000, "joint") <= stateTax(c, 250000) + 1e-9 || c === "KY", c + " joint pays no more than single"); }

// Vesting and equity.
near(vestedFraction(11, 4, 12), 0); near(vestedFraction(12, 4, 12), 0.25); near(vestedFraction(30, 4, 12), 0.625); near(vestedFraction(99, 4, 12), 1);
const rsu = { ...defaultOffer(), kind: "rsu", shares: 4800, price: 10 };
near(equityIncome(rsu, 1, 48), 12000); near(equityIncome(rsu, 4, 48), 12000);
near(equityIncome(rsu, 1, 8), 0, 1e-9, "left before the cliff");
const opt = { ...defaultOffer(), kind: "options", shares: 1000, price: 10, strike: 2, chance: 50 };
near(equityIncome(opt, 1, 48), 250 * 8 * 0.5, 1e-9, "options 50% chance");
near(equityIncome({ ...opt, price: 2 }, 2, 48), 0, 1e-9, "underwater");
near(equityIncome({ ...rsu, price: 10, growth: 10 }, 1, 48), 1200 * 10 * 1.1 ** 0.5, 1e-9, "growth mid-year");

// Whole offer, Texas single, $100,000 base, nothing else, no inflation: 100,000 - 13,170 federal - 7,650 FICA.
const plain = { ...defaultOffer(), base: 100000, raise: 0, bonusPct: 0, premium: 0, contribPct: 0, matchRate: 0 };
const g0 = { ...defaultGlobals(), cpi: 0 };
near(evaluate(plain, g0).year1, 79180, 1e-6, "plain year 1"); near(evaluate(plain, g0).total, 4 * 79180, 1e-6, "plain total");
// 10% to the 401(k) with a 50% match up to 6%: taxable 73,900 -> 10,970 federal; match 3,000.
near(evaluate({ ...plain, contribPct: 10, matchRate: 50, matchCap: 6 }, g0).year1, 100000 - 10970 - 7650 + 3000, 1e-6, "401k");
// Real value: 3% inflation discounts year 1 by 1.03^0.5.
near(evaluate(plain, { ...g0, cpi: 3 }).rows[0].real, 79180 / 1.03 ** 0.5, 1e-6, "real");
// Sign-on is paid back when you leave before the clawback ends.
const sign = { ...plain, signon: 20000, clawback: 12 };
near(evaluate(sign, { ...g0, stay: 6 }).rows[0].signon, 0); near(evaluate(sign, { ...g0, stay: 12 }).rows[0].signon, 20000);
// Leaving after 6 months pays half a year of salary.
near(evaluate(plain, { ...g0, stay: 6 }).rows[0].salary, 50000); near(evaluate(plain, { ...g0, stay: 6 }).rows[1].salary, 0);
// Living in CA but working in TX: California taxes you; working in CA but living in TX: California taxes you too.
const ca = evaluate({ ...plain, live: "CA", work: "TX" }, g0), ca2 = evaluate({ ...plain, live: "TX", work: "CA" }, g0);
near(ca.rows[0].state, stateTax("CA", 100000), 1e-9); near(ca2.rows[0].state, stateTax("CA", 100000), 1e-9);
// Health premium comes out before income tax and FICA but is a real cost.
const prem = evaluate({ ...plain, premium: 500 }, g0).rows[0];
near(prem.premium, 6000); near(prem.fed, federalTax(94000), 1e-9); near(prem.fica, ficaTax(94000).total, 1e-9);

// California SDI shows up in the offer: $180,000 base, $200 premium, 6% to the 401(k): SDI on 177,600; CA income tax on 180,000 - 10,800 - 2,400 of pre-tax pay.
const caOffer = { ...plain, base: 180000, premium: 200, contribPct: 6, matchRate: 0, live: "CA", work: "CA" };
const car = evaluate(caOffer, g0).rows[0];
near(car.payroll, 0.013 * 177600, 1e-9, "CA SDI in offer"); near(car.state, stateTax("CA", 180000 - 10800 - 2400), 1e-9, "CA tax in offer");
// Working in Washington: Cares + PFML; living in Washington but working in NY: NY income tax and NY PFL, not WA payroll.
near(evaluate({ ...plain, base: 150000, live: "WA", work: "WA" }, g0).rows[0].payroll, 870 + 1210.74, 0.01, "WA offer payroll");
near(evaluate({ ...plain, base: 150000, live: "WA", work: "NY" }, g0).rows[0].payroll, 411.91, 1e-9, "NY work payroll");
// Pennsylvania taxes 401(k) deferrals: $150,000, 6% deferral, no premium -> 3.07% of the full 150,000 (page used 141,000: 4,328.70).
near(evaluate({ ...plain, base: 150000, contribPct: 6, live: "PA", work: "PA" }, g0).rows[0].state, 4605, 1e-6, "PA 401k");
near(evaluate({ ...plain, base: 150000, contribPct: 6, live: "TX", work: "TX" }, g0).rows[0].state, 0, 1e-9, "TX");
// Joint with a partner: NY joint offer 270,000 wages and 150,000 partner wages. State: tax(420,000) - tax(150,000); FICA includes the combined Medicare surtax.
const njoint = evaluate({ ...plain, base: 270000, live: "NY", work: "NY" }, { ...g0, status: "joint", other: 150000 }).rows[0];
near(njoint.state, 20488.15, 0.005, "NY joint with partner"); near(njoint.fica, 16884, 1e-6, "joint fica with partner");
// IT-201-I worksheet 1 (joint, AGI over 107,650, taxable income up to 161,550): schedule 6,900.80 + (7,233.30 - 6,900.80) x (150,000 - 107,650) / 50,000.
near(stateTax("NY", 150000, "joint"), 6900.8 + 332.5 * 0.847, 0.005, "NY joint 150k"); near(stateTax("NY", 150000, "joint"), 7182.43, 0.005, "NY joint 150k reviewed");
// Joint $180K: schedule 8,532.80 + base 332.50 + (807.75) x (180,000 - 161,550) / 50,000 -> 9,163.36 (worksheet 2).
near(stateTax("NY", 180000, "joint"), 9163.36, 0.005, "NY joint 180k");
near(403950 * 0.0685 - stateTax("NY", 150000, "joint"), 20488.15, 0.005, "NY joint incremental with partner");
// Extreme inflation input is clamped, not allowed to produce NaN.
assert.ok(Number.isFinite(evaluate(plain, { ...g0, cpi: -100 }).real) && Number.isFinite(evaluate(plain, { ...g0, cpi: 900 }).real));

// Break-even: B (lower pay plus options) ties A (higher pay, no equity) at the returned price.
const A = { ...plain, base: 160000 };
const B = { ...plain, base: 120000, kind: "options", shares: 20000, price: 5, strike: 1, chance: 40 };
const be = breakEven(A, B, g0);
assert.equal(be.status, "ok");
near(evaluate({ ...B, price: be.price }, g0).real, evaluate(A, g0).real, 0.01, "tie");
assert.ok(evaluate({ ...B, price: be.price * 1.1 }, g0).real > evaluate(A, g0).real);
assert.equal(breakEven(B, A, g0).status, "noequity");
assert.equal(breakEven({ ...plain, base: 50000 }, B, g0).status, "ahead");
assert.equal(breakEven(A, { ...B, chance: 0 }, g0).status, "noequity");
console.log("offer comparator math passed");
