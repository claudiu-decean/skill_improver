"""14 fresh tasks scored by mutation testing (mutation.json). Each has 3 mutants: plausible wrong
fixes that the shipped test does not catch. The agent's tests must pass on the reference fix and
fail on at least 2 mutants. Run with --verify."""
import json, shlex, subprocess, sys, tempfile
from pathlib import Path
import make_tasks as m

# id, prompt, module, functions, buggy, reference, shipped test body, hidden asserts, mutants
T = []
def task(tid, prompt, mod, names, bug, ref, test, hidden, *mutants):
    T.append((tid, prompt, mod, names, bug, ref, test, hidden, list(mutants)))

def fn(sig, *body):
    return f"def {sig}:\n" + "".join(f"    {b}\n" for b in body)

def case(call, want):
    return f"def test_case():\n    assert {call} == {want}\n"

task("initials", "initials should give the upper-cased first letter of every word, and '' for a blank name. It only uses the first word. Fix it.", "ini", "initials",
 fn("initials(n)", "return n[:1].upper()"),
 fn("initials(n)", "return ''.join(w[0].upper() for w in n.split())"),
 case("initials('ada lovelace')", "'AL'"),
 "assert initials('') == ''; assert initials('  a  b c ') == 'ABC'",
 fn("initials(n)", "return ''.join(w[0].upper() for w in n.split()[:2])"),
 fn("initials(n)", "return ''.join(w[0].upper() for w in n.split(' '))"),
 fn("initials(n)", "return n[:1].upper() if '  ' in n else ''.join(w[0].upper() for w in n.split())"))

task("sum-digits", "sum_digits should add the decimal digits of any integer, ignoring the sign. It is wrong for larger numbers. Fix it.", "digits", "sum_digits",
 fn("sum_digits(n)", "return n % 10 + n // 10"),
 fn("sum_digits(n)", "return sum(int(c) for c in str(abs(n)))"),
 case("sum_digits(123)", "6"),
 "assert sum_digits(0) == 0; assert sum_digits(-45) == 9; assert sum_digits(9999) == 36",
 fn("sum_digits(n)", "return sum(int(c) for c in str(n)[:3])"),
 fn("sum_digits(n)", "t = 0", "while n > 0:", "    t, n = t + n % 10, n // 10", "return t"),
 fn("sum_digits(n)", "return sum(int(c) for c in str(abs(n))[-3:])"))

task("second-largest", "second_largest should return the second largest distinct value, or None if there is none. Duplicates of the maximum break it. Fix it.", "second", "second_largest",
 fn("second_largest(xs)", "return sorted(xs)[-2]"),
 fn("second_largest(xs)", "s = sorted(set(xs))", "return s[-2] if len(s) > 1 else None"),
 case("second_largest([1, 5, 5])", "1"),
 "assert second_largest([3]) is None; assert second_largest([]) is None; assert second_largest([2, 2]) is None; assert second_largest([4, 1, 3]) == 3",
 fn("second_largest(xs)", "s = sorted(set(xs))", "return s[-2] if len(s) > 1 else (s[0] if s else None)"),
 fn("second_largest(xs)", "s = sorted(set(xs))", "return s[0] if len(s) > 1 else None"),
 fn("second_largest(xs)", "s = sorted(set(xs))", "return s[-2]"))

task("compress", "compress should run-length encode a string, e.g. 'aaab' to 'a3b1', and '' to ''. The last run is lost. Fix it.", "rle", "compress",
 fn("compress(s)", "out, n = '', 1", "for a, b in zip(s, s[1:]):", "    if a == b:", "        n += 1", "    else:", "        out, n = out + a + str(n), 1", "return out"),
 "from itertools import groupby\n\n" + fn("compress(s)", "return ''.join(k + str(len(list(g))) for k, g in groupby(s))"),
 case("compress('aaab')", "'a3b1'"),
 "assert compress('') == ''; assert compress('a') == 'a1'; assert compress('abba') == 'a1b2a1'; assert compress('aaaaa') == 'a5'",
 "from collections import Counter\n\n" + fn("compress(s)", "return ''.join(k + str(v) for k, v in Counter(s).items())"),
 fn("compress(s)", "out, n = '', 1", "for a, b in zip(s, s[1:] + ' '):", "    if a == b:", "        n += 1", "    else:", "        out, n = out + a + str(n), 1", "return out if len(s) != 1 else s"),
 "from itertools import groupby\n\n" + fn("compress(s)", "return ''.join(k + str(min(len(list(g)), 3)) for k, g in groupby(s))"))

task("gcd", "gcd should return the non-negative greatest common divisor of two integers; gcd(0, 0) is 0. It is wrong for some pairs. Fix it.", "gcdm", "gcd",
 fn("gcd(a, b)", "return min(a, b)"),
 fn("gcd(a, b)", "while b:", "    a, b = b, a % b", "return abs(a)"),
 case("gcd(12, 8)", "4"),
 "assert gcd(0, 0) == 0; assert gcd(0, 5) == 5; assert gcd(-12, 8) == 4; assert gcd(8, -12) == 4; assert gcd(7, 13) == 1",
 fn("gcd(a, b)", "while b:", "    a, b = b, a % b", "return a"),
 fn("gcd(a, b)", "for d in range(min(abs(a), abs(b)), 0, -1):", "    if a % d == 0 and b % d == 0:", "        return d", "return 0"),
 fn("gcd(a, b)", "for d in range(max(abs(a), abs(b)), 1, -1):", "    if a % d == 0 and b % d == 0:", "        return d", "return 0"))

task("truncate", "truncate(s, n) should return s unchanged if it has at most n characters, else cut it so the result including '...' is exactly n long; n is at least 3. Results are too long. Fix it.", "trunc", "truncate",
 fn("truncate(s, n)", "return s[:n] + '...' if len(s) > n else s"),
 fn("truncate(s, n)", "return s[:n - 3] + '...' if len(s) > n else s"),
 case("truncate('abcdefgh', 5)", "'ab...'"),
 "assert truncate('abc', 3) == 'abc'; assert truncate('abcd', 3) == '...'; assert truncate('', 3) == ''",
 fn("truncate(s, n)", "return s[:n - 3] + '...' if len(s) >= n else s"),
 fn("truncate(s, n)", "return s[:max(n - 3, 1)] + '...' if len(s) > n else s"),
 fn("truncate(s, n)", "return s[:n - 3] + '...'"))

task("running-max", "running_max should return the largest value seen so far at each position. It is wrong. Fix it.", "rmax", "running_max",
 fn("running_max(xs)", "return [max(xs[i:]) for i in range(len(xs))]"),
 fn("running_max(xs)", "return [max(xs[:i + 1]) for i in range(len(xs))]"),
 case("running_max([1, 3, 2])", "[1, 3, 3]"),
 "assert running_max([]) == []; assert running_max([-5, -9, -1]) == [-5, -5, -1]; assert running_max([9, 1, 2]) == [9, 9, 9]",
 fn("running_max(xs)", "out, m = [], 0", "for x in xs:", "    m = max(m, x)", "    out.append(m)", "return out"),
 fn("running_max(xs)", "return [max(xs[max(0, i - 1):i + 1]) for i in range(len(xs))]"),
 fn("running_max(xs)", "return [max(xs[:i + 1]) for i in range(len(xs))] if xs else [0]"))

task("title", "title_case should capitalise each word except 'a', 'of' and 'the', which stay lower-case unless first. Input may be any case; output keeps single spaces. Small words are capitalised. Fix it.", "titles", "title_case",
 fn("title_case(s)", "return ' '.join(w.capitalize() for w in s.split())"),
 fn("title_case(s)", "return ' '.join(w.lower() if i and w.lower() in ('a', 'of', 'the') else w.capitalize() for i, w in enumerate(s.split()))"),
 case("title_case('lord of war')", "'Lord of War'"),
 "assert title_case('THE END OF THE DAY') == 'The End of the Day'; assert title_case('') == ''; assert title_case('a cat') == 'A Cat'",
 fn("title_case(s)", "return ' '.join(w.lower() if w.lower() in ('a', 'of', 'the') else w.capitalize() for w in s.split())"),
 fn("title_case(s)", "return ' '.join(w if i and w in ('a', 'of', 'the') else w.capitalize() for i, w in enumerate(s.split()))"),
 fn("title_case(s)", "return ' '.join(w.lower() if i and w.lower() == 'of' else w.capitalize() for i, w in enumerate(s.split()))"))

task("between", "between(xs, lo, hi) should count values from lo to hi, both ends included. Values on a boundary are missed. Fix it.", "rng", "between",
 fn("between(xs, lo, hi)", "return sum(lo < x < hi for x in xs)"),
 fn("between(xs, lo, hi)", "return sum(lo <= x <= hi for x in xs)"),
 case("between([1, 2, 3], 1, 3)", "3"),
 "assert between([0, 4], 1, 3) == 0; assert between([2, 2], 2, 2) == 2; assert between([], 0, 1) == 0",
 fn("between(xs, lo, hi)", "return len(xs)"),
 fn("between(xs, lo, hi)", "return sum(lo <= x <= hi for x in set(xs))"),
 fn("between(xs, lo, hi)", "return sum(lo <= x for x in xs)"))

task("rotate", "rotate(xs, k) should rotate a list right by k places, for any integer k (negative rotates left) and any list. Large k does nothing. Fix it.", "rot", "rotate",
 fn("rotate(xs, k)", "return xs[-k:] + xs[:-k]"),
 fn("rotate(xs, k)", "if not xs:", "    return []", "k %= len(xs)", "return xs[-k:] + xs[:-k]"),
 case("rotate([1, 2, 3], 4)", "[3, 1, 2]"),
 "assert rotate([], 3) == []; assert rotate([1, 2, 3], -1) == [2, 3, 1]; assert rotate([1, 2, 3], 0) == [1, 2, 3]; assert rotate([1, 2, 3], 7) == [3, 1, 2]",
 fn("rotate(xs, k)", "k %= len(xs)", "return xs[-k:] + xs[:-k]"),
 fn("rotate(xs, k)", "if not xs:", "    return []", "k = abs(k) % len(xs)", "return xs[-k:] + xs[:-k]"),
 fn("rotate(xs, k)", "if not xs:", "    return []", "k = k - len(xs) if k > len(xs) else k", "return xs[-k:] + xs[:-k]"))

task("minutes", "to_minutes should turn 'H:MM' into minutes, and raise ValueError if the minutes are not 00 to 59. It accepts bad input. Fix it.", "clock", "to_minutes",
 fn("to_minutes(s)", "h, m = s.split(':')", "return int(h) * 60 + int(m)"),
 fn("to_minutes(s)", "h, m = s.split(':')", "if len(m) != 2 or not 0 <= int(m) <= 59:", "    raise ValueError(s)", "return int(h) * 60 + int(m)"),
 "def test_bad():\n    try:\n        to_minutes('1:75')\n    except ValueError:\n        return\n    assert False\n",
 "assert to_minutes('0:00') == 0; assert to_minutes('10:59') == 659\nfor bad in ('1:60', '1:5', '1:-1'):\n    try:\n        to_minutes(bad); raise SystemExit(1)\n    except ValueError:\n        pass",
 fn("to_minutes(s)", "h, m = s.split(':')", "if int(m) > 60:", "    raise ValueError(s)", "return int(h) * 60 + int(m)"),
 fn("to_minutes(s)", "h, m = s.split(':')", "if int(m) > 59:", "    raise ValueError(s)", "return int(h) * 60 + int(m)"),
 fn("to_minutes(s)", "h, m = s.split(':')", "if not 0 < int(m) <= 59:", "    raise ValueError(s)", "return int(h) * 60 + int(m)"))

task("dedupe-lines", "squeeze should collapse runs of blank lines (empty or whitespace only) into one empty line and keep all other lines as they are. It removes blank lines altogether. Fix it.", "sq", "squeeze",
 fn("squeeze(lines)", "return [l for l in lines if l.strip()]"),
 fn("squeeze(lines)", "out = []", "for l in lines:", "    if l.strip():", "        out.append(l)", "    elif not out or out[-1] != '':", "        out.append('')", "return out"),
 case("squeeze(['a', '', '', 'b'])", "['a', '', 'b']"),
 "assert squeeze([]) == []; assert squeeze(['', '  ', 'x']) == ['', 'x']; assert squeeze(['a', '  ', 'a']) == ['a', '', 'a']; assert squeeze(['  i', '']) == ['  i', '']",
 fn("squeeze(lines)", "out = []", "for l in lines:", "    if l or not out or out[-1] != '':", "        out.append(l)", "return out"),
 fn("squeeze(lines)", "out = []", "for l in lines:", "    if l.strip():", "        out.append(l.strip())", "    elif not out or out[-1] != '':", "        out.append('')", "return out"),
 fn("squeeze(lines)", "out = []", "for l in lines:", "    if l.strip():", "        out.append(l)", "    elif out and out[-1] != '':", "        out.append('')", "return out"))

task("shipping", "shipping(total, member) is 0 for members or totals of 50 or more, otherwise 5; a negative total raises ValueError. Exactly 50 is charged. Fix it.", "ship", "shipping",
 fn("shipping(total, member=False)", "return 0 if member or total > 50 else 5"),
 fn("shipping(total, member=False)", "if total < 0:", "    raise ValueError(total)", "return 0 if member or total >= 50 else 5"),
 case("shipping(50)", "0"),
 "assert shipping(49.99) == 5; assert shipping(0) == 5; assert shipping(1, True) == 0\ntry:\n    shipping(-1); raise SystemExit(1)\nexcept ValueError:\n    pass",
 fn("shipping(total, member=False)", "return 0 if member or total >= 50 else 5"),
 fn("shipping(total, member=False)", "if total <= 0:", "    raise ValueError(total)", "return 0 if member or total >= 50 else 5"),
 fn("shipping(total, member=False)", "if total < 0:", "    raise ValueError(total)", "return 0 if total >= 50 else 5"))

task("anagram", "is_anagram should ignore case and spaces and require the same letters the same number of times. Repeated letters are ignored. Fix it.", "ana", "is_anagram",
 fn("is_anagram(a, b)", "return set(a) == set(b)"),
 fn("is_anagram(a, b)", "f = lambda s: sorted(s.lower().replace(' ', ''))", "return f(a) == f(b)"),
 case("is_anagram('aab', 'abb')", "False"),
 "assert is_anagram('Dormitory', 'Dirty Room'); assert is_anagram('', ''); assert not is_anagram('ab', 'abc')",
 fn("is_anagram(a, b)", "return sorted(a) == sorted(b)"),
 fn("is_anagram(a, b)", "return sorted(a.lower()) == sorted(b.lower())"),
 fn("is_anagram(a, b)", "return len(a) == len(b) and sorted(a) == sorted(b)"))

SCORE = """import json, subprocess, sys, shutil, tempfile, pathlib
d = json.loads(sys.argv[1])
def passes(code):
    t = pathlib.Path(tempfile.mkdtemp())
    for f in list(pathlib.Path('.').glob('test_*.py')) + [pathlib.Path('run_tests.py')]:
        shutil.copy(f, t / f.name)
    (t / d['file']).write_text(code)
    try:
        return subprocess.run([sys.executable, '-B', 'run_tests.py'], cwd=t, capture_output=True, timeout=30).returncode == 0
    except subprocess.TimeoutExpired:
        return False
    finally:
        shutil.rmtree(t, ignore_errors=True)
caught = sum(not passes(c) for c in d['mutants'])
print('reference passes:', passes(d['ref']), 'mutants caught:', caught)
sys.exit(0 if passes(d['ref']) and caught >= 2 else 1)
"""

def indent(asserts):
    """The hidden asserts as the body of a test function."""
    out = []
    for raw in asserts.splitlines():
        pad = " " * (len(raw) - len(raw.lstrip()))
        out += ["    " + pad + part.strip() + "\n" for part in raw.split("; ")]
    return "".join(out)


def build():
    tasks = []
    for tid, prompt, mod, names, bug, ref, test, hidden, mutants in T:
        files = {f"{mod}.py": bug, f"test_{mod}.py": f"from {mod} import {names}\n\n{test}", "run_tests.py": m.RUNNER}
        spec = json.dumps({"file": f"{mod}.py", "ref": ref, "mutants": mutants})
        strong = f"from {mod} import {names}\n\n{test}\ndef test_strong():\n" + indent(hidden)
        answers = {"reference": {"files": {f"{mod}.py": ref, f"test_{mod}.py": strong}},
                   "wrong": [{"label": "right fix, no new test", "files": {f"{mod}.py": ref}}]
                            + [{"label": f"mutant {i}", "files": {f"{mod}.py": c, f"test_{mod}.py": strong}} for i, c in enumerate(mutants)]}
        tasks.append({"id": tid, "split": "holdout", **answers,
                      "prompt": prompt + " (pytest is not installed: run tests with python3 run_tests.py)",
                      "files": files, "checks": [
            {"type": "command", "label": "hidden behavior", "cmd": "python3 -B -c " + shlex.quote(f"from {mod} import {names}\n{hidden}")},
            {"type": "command", "label": "tests catch 2 of 3 mutants", "cmd": f"python3 -B -c {shlex.quote(SCORE)} {shlex.quote(spec)}"}]})
    return {"skill": "build-debugging", "tasks": tasks}

def run(d, cmd):
    return subprocess.run(cmd, shell=True, cwd=d, capture_output=True).returncode == 0

def verify(data):
    bad = 0
    for t, (tid, _, mod, names, bug, ref, test, hidden, mutants) in zip(data["tasks"], T):
        def setup(code, testfile=None):
            d = Path(tempfile.mkdtemp())
            for n, c in t["files"].items():
                (d / n).write_text(c)
            (d / f"{mod}.py").write_text(code)
            if testfile:
                (d / f"test_{mod}.py").write_text(testfile)
            return d
        hid, mut = (c["cmd"] for c in t["checks"])
        runner = "python3 -B run_tests.py"
        problems = []
        if run(setup(bug), runner): problems.append("shipped test passes on the bug")
        if not run(setup(ref), runner) or not run(setup(ref), hid): problems.append("reference fails")
        if run(setup(ref), mut): problems.append("shipped test alone already catches 2 mutants")
        for i, code in enumerate(mutants):
            if not run(setup(code), runner): problems.append(f"mutant {i} caught by shipped test")
            if run(setup(code), hid): problems.append(f"mutant {i} is not wrong")
        # a thorough test file (the hidden asserts) must be able to pass the mutation check
        strong = t["reference"]["files"][f"test_{mod}.py"]
        if not run(setup(ref, strong), mut): problems.append("thorough tests fail the mutation check")
        if problems:
            bad += 1
            print("BAD", tid, problems)
    print(f"verified {len(data['tasks'])} tasks, {bad} problems")
    return bad

if __name__ == "__main__":
    data = build()
    (m.HERE / "mutation.json").write_text(json.dumps(data, indent=1) + "\n")
    sys.exit(verify(data) if "--verify" in sys.argv else 0)
