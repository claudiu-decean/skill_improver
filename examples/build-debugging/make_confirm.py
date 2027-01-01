"""12 fresh confirmation tasks (confirm.json), never seen while choosing candidate c1."""
import json, sys
import make_tasks as m

m.T.clear()
def task(tid, prompt, mod, bug, fix, test, hidden):
    m.task(tid, "holdout", prompt, mod, bug, fix, test, hidden)

task("clamp", "clamp returns wrong values outside the range. Fix it.", "clamp",
"def clamp(x, lo, hi):\n    return max(hi, min(x, lo))\n",
"def clamp(x, lo, hi):\n    return max(lo, min(x, hi))\n",
"def test_high():\n    assert clamp(15, 0, 10) == 10\n",
"assert clamp(-3, 0, 10) == 0; assert clamp(5, 0, 10) == 5")

task("vowels", "count_vowels misses some vowels; it should count a, e, i, o, u in any case. Fix it.", "vowels",
"def count_vowels(s):\n    return sum(c in 'aeio' for c in s)\n",
"def count_vowels(s):\n    return sum(c in 'aeiou' for c in s.lower())\n",
"def test_u():\n    assert count_vowels('unit') == 2\n",
"assert count_vowels('AEIOU') == 5; assert count_vowels('') == 0")

task("flatten", "flatten only flattens one level; it should flatten lists nested to any depth. Fix it.", "flat",
"def flatten(xs):\n    out = []\n    for x in xs:\n        out.extend(x if isinstance(x, list) else [x])\n    return out\n",
"def flatten(xs):\n    out = []\n    for x in xs:\n        out.extend(flatten(x) if isinstance(x, list) else [x])\n    return out\n",
"def test_deep():\n    assert flatten([1, [2, [3]]]) == [1, 2, 3]\n",
"assert flatten([[[[4]]], 5]) == [4, 5]; assert flatten([]) == []; assert flatten(['ab', ['cd']]) == ['ab', 'cd']")

task("average", "average crashes on an empty list; it should return 0.0 then. Fix it.", "avg",
"def average(xs):\n    return sum(xs) / len(xs)\n",
"def average(xs):\n    return sum(xs) / len(xs) if xs else 0.0\n",
"def test_avg():\n    assert average([2, 4]) == 3\n\ndef test_empty():\n    assert average([]) == 0.0\n",
"assert average([]) == 0.0; assert average([1, 2]) == 1.5")

task("roman", "to_int mishandles Roman numerals such as IV and XC. Fix it.", "roman",
"V = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100}\n\ndef to_int(s):\n    return sum(V[c] for c in s)\n",
"V = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100}\n\ndef to_int(s):\n    t = 0\n    for i, c in enumerate(s):\n        t += -V[c] if i + 1 < len(s) and V[s[i + 1]] > V[c] else V[c]\n    return t\n",
"def test_iv():\n    assert to_int('IV') == 4\n",
"assert to_int('XC') == 90; assert to_int('XIV') == 14; assert to_int('III') == 3")

task("chunks", "chunk drops the final partial chunk. Fix it.", "chunks",
"def chunk(xs, n):\n    return [xs[i * n:(i + 1) * n] for i in range(len(xs) // n)]\n",
"def chunk(xs, n):\n    return [xs[i:i + n] for i in range(0, len(xs), n)]\n",
"def test_partial():\n    assert chunk([1, 2, 3], 2) == [[1, 2], [3]]\n",
"assert chunk([], 2) == []; assert chunk([1, 2], 2) == [[1, 2]]; assert chunk([1], 5) == [[1]]")

task("palindrome", "is_palindrome should ignore case, spaces and punctuation, but does not. Fix it.", "pal",
"def is_palindrome(s):\n    return s == s[::-1]\n",
"def is_palindrome(s):\n    t = [c for c in s.lower() if c.isalnum()]\n    return t == t[::-1]\n",
"def test_phrase():\n    assert is_palindrome('A man, a plan, a canal: Panama')\n",
"assert is_palindrome(''); assert not is_palindrome('ab'); assert is_palindrome('No lemon, no melon')")

task("discount", "apply_discounts should apply each percentage one after another, not add them up. Fix it.", "disc",
"def apply_discounts(price, percents):\n    return round(price * (1 - sum(percents) / 100), 2)\n",
"def apply_discounts(price, percents):\n    for p in percents:\n        price *= 1 - p / 100\n    return round(price, 2)\n",
"def test_two():\n    assert apply_discounts(100, [10, 10]) == 81\n",
"assert apply_discounts(100, []) == 100; assert apply_discounts(100, [50, 50, 50]) == 12.5")

task("version", "is_newer compares version strings wrongly, for example 1.10 against 1.9. Versions have dot-separated integers. Fix it.", "ver",
"def is_newer(a, b):\n    return a > b\n",
"def is_newer(a, b):\n    return [int(x) for x in a.split('.')] > [int(x) for x in b.split('.')]\n",
"def test_ten():\n    assert is_newer('1.10', '1.9')\n",
"assert not is_newer('1.2', '1.2'); assert is_newer('10.0', '9.9'); assert not is_newer('2.0', '11.0')")

task("invert", "invert loses keys when several share a value; each value should map to a sorted list of its keys. Fix it.", "inv",
"def invert(d):\n    return {v: k for k, v in d.items()}\n",
"def invert(d):\n    out = {}\n    for k in sorted(d):\n        out.setdefault(d[k], []).append(k)\n    return out\n",
"def test_shared():\n    assert invert({'a': 1, 'b': 1}) == {1: ['a', 'b']}\n",
"assert invert({}) == {}; assert invert({'z': 2, 'a': 2, 'm': 3}) == {2: ['a', 'z'], 3: ['m']}")

task("caesar", "shift mangles letters near the end of the alphabet; lowercase letters should wrap around and other characters stay as they are. Fix it.", "cipher",
"def shift(s, n):\n    return ''.join(chr(ord(c) + n) if c.islower() else c for c in s)\n",
"def shift(s, n):\n    return ''.join(chr((ord(c) - 97 + n) % 26 + 97) if c.islower() else c for c in s)\n",
"def test_wrap():\n    assert shift('xyz', 3) == 'abc'\n",
"assert shift('abc', -1) == 'zab'; assert shift('a b!', 1) == 'b c!'; assert shift('a', 27) == 'b'")

task("overlap", "overlaps says back-to-back bookings clash. Bookings are half-open (start, end) pairs, so one ending when the other starts is fine. Fix it.", "book",
"def overlaps(a, b):\n    return a[0] <= b[1] and b[0] <= a[1]\n",
"def overlaps(a, b):\n    return a[0] < b[1] and b[0] < a[1]\n",
"def test_adjacent():\n    assert not overlaps((1, 2), (2, 3))\n",
"assert not overlaps((2, 3), (1, 2)); assert overlaps((1, 5), (2, 3)); assert overlaps((1, 3), (2, 4))")

if __name__ == "__main__":
    data = m.build()
    (m.HERE / "confirm.json").write_text(json.dumps(data, indent=1) + "\n")
    sys.exit(m.verify(data) if "--verify" in sys.argv else 0)
