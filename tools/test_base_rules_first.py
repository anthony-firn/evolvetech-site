"""deploy.py keeps Bunny's base edge rules before the scoped ones, and the zone within Bunny's edge-rule limits: no
network, no credentials."""
import contextlib
import copy
import io
import itertools
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import app_hosts
import deploy
from deploy import BASE_RULES, RULE_BUDGET, base_rules_first, out_of_place, plan_bunny
from header_parity import MIRRORED, header_problems, parse_headers
import hosting
from hosting import BUNNY_MAX_RULES
from jobs_csp import make_rule
from test_header_parity import HEADERS, TEMPLATE


def rule(name, index):
    return {"Guid": name, "Description": name, "OrderIndex": index, "ActionType": 5}


class BaseRulesFirst(unittest.TestCase):
    def test_already_first_changes_nothing(self):
        zone = {"EdgeRules": [rule(n, i) for i, n in enumerate(BASE_RULES + ["scoped A", "scoped B"], 1)]}
        self.assertEqual(base_rules_first(zone), [])

    def test_moves_base_first_keeping_each_groups_order_and_never_uses_zero(self):
        # The Dec 10 state: scoped rules at 5..7, base rules after them.
        names = ["scoped A", "scoped B", "scoped C"] + BASE_RULES
        zone = {"EdgeRules": [rule(n, i) for i, n in enumerate(names, 5)]}
        fixed = {r["Description"]: r["OrderIndex"] for r in base_rules_first(zone)}
        self.assertEqual([fixed[n] for n in BASE_RULES], list(range(1, 9)))
        self.assertEqual([fixed[n] for n in ["scoped A", "scoped B", "scoped C"]], [9, 10, 11])

    def test_a_missing_base_rule_fails_loudly(self):
        zone = {"EdgeRules": [rule(n, i) for i, n in enumerate(BASE_RULES[1:] + ["scoped A"], 1)]}
        with self.assertRaisesRegex(RuntimeError, "missing"):
            base_rules_first(zone)

    def test_referrer_policy_out_of_place_is_moved_before_the_scoped_referrer_rules(self):
        names = BASE_RULES[:6] + ["Mirror Referrer-Policy A", "Security: Referrer-Policy", "Security: X-Frame-Options"]
        zone = {"EdgeRules": [rule(n, i) for i, n in enumerate(names, 1)]}
        fixed = {r["Description"]: r["OrderIndex"] for r in base_rules_first(zone)}
        self.assertEqual(fixed, {"Security: Referrer-Policy": 7, "Security: X-Frame-Options": 8,
                                 "Mirror Referrer-Policy A": 9})

    def test_a_tie_between_base_and_scoped_is_out_of_place(self):
        rules = [rule(n, i) for i, n in enumerate(BASE_RULES, 1)] + [rule("scoped A", len(BASE_RULES))]
        self.assertEqual(out_of_place(rules), [BASE_RULES[-1]])

    def test_deploy_writes_exact_indexes_highest_first_and_stops_if_the_read_back_is_wrong(self):
        names = ["scoped A"] + BASE_RULES
        zone = {"EdgeRules": [rule(n, i) for i, n in enumerate(names, 1)]}
        writes = []
        with patch.object(deploy, "bunny", lambda method, path, data=None: writes.append(data) if method == "POST" else zone):
            with self.assertRaisesRegex(SystemExit, r"not before every scoped rule: \[.*whole Bunny deploy stopped"):
                deploy.order_base_rules()  # the fake zone never changes
        self.assertEqual([(w["Description"], w["OrderIndex"]) for w in writes],
                         [(n, i) for i, n in reversed(list(enumerate(BASE_RULES + ["scoped A"], 1)))])

    def test_ordering_replays_without_a_broader_rule_ahead_of_a_scoped_one(self):
        # Dec 10 snapshot shape: scoped rules first, base rules last, scoped LLM CSP before its preview CSP.
        names = ["Scoped LLM", "Scoped LLM preview", "Scoped tools", "Scoped maker"] + BASE_RULES
        live = {n: i for i, n in enumerate(names, 1)}
        zone = {"EdgeRules": [rule(n, i) for n, i in live.items()]}
        order = lambda: [n for n in sorted(live, key=lambda n: live[n]) if n.startswith("Scoped")]
        wanted = order()
        def fake(method, path, data=None):
            if method == "POST":
                live[data["Description"]] = data["OrderIndex"]
                zone["EdgeRules"] = [rule(n, i) for n, i in live.items()]
                self.assertEqual(order(), wanted)  # scoped rules never swap, even half-way
            return zone
        with patch.object(deploy, "bunny", fake):
            deploy.order_base_rules()
        self.assertEqual(out_of_place(zone["EdgeRules"]), [])

    def test_deploy_bunny_orders_base_rules_before_and_after_the_scoped_rules(self):
        calls = []
        scoped = {"Description": "scoped", "Triggers": []}
        with patch.object(deploy, "order_base_rules", lambda: calls.append("order")), \
                patch.object(deploy, "BUNNY_RULES", [(lambda zone, headers: [scoped], "x")]), \
                patch.object(deploy, "header_problems", lambda rules, headers: []), \
                patch.object(deploy, "bunny", lambda method, path, data=None: calls.append(method) or {
                    "EdgeRules": [rule(n, i) for i, n in enumerate(BASE_RULES, 1)]}), \
                patch.object(deploy, "upload_bunny", lambda zone: {}):
            deploy.deploy_bunny()
        self.assertEqual(calls, ["GET", "order", "GET", "POST", "order", "GET", "POST"])  # the last: purge


def base_zone():
    """The base rules alone, the Fairground CSP holding the template's trigger."""
    zone = {"EdgeRules": [rule(n, i) for i, n in enumerate(BASE_RULES, 1)]}
    fairground = next(r for r in zone["EdgeRules"] if r["Description"] == "Security: Content-Security-Policy for Fairground")
    fairground.update({key: copy.deepcopy(value) for key, value in TEMPLATE.items() if key not in ("Guid", "OrderIndex")})
    return zone


def add(zone, new):
    zone["EdgeRules"].append({**new, "Guid": new.get("Guid") or f"live-{len(zone['EdgeRules'])}"})


def deployed_zone():
    """The base rules and every rule this deploy makes, as after a deploy of it."""
    zone = base_zone()
    for _, rules in plan_bunny(zone, HEADERS)[0]:
        for new in rules:
            add(zone, new)
    return zone


def dec22_zone():
    """The pull zone as the failed Dec 22 deploy left it (deploy.log): the base rules, the scoped CSP rules, one mirror
    rule per MIRRORED entry, a rule added by hand (49 in all), then the first app-host rule, Bunny's 50th."""
    zone = base_zone()
    for build, _ in deploy.BUNNY_RULES[:-2]:  # the scoped CSP builders, unchanged since
        for new in build(copy.deepcopy(zone), HEADERS):
            add(zone, new)
    values = dict(parse_headers(HEADERS))
    for path, header in MIRRORED:
        add(zone, make_rule(zone, values[path][header], scope="/" if path == "/*" else path.rstrip("*"), header=header,
                            description=f"Mirror _headers {header} for {path}"))
    add(zone, {**rule("A rule added by hand", len(zone["EdgeRules"]) + 1), "Guid": None})
    add(zone, app_hosts.bunny_rules(zone)[0])  # App host drive.evolvetech.dev: open the app
    return zone


class FakeBunny:
    """Bunny's edge-rule API on a zone in memory; refuses a 51st rule, as Bunny does."""
    def __init__(self, zone):
        self.zone, self.calls, self.most = copy.deepcopy(zone), [], len(zone["EdgeRules"])
        self.states = []  # the rules after each write

    def __call__(self, method, path, data=None):
        self.calls.append((method, path.rsplit("/", 1)[-1], (data or {}).get("Description")))
        rules = self.zone["EdgeRules"]
        if method == "DELETE":
            self.zone["EdgeRules"] = [r for r in rules if r["Guid"] != path.rsplit("/", 1)[-1]]
        elif path.endswith("/addOrUpdate"):
            if "Guid" in data:
                rules[next(i for i, r in enumerate(rules) if r["Guid"] == data["Guid"])] = copy.deepcopy(data)
            elif len(rules) >= BUNNY_MAX_RULES:
                raise RuntimeError("HTTP 400")
            else:
                rules.append({**copy.deepcopy(data), "Guid": f"new-{len(self.calls)}"})
        self.most = max(self.most, len(self.zone["EdgeRules"]))
        if method != "GET":
            self.states.append(copy.deepcopy(self.zone["EdgeRules"]))
        return copy.deepcopy(self.zone) if method == "GET" else None


def wrong_headers(rules):
    """Where the Bunny copy with these rules serves other headers than _headers (the base rules are modelled)."""
    return header_problems([r for r in rules if r["Description"] not in BASE_RULES], HEADERS)


def staged(*stages):
    entries = copy.deepcopy(app_hosts.hosts())
    for entry, stage in zip(entries, stages):
        entry["stage"] = stage
    return entries


class RuleBudget(unittest.TestCase):
    def test_every_stage_of_every_app_host_fits_with_room_to_spare(self):
        totals = {}
        for stages in itertools.product(app_hosts.STAGES, repeat=len(app_hosts.hosts())):
            entries = staged(*stages)
            with patch.object(app_hosts, "hosts", lambda config=None: entries):
                planned, deletes, problems = plan_bunny(base_zone(), HEADERS)
            self.assertEqual((deletes, problems), ([], []), stages)
            totals[stages] = len(BASE_RULES) + sum(len(rules) for _, rules in planned)
        self.assertLessEqual(max(totals.values()), RULE_BUDGET, totals)
        self.assertEqual(totals[("ready", "ready", "off")], 39)  # hosting.json today
        self.assertEqual(max(totals.values()), totals[("live", "live", "live")])

    def test_the_dec22_zone_is_brought_within_the_limit_deleting_first(self):
        zone = dec22_zone()
        self.assertEqual(len(zone["EdgeRules"]), BUNNY_MAX_RULES)
        planned, deletes, problems = plan_bunny(zone, HEADERS)
        self.assertEqual(problems, [])
        self.assertEqual(len(deletes), 19)  # one-path mirror rules now shared
        self.assertTrue(all(r["Description"].startswith("Mirror _headers ") for r in deletes))
        fake = FakeBunny(zone)
        with patch.object(deploy, "bunny", fake), patch.object(deploy, "upload_bunny", lambda zone: {}), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            deploy.deploy_bunny()
        self.assertIn("Bunny: 40 edge rules on the zone (at most 45 of Bunny's 50).", said.getvalue())
        writes = [call for call in fake.calls if call[0] != "GET"][:-1]  # the purge last
        kinds = [method for method, _, _ in writes]
        self.assertEqual(kinds, ["DELETE"] * 19 + ["POST"] * (len(writes) - 19))
        self.assertEqual(fake.most, BUNNY_MAX_RULES)  # never above where it started
        # The 9 new rules go first after the deletes (the 6 shared header rules, then the app hosts'), then the 22
        # updates. Pages get other headers than _headers only from the first delete until the 6th shared rule is
        # back (write 25 of 50); never before, never after.
        added = [name for method, guid, name in writes if method == "POST" and guid == "addOrUpdate"]
        self.assertEqual([name for name in added[:9] if name.startswith("Mirror")], added[:6])
        self.assertFalse(any(name.startswith("Mirror") for name in added[6:9]))
        self.assertEqual(wrong_headers(zone["EdgeRules"]), [])
        self.assertEqual([n for n, rules in enumerate(fake.states[:len(writes)], 1) if wrong_headers(rules)], list(range(1, 25)))
        self.assertEqual(wrong_headers(fake.zone["EdgeRules"]), [])
        final = {r["Description"] for r in fake.zone["EdgeRules"]}
        self.assertEqual(len(fake.zone["EdgeRules"]), 40)
        self.assertIn("A rule added by hand", final)
        drive = next(r for r in zone["EdgeRules"] if r["Description"] == "App host drive.evolvetech.dev: open the app")
        self.assertIn(drive["Guid"], {r["Guid"] for r in fake.zone["EdgeRules"]})  # updated in place, not replaced
        self.assertEqual(plan_bunny(fake.zone, HEADERS)[1:], ([], []))  # a second deploy deletes nothing

    def test_a_plan_over_a_limit_stops_before_any_write(self):
        crowded = base_zone()
        for i in range(RULE_BUDGET - 39 + 1):
            add(crowded, rule(f"Added by hand {i}", 100 + i))
        wide = {"Description": "Mirror _headers X for /x/*", "Triggers": [{"PatternMatches": ["*"] * 6}] * 6}
        no_base = {"EdgeRules": base_zone()["EdgeRules"][1:]}
        for zone, extra, said in ((crowded, [], r"nothing was changed(.|\n)*more than 45"),
                                  (base_zone(), [(lambda z, h: [wide], "wide")], r"nothing was changed(.|\n)*6 triggers"),
                                  (no_base, [], r"base edge rule\(s\) missing")):
            fake = FakeBunny(zone)
            with self.subTest(said), patch.object(deploy, "bunny", fake), \
                    patch.object(deploy, "BUNNY_RULES", deploy.BUNNY_RULES + extra), \
                    self.assertRaisesRegex((SystemExit, RuntimeError), said):
                deploy.deploy_bunny()
            self.assertEqual({method for method, _, _ in fake.calls}, {"GET"})

    def test_a_rule_that_would_override_a_header_stops_the_deploy_before_any_write(self):
        zone = deployed_zone()
        template = next(r for r in zone["EdgeRules"] if r["Description"] == "Security: Content-Security-Policy for Fairground")
        add(zone, {**copy.deepcopy(template), "Guid": None, "Description": "Referrer header (by hand)", "OrderIndex": 90,
                   "ActionParameter1": "Referrer-Policy", "ActionParameter2": "unsafe-url",
                   "Triggers": [{"Type": 0, "PatternMatches": ["*/move/*"], "PatternMatchingType": 0}]})
        fake = FakeBunny(zone)
        with patch.object(deploy, "bunny", fake), \
                self.assertRaisesRegex(SystemExit, r"nothing was changed(.|\n)*/move/: Bunny would serve other Referrer-Policy"):
            deploy.deploy_bunny()
        self.assertEqual({method for method, _, _ in fake.calls}, {"GET"})

    def test_a_second_copy_of_a_shared_rule_is_deleted_not_a_stop(self):
        zone = deployed_zone()
        shared = next(r for r in zone["EdgeRules"] if r["Description"] == "Mirror _headers Referrer-Policy: no-referrer")
        stale = [{**shared["Triggers"][0], "PatternMatches": ["*/play/take-home-check/*"]}]  # from an older _headers
        add(zone, {**copy.deepcopy(shared), "Guid": None, "OrderIndex": 99, "Triggers": stale})
        planned, deletes, problems = plan_bunny(zone, HEADERS)
        self.assertEqual(problems, [])
        self.assertEqual([(r["Description"], r["OrderIndex"]) for r in deletes], [(shared["Description"], 99)])
        again = next(r for _, rules in planned for r in rules if r["Description"] == shared["Description"])
        self.assertEqual((again["Guid"], again["OrderIndex"], again["Triggers"]),
                         (shared["Guid"], shared["OrderIndex"], shared["Triggers"]))  # built from the template

    def test_bunny_s_reason_is_shown_for_edge_rules_only(self):
        def refuse(body):
            def urlopen(request, timeout):
                raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(body))
            return urlopen
        reason = b'{"ErrorKey":"pullzone.edgerule_limit",\n "Message":"Too many conditions"}' + b" x" * 400
        with patch.dict(os.environ, {"BUNNY_API_KEY": "k"}), patch.object(hosting, "urlopen", refuse(reason)):
            with self.assertRaises(RuntimeError) as shown:
                hosting.bunny("POST", "/pullzone/1/edgerules/addOrUpdate", {"Description": "x"})
            with self.assertRaises(RuntimeError) as hidden:
                hosting.bunny("POST", "/pullzone/1/addCertificate", {"CertificateKey": "secret"})
        said = str(shown.exception)
        self.assertTrue(said.startswith('POST https://api.bunny.net/pullzone/1/edgerules/addOrUpdate returned HTTP 400: '
                                        '{"ErrorKey":"pullzone.edgerule_limit", "Message":"Too many conditions"}'), said)
        self.assertLess(len(said), 400)
        self.assertEqual(str(hidden.exception), "POST https://api.bunny.net/pullzone/1/addCertificate returned HTTP 400")

    def test_only_rules_the_deploy_makes_are_ever_deleted(self):
        zone = base_zone()
        for name in ("Mirror _headers Referrer-Policy for /gone/*", "Mirror _headers Referrer-Policy for /gone/*",
                     "Mirror _headers Cache-Control: no-cache", "App host old.evolvetech.dev: open the app",
                     "Mirror of the old site", "App host old.example.org: open the app", "Mirror _headers",
                     "Canonical redirect (by hand)", ""):
            add(zone, rule(name, len(zone["EdgeRules"]) + 1))
        _, deletes, _ = plan_bunny(zone, HEADERS)
        self.assertEqual([r["Description"] for r in deletes],
                         ["Mirror _headers Referrer-Policy for /gone/*"] * 2 +
                         ["Mirror _headers Cache-Control: no-cache", "App host old.evolvetech.dev: open the app"])


if __name__ == "__main__":
    unittest.main()
