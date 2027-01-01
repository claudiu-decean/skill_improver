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

from skillmeter import grade, items, report, segment, stats, transcript  # noqa: E402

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

    def test_pareto(self):
        pts = [{"arm": "a", "pass_rate": 0.9, "cost_per_success": 100}, {"arm": "b", "pass_rate": 0.8, "cost_per_success": 50},
               {"arm": "c", "pass_rate": 0.7, "cost_per_success": 80}]
        self.assertEqual([p["arm"] for p in stats.pareto(pts)], ["a", "b"])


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
