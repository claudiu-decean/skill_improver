"""Split a SKILL.md into measurable items, add or strip step markers, and build ablations.

Items:
- steps  (S1..Sn): top-level numbered list entries, numbered across the whole body in order;
- sections (H1..Hn): `##`/`###` sections that hold no steps (rules, definition of done, ...);
- references (R1..Rn): files under references/ (or linked .md files next to SKILL.md);
- scripts (X1..Xn): files under scripts/.

Markers: an instrumented skill tags each step `[Sk]` and tells the agent to write `▶ Sk` on its own
line when it starts that step, and `▶ done` at the end. That costs about 3 output tokens per step
and lets the transcript be split by step.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

STEP_RE = re.compile(r"^(\d+)\.\s+(?:\[S\d+\]\s+)?(.*)$")
HEAD_RE = re.compile(r"^(#{2,3})\s+(.*)$")
TAG_RE = re.compile(r"\[S\d+\]\s+")
TELEMETRY_START = "<!-- skillmeter:telemetry -->"
TELEMETRY_END = "<!-- /skillmeter:telemetry -->"
TELEMETRY_NOTE = (
    f"{TELEMETRY_START}\n"
    "> Telemetry: when you start a step tagged `[Sk]`, first write `▶ Sk` on its own line "
    "(for example `▶ S2`). When the whole procedure is finished, write `▶ done`.\n"
    f"{TELEMETRY_END}\n"
)


def est_tokens(text: str) -> int:
    """Rough token estimate (about 4 characters per token for English prose and code)."""
    return max(1, (len(text) + 3) // 4) if text else 0


def split_frontmatter(text: str) -> tuple[str, str]:
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            cut = text.find("\n", end + 4)
            cut = len(text) if cut == -1 else cut + 1
            return text[:cut], text[cut:]
    return "", text


def frontmatter_fields(fm: str) -> dict:
    """Minimal YAML reader for name/description (handles `>-` folded blocks)."""
    out: dict = {}
    lines = fm.strip().strip("-").splitlines()
    key = None
    for line in lines:
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m and not line.startswith(" "):
            key, val = m.group(1), m.group(2).strip()
            out[key] = "" if val in (">-", ">", "|", "|-") else val.strip("'\"")
        elif key and line.startswith(" "):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def strip_markers(text: str) -> str:
    fm, body = split_frontmatter(text)
    s = body.find(TELEMETRY_START)
    if s != -1:
        e = body.find(TELEMETRY_END, s)
        if e != -1:
            e = body.find("\n", e)
            if s > 0 and body[s - 1] == "\n":
                s -= 1  # the blank line instrument_text put before the note
            body = body[:s] + body[(len(body) if e == -1 else e + 1):]
    body = "\n".join(TAG_RE.sub("", l, count=1) if STEP_RE.match(l) else l for l in body.split("\n"))
    return fm + body


def parse_skill(skill_dir) -> dict:
    """Return {name, description, body_tokens, items: [...]} for a skill folder."""
    skill_dir = Path(skill_dir)
    raw = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    text = strip_markers(raw)
    fm, body = split_frontmatter(text)
    fields = frontmatter_fields(fm)
    lines = body.split("\n")

    items: list[dict] = []
    # Steps and sections with their line spans (line numbers are within the body).
    heads = [(i, len(m.group(1)), m.group(2).strip()) for i, l in enumerate(lines) if (m := HEAD_RE.match(l))]
    steps = [(i, m.group(2).strip()) for i, l in enumerate(lines) if (m := STEP_RE.match(l))]
    bounds = sorted({i for i, _, _ in heads} | {i for i, _ in steps} | {len(lines)})

    def next_bound(i: int) -> int:
        return next(b for b in bounds if b > i)

    for k, (i, title) in enumerate(steps, 1):
        end = next_bound(i)
        span = "\n".join(lines[i:end])
        bold = re.match(r"\*\*(.+?)\*\*", title)
        items.append({"id": f"S{k}", "kind": "step", "title": (bold.group(1) if bold else title)[:80].rstrip(".:"),
                      "line": i, "end": end, "tokens": est_tokens(span)})

    step_lines = {i for i, _ in steps}
    h = 0
    for idx, (i, level, title) in enumerate(heads):
        end = next((j for j, lv, _ in heads[idx + 1:] if lv <= level), len(lines))
        if any(i < s < end for s in step_lines):
            continue
        h += 1
        span = "\n".join(lines[i:end])
        items.append({"id": f"H{h}", "kind": "section", "title": title[:80], "line": i, "end": end,
                      "tokens": est_tokens(span)})

    files: list[Path] = []
    for sub in ("references", "templates"):
        if (skill_dir / sub).is_dir():
            files += sorted(p for p in (skill_dir / sub).rglob("*") if p.is_file())
    for k, p in enumerate(files, 1):
        rel = p.relative_to(skill_dir).as_posix()
        items.append({"id": f"R{k}", "kind": "reference", "title": rel, "path": rel,
                      "tokens": est_tokens(p.read_text(encoding="utf-8", errors="replace")),
                      "linked": rel in body})
    if (skill_dir / "scripts").is_dir():
        for k, p in enumerate(sorted(q for q in (skill_dir / "scripts").rglob("*") if q.is_file()), 1):
            rel = p.relative_to(skill_dir).as_posix()
            items.append({"id": f"X{k}", "kind": "script", "title": rel, "path": rel, "linked": rel in body})

    return {"name": fields.get("name") or skill_dir.name, "description": fields.get("description", ""),
            "description_chars": len(fields.get("description", "")), "body_tokens": est_tokens(body),
            "body_lines": len(lines), "items": items}


def instrument_text(text: str) -> str:
    """Add step tags and the telemetry note. Idempotent."""
    text = strip_markers(text)
    fm, body = split_frontmatter(text)
    lines = body.split("\n")
    k = 0
    for i, l in enumerate(lines):
        m = STEP_RE.match(l)
        if m:
            k += 1
            lines[i] = f"{m.group(1)}. [S{k}] {m.group(2)}"
    if k == 0:
        return text
    # Put the note right after the first H1 title, or at the top of the body.
    at = next((i + 1 for i, l in enumerate(lines) if l.startswith("# ")), 0)
    lines[at:at] = ["", TELEMETRY_NOTE.rstrip("\n")]
    return fm + "\n".join(lines)


def ablate_text(text: str, item: dict) -> str:
    """Remove one step or section (by its body line span) from a clean SKILL.md."""
    text = strip_markers(text)
    fm, body = split_frontmatter(text)
    lines = body.split("\n")
    del lines[item["line"]:item["end"]]
    return fm + "\n".join(lines)


def scaffold_items(skill_dir, existing: dict | None = None) -> dict:
    """items.json content: parsed items plus objectives and checks, keeping ones already written."""
    info = parse_skill(skill_dir)
    old = {(it.get("id"), it.get("title")): it for it in (existing or {}).get("items", [])}
    old_by_title = {it.get("title"): it for it in (existing or {}).get("items", [])}
    out = []
    for it in info["items"]:
        prev = old.get((it["id"], it["title"])) or old_by_title.get(it["title"]) or {}
        entry = {"id": it["id"], "kind": it["kind"], "title": it["title"]}
        if it.get("path"):
            entry["path"] = it["path"]
        if it["kind"] == "step":
            entry["objective"] = prev.get("objective", f"TODO: what '{it['title']}' must achieve")
            entry["done_when"] = prev.get("done_when", [])
        out.append(entry)
    return {"skill": info["name"], "version": 1, "items": out}


def load_items(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
