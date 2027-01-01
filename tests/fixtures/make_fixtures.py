"""Build a synthetic Claude Code transcript that exercises every parsing rule. Run to regenerate."""
import json
from pathlib import Path

HERE = Path(__file__).parent


def usage(inp, cw, cr, out):
    return {"input_tokens": inp, "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr, "output_tokens": out}


def asst(req, blocks, u, side=False):
    # One record per content block, each repeating the request usage (as Claude Code writes them).
    return [{"type": "assistant", "requestId": req, "isSidechain": side,
             "message": {"id": "msg_" + req, "model": "claude-test", "role": "assistant", "content": [b], "usage": u}}
            for b in blocks]


def tool_result(tid, content, is_error=False, tur=None):
    rec = {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": content, "is_error": is_error}]}}
    if tur:
        rec["toolUseResult"] = tur
    return rec


def user(text, meta=False):
    return {"type": "user", "isMeta": meta, "message": {"role": "user", "content": text}}


recs = [
    {"type": "system", "subtype": "init"},
    user("Fix the failing total() function."),
    # r1: decides to load the skill. Streaming placeholder record first (output 1), then the real one.
    *asst("r1", [{"type": "text", "text": "Loading the debugging skill."}], usage(3, 100, 1000, 1)),
    *asst("r1", [{"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": "demo-skill"}}], usage(3, 100, 1000, 20)),
    tool_result("t1", "Launching skill demo-skill"),
    user("<skill body>... 1. [S1] Reproduce ...", meta=True),
    # r2: input includes the skill body (charged to _load); writes ▶ S1 and runs a test (error).
    *asst("r2", [{"type": "text", "text": "▶ S1\nReproducing."},
                 {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "pytest -q"}}], usage(5, 800, 1100, 50)),
    tool_result("t2", "E" * 400, is_error=True),
    # r3: still S1 (no marker), reads a reference file.
    *asst("r3", [{"type": "tool_use", "id": "t3", "name": "Read",
                  "input": {"file_path": "/p/.claude/skills/demo-skill/references/gotchas.md"}}], usage(2, 300, 1900, 30)),
    tool_result("t3", "G" * 800),
    # r4: moves to S2, spawns a subagent.
    *asst("r4", [{"type": "text", "text": "▶ S2\nIsolating with a helper."},
                 {"type": "tool_use", "id": "t4", "name": "Agent", "input": {"prompt": "bisect"}}], usage(1, 250, 2200, 40)),
    tool_result("t4", "bisected to commit abc", tur={"totalTokens": 5000}),
    # a sidechain record must be ignored
    *asst("side1", [{"type": "text", "text": "▶ S3 sidechain noise"}], usage(1, 1, 1, 999), side=True),
    # r5: S2 again with the same Bash call three times (a loop)
    *asst("r5", [{"type": "tool_use", "id": "t5", "name": "Bash", "input": {"command": "ls"}},
                 {"type": "tool_use", "id": "t6", "name": "Bash", "input": {"command": "ls"}},
                 {"type": "tool_use", "id": "t7", "name": "Bash", "input": {"command": "ls"}}], usage(1, 100, 2500, 10)),
    tool_result("t5", "a"), tool_result("t6", "a"), tool_result("t7", "a"),
    # r6: finishes
    *asst("r6", [{"type": "text", "text": "▶ S4\nFixed with a regression test.\n▶ done"}], usage(1, 50, 2600, 60)),
    user("no, you forgot to run the full suite"),
    *asst("r7", [{"type": "text", "text": "Running the full suite now."}], usage(1, 40, 2700, 15)),
]

(HERE / "session.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))

stream = [
    {"type": "system", "subtype": "init"},
    *asst("q1", [{"type": "tool_use", "id": "u1", "name": "Skill", "input": {"skill": "demo-skill"}}], usage(10, 500, 0, 12)),
    tool_result("u1", "Launching skill"),
    *asst("q2", [{"type": "text", "text": "▶ S1\nAll good. ANSWER: 42\n▶ done"}], usage(2, 600, 500, 30)),
    {"type": "result", "subtype": "success", "is_error": False, "result": "ANSWER: 42", "total_cost_usd": 0.0123,
     "num_turns": 2, "duration_ms": 4000, "usage": usage(12, 1100, 500, 42)},
]
(HERE / "stream.jsonl").write_text("".join(json.dumps(r) + "\n" for r in stream))

skill = HERE / "demo-skill"
(skill / "references").mkdir(parents=True, exist_ok=True)
(skill / "references" / "gotchas.md").write_text("# Gotchas\n- flaky clocks\n")
(skill / "references" / "unused.md").write_text("# Never read\n")
(skill / "SKILL.md").write_text("""---
name: demo-skill
description: >-
  Fixes demo bugs. Use for a demo bug.
---

# Demo skill

## Procedure
1. **Reproduce.** Run the failing test.
   Keep the output.
2. **Isolate.** Bisect; see [gotchas](references/gotchas.md).
3. **Hypothesize.** One at a time.
4. **Fix with a regression test.**

## Rules
- Never skip the regression test.

## Definition of done
- [ ] Test passes
""")
