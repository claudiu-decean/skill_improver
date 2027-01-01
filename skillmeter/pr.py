"""Open a pull request that replaces a skill with an improved candidate.

Works in a temporary git worktree, so the user's checkout, branch and uncommitted work are never
touched. Step markers are stripped before commit: they are a measurement aid, not skill content.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import items as items_mod

IGNORE = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".DS_Store")


def _git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def open_pr(skill_dir: Path, candidate: Path, report: Path, title: str | None = None,
            base: str | None = None, trailers: list[str] | None = None, draft: bool = False,
            dry_run: bool = False, push: bool = True) -> str:
    skill_dir, candidate = skill_dir.resolve(), candidate.resolve()
    repo = Path(_git(skill_dir, "rev-parse", "--show-toplevel"))
    rel = skill_dir.relative_to(repo)
    name = skill_dir.name
    base = base or _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if _git(repo, "status", "--porcelain", "--", str(rel)):
        raise SystemExit(f"{rel} has uncommitted changes in {repo}; commit or stash them first")
    branch = f"skill-improver/{name}-{time.strftime('%Y%m%d-%H%M%S')}"
    wt = Path(tempfile.mkdtemp(prefix="skill-pr-"))
    shutil.rmtree(wt)
    _git(repo, "worktree", "add", "-q", "-b", branch, str(wt), base)
    keep_branch = False
    try:
        target = wt / rel
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(candidate, target, ignore=IGNORE)
        md = target / "SKILL.md"
        md.write_text(items_mod.strip_markers(md.read_text(encoding="utf-8")), encoding="utf-8")
        _git(wt, "add", "-A", "--", str(rel))
        diff = _git(wt, "diff", "--cached", "--stat")
        if not diff:
            raise SystemExit("candidate is identical to the current skill; nothing to propose")
        if dry_run:
            return f"[dry run] would open PR from {branch} onto {base}:\n{diff}\n{_git(wt, 'diff', '--cached')}"
        title = title or f"improve({name}): measured skill improvement"
        msg = title + "\n\n" + f"Proposed by skill_improver. Evidence: see PR description.\n"
        if trailers:
            msg += "\n" + "\n".join(trailers) + "\n"
        _git(wt, "commit", "-q", "-m", msg)
        keep_branch = True
        if not push:
            return f"committed on local branch {branch} (not pushed)"
        _git(wt, "push", "-q", "-u", "origin", branch)
        cmd = ["gh", "pr", "create", "--base", base, "--head", branch, "--title", title, "--body-file", str(report)]
        if draft:
            cmd.append("--draft")
        proc = subprocess.run(cmd, cwd=wt, capture_output=True, text=True)
        if proc.returncode != 0:
            raise SystemExit(f"gh pr create failed (branch {branch} is pushed): {proc.stderr.strip()}")
        return proc.stdout.strip()
    finally:
        _git(repo, "worktree", "remove", "--force", str(wt), check=False)
        if not keep_branch:  # dry run or nothing to propose: leave no trace in the repo
            _git(repo, "branch", "-D", branch, check=False)
