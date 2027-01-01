#!/usr/bin/env python3
"""Validate this pack: frontmatter, sizes, links, and trigger evals. Exit 1 on any error.

Also usable on another pack: python3 scripts/validate.py --skills DIR [--evals DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from skillmeter import items  # noqa: E402

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\]\(([^)#\s]+)\)")
LISTING_BUDGET = 8000


def check_skill(d: Path) -> list[str]:
    errs = []
    text = (d / "SKILL.md").read_text(encoding="utf-8")
    fm, body = items.split_frontmatter(text)
    if not fm:
        return [f"{d.name}: no frontmatter"]
    f = items.frontmatter_fields(fm)
    name, desc = f.get("name", ""), f.get("description", "")
    if name != d.name:
        errs.append(f"{d.name}: name {name!r} differs from folder")
    if not NAME_RE.match(name) or len(name) > 64:
        errs.append(f"{d.name}: bad name")
    if not desc or len(desc) > 500 or "<" in desc or ">" in desc:
        errs.append(f"{d.name}: description must be 1-500 chars without < or > (is {len(desc)})")
    if not re.search(r"\bUse (when|for|to)\b", desc):
        errs.append(f"{d.name}: description lacks a 'Use when/for/to' trigger clause")
    if len(body.splitlines()) > 500:
        errs.append(f"{d.name}: body over 500 lines")
    if "## Definition of done" not in body:
        errs.append(f"{d.name}: no Definition of done")
    for md in [d / "SKILL.md", *d.glob("references/*.md")]:
        for link in LINK_RE.findall(md.read_text(encoding="utf-8")):
            if link.startswith(("http://", "https://", "mailto:")):
                continue
            if not (md.parent / link).exists():
                errs.append(f"{d.name}: broken link {link} in {md.relative_to(d)}")
            elif ".." in Path(link).parts:
                errs.append(f"{d.name}: link leaves the skill folder: {link}")
    return errs


def check_eval(path: Path, names: set[str]) -> list[str]:
    errs = []
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("skill") != path.stem:
        errs.append(f"{path.name}: skill field must be {path.stem}")
    if len(data.get("should_trigger", [])) < 3:
        errs.append(f"{path.name}: needs 3+ should_trigger prompts")
    near = [x for x in data.get("should_not_trigger", []) if x.get("expect")]
    if not near:
        errs.append(f"{path.name}: needs a near miss (should_not_trigger with expect)")
    for x in near:
        if x["expect"] not in names and ":" not in x["expect"]:
            errs.append(f"{path.name}: expect {x['expect']!r} is not a skill in this pack")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", default=str(ROOT / "skills"))
    ap.add_argument("--evals", default=str(ROOT / "evals"))
    a = ap.parse_args()
    skills = sorted(p for p in Path(a.skills).iterdir() if (p / "SKILL.md").is_file())
    names = {p.name for p in skills}
    errs: list[str] = []
    total_desc = 0
    for d in skills:
        errs += check_skill(d)
        total_desc += len(items.parse_skill(d)["description"])
        ev = Path(a.evals) / f"{d.name}.json"
        if not ev.exists():
            errs.append(f"{d.name}: no eval file {ev}")
        else:
            errs += check_eval(ev, names)
    if total_desc > LISTING_BUDGET:
        errs.append(f"descriptions total {total_desc} chars (> {LISTING_BUDGET})")
    for e in errs:
        print("ERROR", e)
    print(f"{len(skills)} skills, descriptions {total_desc} chars, {len(errs)} errors")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
