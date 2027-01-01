import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIX = ROOT / "tests" / "fixtures"

from skillmeter import bench, grade, items, report, segment, stats, transcript, trigger, verify  # noqa: E402

SKILL = FIX / "demo-skill"
SPEC = items.scaffold_items(SKILL)["items"]


class TranscriptTest(unittest.TestCase):
    def setUp(self):
        self.events = transcript.parse_file(FIX / "session.jsonl")

    def test_dedup_by_request_keeps_full_usage(self):
        reqs = [e for e in self.events if e.kind == "request"]
        self.assertEqual([e.meta["request"] for e in reqs], ["r1", "r2", "r3", "r4", "r5", "r6", "r7"])
        self.assertEqual(reqs[0].usage["output_tokens"], 20)  # placeholder (1) replaced by final value
        self.assertEqual(transcript.session_usage(self.events)["output_tokens"], 20 + 50 + 30 + 40 + 10 + 60 + 15)

    def test_sidechain_ignored_and_skill_load_found(self):
        self.assertFalse(any("sidechain" in e.text for e in self.events))
        loads = [e for e in self.events if e.kind == "skill_load"]
        self.assertEqual([e.skill for e in loads], ["demo-skill"])

    def test_meta_user_records_skipped(self):
        users = [e.text for e in self.events if e.kind == "user"]
        self.assertEqual(users[0], "Fix the failing total() function.")
        self.assertFalse(any("<skill body>" in u for u in users))

    def test_stream_json_result(self):
        ev = transcript.parse_file(FIX / "stream.jsonl")
        self.assertEqual(transcript.final_text(ev), "ANSWER: 42")
        res = [e for e in ev if e.kind == "result"][0]
        self.assertAlmostEqual(res.meta["total_cost_usd"], 0.0123)


class StreamUsageTest(unittest.TestCase):
    def test_message_delta_replaces_placeholder(self):
        start = {"input_tokens": 2, "cache_creation_input_tokens": 100, "output_tokens": 4}
        recs = [
            {"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1", "usage": start}}},
            {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "hi"}], "usage": start}},
            # a subagent message must not steal or add usage
            {"type": "stream_event", "parent_tool_use_id": "t", "event": {"type": "message_start", "message": {"id": "sub"}}},
            {"type": "stream_event", "event": {"type": "message_delta", "usage": dict(start, output_tokens=149)}},
        ]
        u = transcript.session_usage(transcript.parse(recs))
        self.assertEqual((u["output_tokens"], u["cache_creation_input_tokens"]), (149, 100))


class SegmentTest(unittest.TestCase):
    def setUp(self):
        self.rec = segment.segment(transcript.parse_file(FIX / "session.jsonl"), "demo-skill", SPEC)[0]
        self.items = self.rec["items"]

    def test_attribution(self):
        self.assertEqual(self.items["_load"]["marginal"], 805)
        self.assertEqual(self.items["S1"]["marginal"], 50 + 302 + 30 + 251)
        self.assertEqual(self.items["S2"]["marginal"], 40 + 101 + 10 + 51)
        self.assertEqual(self.items["S4"]["marginal"], 60)
        self.assertEqual(self.rec["totals"]["marginal"], 805 + 633 + 202 + 60)
        self.assertEqual(self.items["_load"]["usage"]["cache_read_input_tokens"], 1100)

    def test_outcome_signals(self):
        self.assertEqual(self.items["S1"]["tool_errors"], 1)
        self.assertEqual(self.items["S2"]["loops"], 1)
        self.assertEqual(self.items["S2"]["subagent_tokens"], 5000)
        self.assertEqual(self.rec["order"], ["S1", "S2", "S4"])
        self.assertEqual(self.rec["skipped"], ["S3"])
        self.assertTrue(self.rec["terminated"])
        self.assertTrue(self.rec["signals"]["followup_correction"])
        self.assertEqual(self.items["S4"]["corrections"], 1)

    def test_references(self):
        self.assertEqual(self.items["R1"]["reads"], 1)
        self.assertEqual(self.items["R1"]["est_ref_tokens"], 200)
        self.assertEqual(self.rec["unused_refs"], ["R2"])

    def test_item_texts(self):
        self.assertIn("pytest -q", self.rec["_texts"]["S1"])
        self.assertNotIn("pytest -q", self.rec["_texts"]["S2"])

    def test_unmarked_skill_ends_at_next_skill(self):
        recs = [{"type": "assistant", "requestId": "a", "message": {"content": [
                    {"type": "tool_use", "id": "x", "name": "Skill", "input": {"skill": "outer"}}], "usage": {"output_tokens": 1}}},
                {"type": "assistant", "requestId": "b", "message": {"content": [
                    {"type": "tool_use", "id": "y", "name": "Skill", "input": {"skill": "inner"}}], "usage": {"output_tokens": 7}}},
                {"type": "assistant", "requestId": "c", "message": {"content": [{"type": "text", "text": "work"}],
                                                                    "usage": {"output_tokens": 100}}}]
        ev = transcript.parse(recs)
        self.assertEqual(segment.segment(ev, "outer")[0]["totals"]["marginal"], 7)
        self.assertEqual(segment.segment(ev, "inner")[0]["totals"]["marginal"], 100)


class SplitTest(unittest.TestCase):
    def test_one_request_covering_several_steps(self):
        recs = [{"type": "assistant", "message": {"id": "m", "content": [
                    {"type": "text", "text": "▶ S1 " + "a" * 95 + "▶ S2 " + "b" * 95},
                    {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "x"}}],
                 "usage": {"output_tokens": 260, "output_tokens_details": {"thinking_tokens": 40}}}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "r" * 50}]}},
                {"type": "assistant", "message": {"id": "n", "content": [{"type": "text", "text": "▶ S3 end ▶ done"}],
                                                  "usage": {"input_tokens": 30, "output_tokens": 7}}}]
        ev = transcript.parse(recs)
        ev.insert(0, transcript.Event(kind="skill_load", seq=-1, skill="k", meta={"via": "explicit"}))
        rec = segment.segment(ev, "k")[0]
        it = rec["items"]
        self.assertEqual(rec["order"], ["S1", "S2", "S3"])
        self.assertGreater(it["S1"]["marginal"], 100)  # its text plus the thinking before it
        self.assertEqual(it["S2"]["tool_calls"], 1)
        self.assertEqual(it["S2"]["usage"]["input_tokens"], 30)  # the result of S2's call
        self.assertEqual(rec["totals"]["marginal"], 297)  # nothing lost or invented
        self.assertNotIn("b" * 95, rec["_texts"]["S1"])

    def test_split_tokens_is_exact(self):
        self.assertEqual(segment.split_tokens(10, {"a": 1, "b": 1, "c": 1}), {"a": 4, "b": 3, "c": 3})
        self.assertEqual(sum(segment.split_tokens(997, {"a": 3, "b": 7, "c": 11}).values()), 997)


class ExplicitLoadTest(unittest.TestCase):
    def test_explicit_first_request_is_context(self):
        ev = transcript.parse_file(FIX / "stream.jsonl")
        ev = [e for e in ev if e.kind != "skill_load"]
        ev.insert(0, transcript.Event(kind="skill_load", seq=-1, skill="demo-skill", meta={"via": "explicit"}))
        rec = segment.segment(ev, "demo-skill", SPEC)[0]
        self.assertIn("_context", rec["items"])
        self.assertNotIn("_load", rec["items"])


class ItemsTest(unittest.TestCase):
    def test_parse(self):
        info = items.parse_skill(SKILL)
        ids = [(i["id"], i["kind"]) for i in info["items"]]
        self.assertEqual(ids, [("S1", "step"), ("S2", "step"), ("S3", "step"), ("S4", "step"),
                               ("H1", "section"), ("H2", "section"), ("R1", "reference"), ("R2", "reference")])
        self.assertEqual(info["items"][0]["title"], "Reproduce")
        self.assertTrue(info["items"][6]["linked"])
        self.assertFalse(info["items"][7]["linked"])
        self.assertEqual(info["description"], "Fixes demo bugs. Use for a demo bug.")

    def test_instrument_roundtrip(self):
        text = (SKILL / "SKILL.md").read_text()
        inst = items.instrument_text(text)
        self.assertIn("1. [S1] **Reproduce.**", inst)
        self.assertIn("▶ Sk", inst)
        self.assertEqual(items.instrument_text(inst), inst)  # idempotent
        self.assertEqual(items.strip_markers(inst), text)

    def test_ablate_removes_span(self):
        text = (SKILL / "SKILL.md").read_text()
        s1 = items.parse_skill(SKILL)["items"][0]
        out = items.ablate_text(text, s1)
        self.assertNotIn("Reproduce", out)
        self.assertNotIn("Keep the output", out)
        self.assertIn("Isolate", out)

    def test_scaffold_keeps_written_objectives(self):
        first = items.scaffold_items(SKILL)
        first["items"][0]["objective"] = "failing test exists"
        first["items"][0]["done_when"] = [{"type": "tool_used", "tool": "Bash"}]
        again = items.scaffold_items(SKILL, first)
        self.assertEqual(again["items"][0]["objective"], "failing test exists")
        self.assertEqual(again["items"][0]["done_when"], [{"type": "tool_used", "tool": "Bash"}])


class GradeTest(unittest.TestCase):
    def test_checks(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "out.txt").write_text("total=42")
        ctx = dict(answer="ANSWER: 42", trace="[Bash] {\"command\": \"pytest -q\"}", workdir=tmp, loaded=True, marginal_tokens=900)
        checks = [{"type": "output_regex", "pattern": "answer: 42"},
                  {"type": "tool_used", "tool": "Bash", "input_regex": "pytest"},
                  {"type": "file_regex", "path": "out.txt", "pattern": "42"},
                  {"type": "command", "cmd": "test -f out.txt"},
                  {"type": "max_tokens", "limit": 1000},
                  {"type": "skill_loaded"},
                  {"type": "file_exists", "path": "nope", "negate": True}]
        g = grade.grade(checks, **ctx)
        self.assertTrue(g["pass"], g)
        self.assertFalse(grade.grade([{"type": "max_tokens", "limit": 10}], **ctx)["pass"])
        # a rubric without a judge is ungraded, not failed
        r = grade.grade([{"type": "rubric", "text": "x"}, {"type": "skill_loaded"}], **ctx)
        self.assertTrue(r["pass"])
        self.assertEqual(r["ungraded"], 1)
        shutil.rmtree(tmp)


def runs(arm, passes, costs):
    return [{"arm": arm, "task": f"t{i // 2}", "rep": i % 2, "pass": p, "marginal": c, "loaded": True, "split": "holdout"}
            for i, (p, c) in enumerate(zip(passes, costs))]


class StatsTest(unittest.TestCase):
    def test_cheaper_is_significant(self):
        base = runs("base", [1] * 16, [1000 + 10 * i for i in range(16)])
        cand = runs("cand", [1] * 16, [600 + 10 * i for i in range(16)])
        cmp = stats.compare(base, cand)
        self.assertEqual(cmp["tasks"], 8)
        self.assertLess(cmp["cps_rel_ci"][1], 0)
        dec = stats.decide(cmp)
        self.assertTrue(dec["significant"])
        self.assertEqual(dec["kind"], "cheaper")

    def test_noise_is_not_significant(self):
        base = runs("base", [1, 0] * 8, [1000] * 16)
        cand = runs("cand", [0, 1] * 8, [990] * 16)
        self.assertFalse(stats.decide(stats.compare(base, cand))["significant"])

    def test_cheaper_but_worse_is_rejected(self):
        base = runs("base", [1] * 16, [1000] * 16)
        cand = runs("cand", [1, 1, 1, 0] * 4, [500] * 16)
        self.assertFalse(stats.decide(stats.compare(base, cand))["significant"])

    def test_trigger_guardrail(self):
        cmp = stats.compare(runs("b", [1] * 16, [1000] * 16), runs("c", [1] * 16, [100] * 16))
        self.assertFalse(stats.decide(cmp, base_loaded=1.0, cand_loaded=0.8)["significant"])

    def test_no_difference_needs_enough_tasks(self):
        def arm(name, n, cost):
            return runs(name, [1, 0] * n, [cost] * 2 * n)
        few = stats.decide(stats.compare(arm("b", 6, 1000), arm("c", 6, 1010)))
        many = stats.decide(stats.compare(arm("b", 12, 1000), arm("c", 12, 1010)))
        self.assertEqual((few["verdict"], many["verdict"]), ("inconclusive", "no_difference"))

    def test_ceiling_is_inconclusive(self):
        d = stats.decide(stats.compare(runs("b", [1] * 24, [1000] * 24), runs("c", [1] * 24, [1000] * 24)))
        self.assertEqual(d["verdict"], "inconclusive")
        self.assertIn("too easy", " ".join(d["reasons"]))

    def test_gain_over_cost_limit_is_a_tradeoff(self):
        d = stats.decide(stats.compare(runs("b", [1, 0] * 12, [1000] * 24), runs("c", [1] * 24, [2500] * 24)))
        self.assertEqual((d["verdict"], d["significant"]), ("tradeoff", False))

    def test_floor_is_inconclusive(self):
        d = stats.decide(stats.compare(runs("b", [0] * 24, [1000] * 24), runs("c", [0] * 24, [1000] * 24)))
        self.assertEqual(d["verdict"], "inconclusive")
        self.assertIn("too hard", " ".join(d["reasons"]))

    def test_no_skill_arm_has_no_load_rate(self):
        rs = runs("base", [1, 0] * 12, [1000] * 24) + [dict(r, loaded=False) for r in runs("none", [1, 0] * 12, [1000] * 24)]
        _, res = report.compare_md(rs, "base", "none")
        self.assertIsNone(res["summaries"]["none"]["loaded_rate"])
        self.assertEqual(res["decision"]["verdict"], "no_difference")

    def test_effect_must_be_positive(self):
        self.assertRaises(ValueError, stats.tasks_needed, 0.5, 0)

    def test_worse_and_better(self):
        good, bad = [1] * 24, [1, 0, 0, 0] * 6
        cost = [1000] * 24
        self.assertEqual(stats.decide(stats.compare(runs("b", good, cost), runs("c", bad, cost)))["verdict"], "worse")
        self.assertEqual(stats.decide(stats.compare(runs("b", bad, cost), runs("c", good, cost)))["verdict"], "both")
        self.assertEqual(stats.decide(stats.compare(runs("b", [1] * 24, cost), runs("c", [1] * 24, [1500] * 24)))["verdict"], "worse")

    def test_pass_all_k(self):
        rs = runs("a", [1, 1, 1, 0], [1] * 4)
        self.assertEqual(stats.pass_all_k(rs), (0.5, 2))
        self.assertEqual(stats.pass_all_k(rs, 1)[0], 0.75)

    def test_forced_loading_is_not_a_load_rate(self):
        rs = [dict(r, invoke="explicit") for r in runs("a", [1, 1], [1, 1])]
        self.assertIsNone(stats.summarize(rs)["loaded_rate"])

    def test_tasks_needed(self):
        self.assertEqual(stats.tasks_needed(0.5, 0.1), 197)
        self.assertEqual(stats.tasks_needed(0.0, 0.1), stats.MIN_TASKS_NO_DIFFERENCE)

    def test_pareto(self):
        pts = [{"arm": "a", "pass_rate": 0.9, "cost_per_success": 100}, {"arm": "b", "pass_rate": 0.8, "cost_per_success": 50},
               {"arm": "c", "pass_rate": 0.7, "cost_per_success": 80}]
        self.assertEqual([p["arm"] for p in stats.pareto(pts)], ["a", "b"])


class VerifyTest(unittest.TestCase):
    CHECK = {"type": "file_regex", "path": "a.txt", "pattern": "^good$"}

    def problems(self, **task):
        return verify.verify_task(dict({"id": "t", "files": {"a.txt": "bad"}, "checks": [self.CHECK]}, **task), Path("."))

    def test_sound_task(self):
        ok = self.problems(reference={"files": {"a.txt": "good"}}, wrong=[{"files": {"a.txt": "goodish"}}])
        self.assertEqual(ok, ([], []))

    def test_broken_checks_are_found(self):
        self.assertIn("already passes", self.problems(files={"a.txt": "good"})[0][0])
        self.assertIn("reference", self.problems(reference={"files": {"a.txt": "fine"}})[0][0])
        self.assertIn("wrong answer", self.problems(wrong=[{"label": "x", "files": {"a.txt": "good"}}])[0][0])

    def test_answers_never_reach_the_project(self):
        proj = bench.make_project({"files": {"a.txt": "bad"}, "reference": {"files": {"secret.txt": "x"}}}, Path("."), None, "", None, False)
        self.assertFalse((proj / "secret.txt").exists())
        shutil.rmtree(proj)


class TriggerTest(unittest.TestCase):
    def rows(self, arm, picked, false):
        r = lambda should, loaded: {"arm": arm, "should": should, "loaded": loaded, "error": None, "prompt": "p", "first_skill": ""}
        return [r(True, x) for x in picked] + [r(False, x) for x in false]

    def test_gate(self):
        s = trigger.summarize(self.rows("b", [1, 1, 1, 1], [0, 0]) + self.rows("c", [1, 1, 0, 0], [0, 1]))
        self.assertEqual((s["c"]["picked"], s["c"]["false_loads"]), (0.5, 0.5))
        self.assertEqual(trigger.gate(s, None, "b")[0], "pass")
        verdict, reasons = trigger.gate(s, "b", "c")
        self.assertEqual((verdict, len(reasons)), ("fail", 2))

    def test_probe_counts_a_skill_loaded_second(self):
        tmp = Path(tempfile.mkdtemp())
        rec = lambda i, name: json.dumps({"type": "assistant", "message": {"id": str(i), "content": [
            {"type": "tool_use", "id": f"t{i}", "name": "Skill", "input": {"skill": name}}]}})
        fake = tmp / "claude"
        fake.write_text("#!/bin/sh\ncat >/dev/null\n" + "".join(f"echo '{l}'\n" for l in (rec(1, "other"), rec(2, "plug:demo-skill"))))
        fake.chmod(0o755)
        r = trigger.probe({"prompt": "p", "should": True}, "a", SKILL, "demo-skill", None, claude=str(fake), model=None,
                          timeout=20, max_requests=4)
        self.assertEqual((r["loaded"], r["first_skill"], r["error"]), (True, "other", None))
        shutil.rmtree(tmp)

    def test_errors_make_it_invalid(self):
        rows = self.rows("b", [1, 1], [0, 0])
        rows[0]["error"] = "timeout"
        self.assertEqual(trigger.gate(trigger.summarize(rows), None, "b")[0], "invalid")


class ReportTest(unittest.TestCase):
    def test_scorecard_from_live_record(self):
        rec = segment.segment(transcript.parse_file(FIX / "session.jsonl"), "demo-skill", SPEC)[0]
        rec.pop("_texts")
        card = report.scorecard([rec], SKILL, {"items": SPEC})
        row = {r["id"]: r for r in card["items"]}
        self.assertEqual(row["S1"]["mean_tokens"], 633)
        self.assertEqual(row["S3"]["reached_rate"], 0.0)
        kinds = {(o["kind"], o["item"]) for o in card["opportunities"]}
        self.assertIn(("dead-or-unclear", "S3"), kinds)
        self.assertIn(("cost", "R2"), kinds)
        md = report.scorecard_md(card, "demo")
        self.assertIn("| S1 | Reproduce | 633 |", md)


class CliTest(unittest.TestCase):
    def test_ingest_and_diagnose_live(self):
        home = Path(tempfile.mkdtemp())
        env = {"SKILLMETER_HOME": str(home), "PATH": "/usr/bin:/bin"}
        ev = home / "evals" / "demo-skill"
        ev.mkdir(parents=True)
        (ev / "items.json").write_text(json.dumps({"items": SPEC}))
        (home / "config.json").write_text(json.dumps({"roots": [str(home)]}))
        hook_in = json.dumps({"session_id": "s1", "transcript_path": str(FIX / "session.jsonl")})
        p = subprocess.run([sys.executable, "-m", "skillmeter", "ingest", "--hook"], input=hook_in, text=True,
                           cwd=ROOT, env=env, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((home / "sessions" / "s1.jsonl").exists())
        p = subprocess.run([sys.executable, "-m", "skillmeter", "diagnose", "--live", "--skill", "demo-skill",
                            "--skill-dir", str(SKILL)], cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Opportunities", p.stdout)
        shutil.rmtree(home)


if __name__ == "__main__":
    unittest.main()
