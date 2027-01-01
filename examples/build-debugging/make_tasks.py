"""Generate tasks.json: 16 small bugs with hidden behavior checks. Run with --verify to prove that
each bug fails its check and the reference fix passes. Reference fixes never reach the probe."""
import json, shlex, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).parent
RUNNER = '''import importlib, glob, sys, traceback
failed = 0
for f in glob.glob("test_*.py"):
    m = importlib.import_module(f[:-3])
    for n in dir(m):
        if n.startswith("test_"):
            try:
                getattr(m, n)()
            except Exception:
                failed += 1
                print("FAILED", f, n); traceback.print_exc()
print("failed:", failed)
sys.exit(1 if failed else 0)
'''
# id, split, prompt, module, buggy, fixed, visible test body, hidden assertions
T = []
def task(*a): T.append(a)

task("empty-cart", "dev", "The cart total is wrong, see the tests. Fix it.", "cart",
"def total(prices, discount=0):\n    s = 0\n    for i in range(1, len(prices)):\n        s += prices[i]\n    return round(s * (1 - discount / 100), 2)\n",
"def total(prices, discount=0):\n    return round(sum(prices) * (1 - discount / 100), 2)\n",
"def test_total():\n    assert total([10, 20, 30]) == 60\n",
"assert total([5]) == 5; assert total([]) == 0; assert total([10, 10], 50) == 10")

task("blank-parse", "dev", "first_initial crashes for some users in production. Find the root cause and fix it; a blank name should give an empty string.", "names",
"def first_initial(name):\n    return name.split()[0][0].upper()\n",
"def first_initial(name):\n    p = name.split()\n    return p[0][0].upper() if p else ''\n",
"def test_initial():\n    assert first_initial('ada lovelace') == 'A'\n",
"assert first_initial('') == ''; assert first_initial('   ') == ''; assert first_initial(' bob') == 'B'")

task("mutable-default", "dev", "add_tag returns tags from earlier calls. Fix it.", "tags",
"def add_tag(tag, tags=[]):\n    tags.append(tag)\n    return tags\n",
"def add_tag(tag, tags=None):\n    return (tags or []) + [tag]\n",
"def test_add():\n    assert 'a' in add_tag('a')\n",
"assert add_tag('x') == ['x']; assert add_tag('y') == ['y']; assert add_tag('z', ['q']) == ['q', 'z']")

task("page-count", "dev", "Pagination drops the last items. Fix it.", "pages",
"def page_count(n, size):\n    return n // size\n\ndef page(items, num, size):\n    return items[(num - 1) * size:num * size]\n",
"def page_count(n, size):\n    return -(-n // size)\n\ndef page(items, num, size):\n    return items[(num - 1) * size:num * size]\n",
"def test_pages():\n    assert page_count(10, 3) == 4\n",
"assert page_count(9, 3) == 3; assert page_count(0, 3) == 0; assert page_count(1, 3) == 1")

task("median-even", "dev", "median is wrong for some inputs. Fix it.", "mstats",
"def median(xs):\n    return sorted(xs)[len(xs) // 2]\n",
"def median(xs):\n    s = sorted(xs); n = len(s)\n    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2\n",
"def test_median():\n    assert median([1, 2, 3, 4]) == 2.5\n",
"assert median([3, 1, 2]) == 2; assert median([4, 1]) == 2.5")

task("cache-key", "dev", "price() returns the wrong currency's price after the first call. Fix it.", "pricing",
"RATES = {'usd': 1, 'eur': 2}\n_cache = {}\n\ndef price(item_id, base, currency='usd'):\n    if item_id not in _cache:\n        _cache[item_id] = base * RATES[currency]\n    return _cache[item_id]\n",
"RATES = {'usd': 1, 'eur': 2}\n\ndef price(item_id, base, currency='usd'):\n    return base * RATES[currency]\n",
"def test_eur():\n    assert price(1, 10) == 10\n    assert price(1, 10, 'eur') == 20\n",
"assert price(7, 5, 'eur') == 10; assert price(7, 5) == 5; assert price(7, 6) == 6")

task("slug", "dev", "slugify produces double and trailing dashes. Fix it.", "slug",
"def slugify(t):\n    return ''.join(c if c.isalnum() else '-' for c in t.lower())\n",
"import re\n\ndef slugify(t):\n    return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')\n",
"def test_slug():\n    assert slugify('Hello, World!') == 'hello-world'\n",
"assert slugify('  a  --  b  ') == 'a-b'; assert slugify('!!!') == ''")

task("duration", "dev", "parse_duration('1h30m') gives the wrong number of seconds. Fix it.", "dur",
"import re\n\ndef parse_duration(s):\n    m = re.search(r'(\\d+)([hms])', s)\n    return int(m.group(1)) * {'h': 3600, 'm': 60, 's': 1}[m.group(2)]\n",
"import re\n\ndef parse_duration(s):\n    return sum(int(n) * {'h': 3600, 'm': 60, 's': 1}[u] for n, u in re.findall(r'(\\d+)([hms])', s))\n",
"def test_duration():\n    assert parse_duration('1h30m') == 5400\n",
"assert parse_duration('2m5s') == 125; assert parse_duration('1h1m1s') == 3661; assert parse_duration('45s') == 45")

task("merge-intervals", "dev", "merge() returns wrong results for some interval lists (input may be unsorted; overlapping or touching intervals must merge). Debug it.", "intervals",
"def merge(iv):\n    out = []\n    for a, b in iv:\n        if out and a < out[-1][1]:\n            out[-1] = (out[-1][0], b)\n        else:\n            out.append((a, b))\n    return out\n",
"def merge(iv):\n    out = []\n    for a, b in sorted(iv):\n        if out and a <= out[-1][1]:\n            out[-1] = (out[-1][0], max(out[-1][1], b))\n        else:\n            out.append((a, b))\n    return out\n",
"def test_nested():\n    assert merge([(1, 10), (2, 3)]) == [(1, 10)]\n",
"assert merge([(5, 6), (1, 2)]) == [(1, 2), (5, 6)]; assert merge([(1, 2), (2, 3)]) == [(1, 3)]; assert merge([]) == []")

task("balance", "dev", "Accounts can end up negative. Fix withdraw; it should raise ValueError for zero, negative or more-than-balance amounts.", "account",
"class Account:\n    def __init__(self, bal=0):\n        self.bal = bal\n\n    def withdraw(self, amt):\n        self.bal -= amt\n        return self.bal\n",
"class Account:\n    def __init__(self, bal=0):\n        self.bal = bal\n\n    def withdraw(self, amt):\n        if amt <= 0 or amt > self.bal:\n            raise ValueError(amt)\n        self.bal -= amt\n        return self.bal\n",
"def test_withdraw():\n    assert Account(10).withdraw(3) == 7\n",
"a = Account(10); assert a.withdraw(10) == 0\nfor bad in (1, -5, 0):\n    try:\n        a.withdraw(bad); raise SystemExit(1)\n    except ValueError:\n        pass\nassert a.bal == 0")

task("leap", "holdout", "is_leap is wrong for some years. Fix it.", "leap",
"def is_leap(y):\n    return y % 4 == 0\n",
"def is_leap(y):\n    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)\n",
"def test_1900():\n    assert not is_leap(1900)\n",
"assert is_leap(2000); assert is_leap(2024); assert not is_leap(2100); assert not is_leap(2023)")

task("csv-quoted", "holdout", "Rows whose fields contain commas are split wrongly. Fix parse_row.", "rows",
"def parse_row(line):\n    return line.split(',')\n",
"import csv\n\ndef parse_row(line):\n    return next(csv.reader([line]), [''])\n",
"def test_quoted():\n    assert parse_row('a,\"b,c\"') == ['a', 'b,c']\n",
"assert parse_row('\"x \"\"y\"\"\",2') == ['x \"y\"', '2']; assert parse_row('a,,b') == ['a', '', 'b']")

task("unique-order", "holdout", "unique() loses the original order of items. Fix it.", "uniq",
"def unique(xs):\n    return list(set(xs))\n",
"def unique(xs):\n    return list(dict.fromkeys(xs))\n",
"def test_order():\n    assert unique(['b', 'a', 'b', 'c']) == ['b', 'a', 'c']\n",
"assert unique([3, 1, 3, 2, 1]) == [3, 1, 2]; assert unique([]) == []")

task("retry", "holdout", "retry() gives up one attempt early and hides the real error. Fix it: after the last attempt the original exception must propagate.", "retry",
"def retry(fn, times):\n    for _ in range(times - 1):\n        try:\n            return fn()\n        except Exception:\n            pass\n    return None\n",
"def retry(fn, times):\n    for i in range(times):\n        try:\n            return fn()\n        except Exception:\n            if i == times - 1:\n                raise\n",
"def test_ok():\n    assert retry(lambda: 1, 2) == 1\n\ndef test_attempts():\n    calls = []\n    def f():\n        calls.append(1)\n        if len(calls) < 3:\n            raise KeyError('x')\n        return 'ok'\n    assert retry(f, 3) == 'ok'\n",
"def boom():\n    raise KeyError('k')\ntry:\n    retry(boom, 2); raise SystemExit(1)\nexcept KeyError:\n    pass\nassert retry(lambda: 5, 1) == 5")

task("word-freq", "holdout", "top_word counts 'The' and 'the,' as different words. Fix it; empty text should give an empty string.", "freq",
"from collections import Counter\n\ndef top_word(text):\n    return Counter(text.split(' ')).most_common(1)[0][0]\n",
"import re\nfrom collections import Counter\n\ndef top_word(text):\n    c = Counter(re.findall(r\"[a-z']+\", text.lower())).most_common(1)\n    return c[0][0] if c else ''\n",
"def test_top():\n    assert top_word('The cat saw the, dog. The end') == 'the'\n",
"assert top_word('a! A? b') == 'a'; assert top_word('') == ''")

task("age", "holdout", "age() is off by one before the birthday. Fix it.", "age",
"def age(born, today):\n    return today.year - born.year\n",
"def age(born, today):\n    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))\n",
"from datetime import date\n\ndef test_before():\n    assert age(date(2000, 6, 1), date(2020, 5, 31)) == 19\n",
"from datetime import date\nassert age(date(2000, 6, 1), date(2020, 6, 1)) == 20; assert age(date(2000, 2, 29), date(2021, 2, 28)) == 20")

def files(mod, code, test):
    imp = {"account": "Account"}.get(mod)
    names = imp or ", ".join(l.split("(")[0][4:] for l in code.splitlines() if l.startswith("def "))
    return {f"{mod}.py": code, f"test_{mod}.py": f"from {mod} import {names}\n\n{test}", "run_tests.py": RUNNER}, names

def build():
    tasks = []
    for tid, split, prompt, mod, bug, fix, test, hidden in T:
        fs, names = files(mod, bug, test)
        before = sum("assert" in l for l in fs[f"test_{mod}.py"].splitlines())
        tasks.append({"id": tid, "split": split,
                      "prompt": prompt + " (pytest is not installed: run tests with python3 run_tests.py)",
                      "files": fs, "checks": [
            {"type": "command", "label": "hidden behavior", "cmd": "python3 -c " + shlex.quote(f"from {mod} import {names}\n{hidden}")},
            {"type": "command", "label": "regression assert added and suite passes",
             "cmd": f"test $(cat test_*.py | grep -c assert) -gt {before} && python3 run_tests.py"}]})
    return {"skill": "build-debugging", "tasks": tasks}

def verify(data):
    bad = 0
    for t, spec in zip(data["tasks"], T):
        mod, fix = spec[3], spec[5]
        for label, override, want in (("bug", None, False), ("fix", fix, True)):
            d = Path(tempfile.mkdtemp())
            for n, c in t["files"].items():
                (d / n).write_text(c)
            if override:
                (d / f"{mod}.py").write_text(override)
                with open(d / f"test_{mod}.py", "a") as fh:
                    fh.write("\ndef test_regression():\n    assert True\n")
            got = [subprocess.run(c["cmd"], shell=True, cwd=d, capture_output=True).returncode == 0 for c in t["checks"]]
            if (want and not all(got)) or (not want and got[0]):
                bad += 1
                print("BAD", t["id"], label, got)
    print(f"verified {len(data['tasks'])} tasks, {bad} problems")
    return bad

if __name__ == "__main__":
    data = build()
    (HERE / "tasks.json").write_text(json.dumps(data, indent=1) + "\n")
    sys.exit(verify(data) if "--verify" in sys.argv else 0)
