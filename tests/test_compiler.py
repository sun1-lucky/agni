import os
import random
import subprocess
import tempfile
import unittest

from helpers import run, ROOT

from agni.compiler import compile_source, build, find_cc
from agni.errors import AgniError, Unsupported

HAVE_CC = find_cc() is not None


def compile_run(src):
    c = compile_source(src, "<test>")
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "prog.exe" if os.name == "nt" else "prog")
        build(c, exe)
        r = subprocess.run([exe], capture_output=True, text=True, timeout=60)
        return r.stdout, r.stderr, r.returncode


SAME = [
    'print(384400 km / 3 day to km/h)',
    'print(1200 kg * 9.81 m/s^2 to N, 1.52 AU to km)',
    'print(0.1 + 0.2 == 0.3, 7 / 2, -7 % 3, 7 % -3, 2 ** 10, 2.5 * 4)',
    'let x = 5\nx += 3\nx *= 2\nprint(x, x > 10, not true, true and false)',
    'fn fib(n) { if n < 2 { return n }\n return fib(n - 1) + fib(n - 2) }\nprint(fib(20))',
    'fn f(x) requires x > 0 ensures result > x { return x * 2 }\nprint(f(3), f(1.5))',
    'let t = 0\nfor i in range(10, 0, -2) { t += i }\nprint(t)',
    'let i = 0\nlet s = 0\nwhile true { i += 1\n if i > 9 { break }\n if i % 3 == 0 { continue }\n s += i }\nprint(s)',
    'secret let k = "abc"\nprint("key:", k, k == "abc", k != "x")',
    'print(round(3.14159, 2), round(2.5), sqrt(16 m^2), abs(-3), abs(-2.5 km), floor(2.7), ceil(2.1))',
    'print(min(3, 4), max(2.5 km, 1 km), relu(-1.5), round(sigmoid(0), 2))',
    'unit usd\nlet price = 2.5 usd\nprint(price * 4)',
    'fn hello(name) { print("hi", name) }\nhello("agni")',
    'let a = 1\nif a == 1 { print("one") } else if a == 2 { print("two") } else { print("many") }',
    'print(1.5 km to m, 90 min to h, 1e-3)',
]


@unittest.skipUnless(HAVE_CC, "no C compiler (install clang/gcc or `pip install ziglang`)")
class CompiledMatchesInterpreter(unittest.TestCase):
    def test_same_output(self):
        for src in SAME:
            o1, e1, c1 = run(src)
            o2, e2, c2 = compile_run(src)
            self.assertEqual((o1, c1), (o2, c2), "\n" + src + "\n" + e1 + e2)

    def test_random_integer_maths(self):
        rnd = random.Random(42)
        progs = []
        for _ in range(40):
            def term(depth=0):
                if depth > 2 or rnd.random() < 0.3:
                    return str(rnd.randint(-20, 20))
                op = rnd.choice(["+", "-", "*", "%"])
                right = term(depth + 1)
                if op == "%" and right.strip("()-") in ("0",):
                    right = "7"
                return "(%s %s %s)" % (term(depth + 1), op, right)
            progs.append("print(%s)" % term())
        src = "\n".join(progs)
        o1, e1, c1 = run(src)
        o2, e2, c2 = compile_run(src)
        self.assertEqual((o1, c1), (o2, c2), e1 + e2)

    def test_runtime_checks(self):
        for src, msg in (('let z = 0\nprint(5 / z)', "Division by zero"),
                         ('let b = 3000000000000000000\nprint(b * 10)', "too big"),
                         ('fn f(x) requires x > 0 { return x }\nf(-1)', "Contract broken"),
                         ('assert(1 == 2, "nope")', "Check failed: nope")):
            o, e, c = compile_run(src)
            self.assertEqual(c, 1, src)
            self.assertIn(msg, e, src)

    def test_speed_example_builds(self):
        with open(os.path.join(ROOT, "examples", "primes.agni")) as fh:
            o, e, c = compile_run(fh.read())
        self.assertEqual(o, "Primes: 25997\n")


class CompileTimeChecks(unittest.TestCase):
    def test_unit_error_at_compile_time(self):
        with self.assertRaises(AgniError) as cm:
            compile_source('let a = 5 km\nif false { let b = a + 3 s }')
        self.assertIn("Unit mismatch", cm.exception.msg)
        self.assertEqual(cm.exception.line, 2)

    def test_type_change_blocked(self):
        with self.assertRaises(AgniError):
            compile_source('let a = 5 km\na = 3 s')

    def test_unsupported_is_clear(self):
        with self.assertRaises(Unsupported) as cm:
            compile_source('let a = [1, 2]')
        self.assertIn("Lists", cm.exception.msg)


if __name__ == "__main__":
    unittest.main()
