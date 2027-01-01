import io
import os
import subprocess
import sys
import tempfile
import unittest

from helpers import ROOT


def agni(*args, stdin=None):
    env = dict(os.environ, PYTHONPATH=ROOT)
    r = subprocess.run([sys.executable, "-m", "agni"] + list(args), capture_output=True, text=True,
                       input=stdin, env=env, timeout=120)
    return r.stdout, r.stderr, r.returncode


class CLI(unittest.TestCase):
    def test_version(self):
        o, e, c = agni("--version")
        self.assertIn("agni 1.", o)

    def test_run_and_args(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.agni")
            with open(p, "w") as fh:
                fh.write('print("args:", args())\n')
            o, e, c = agni(p, "x", "y")
            self.assertEqual((o, c), ('args: ["x", "y"]\n', 0))
            o, e, c = agni("run", p)
            self.assertEqual(c, 0)

    def test_run_fast(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f.agni")
            with open(p, "w") as fh:
                fh.write('fn sq(x) { return x * x }\nlet t = 0\nfor i in range(1000) { t += sq(i) }\nprint(t)\n')
            env_cache = os.path.join(d, "cache")
            os.environ["AGNI_CACHE"] = env_cache
            try:
                o, e, c = agni("run", "--fast", p)
                self.assertEqual((o, c), ("332833500\n", 0), e)
                # something --fast can't compile falls back to the interpreter with a note
                q = os.path.join(d, "g.agni")
                with open(q, "w") as fh:
                    fh.write('let m = python("math")\nprint(m.gcd(12, 18))\n')
                o, e, c = agni("run", "--fast", q)
                self.assertEqual((o, c), ("6\n", 0))
                self.assertIn("interpreter", e)
            finally:
                del os.environ["AGNI_CACHE"]

    def test_missing_file(self):
        o, e, c = agni("nope.agni")
        self.assertEqual(c, 2)
        self.assertIn("Can't open", e)

    def test_check(self):
        with tempfile.TemporaryDirectory() as d:
            good, bad = os.path.join(d, "g.agni"), os.path.join(d, "b.agni")
            with open(good, "w") as fh:
                fh.write("let x = 5 km\nprint(x)\n")
            with open(bad, "w") as fh:
                fh.write("let x = 5 km\nif false { print(x + 2 s) }\n")
            self.assertEqual(agni("check", good)[2], 0)
            o, e, c = agni("check", bad)
            self.assertEqual(c, 1)
            self.assertIn("line 2", e)

    def test_repl(self):
        o, e, c = agni("repl", stdin='let x = 2 km\nx * 3\nfn f(a) {\n return a + 1\n}\nf(1)\nnope\n:quit\n')
        self.assertIn("6 km", o)
        self.assertIn("2\n", o)
        self.assertIn("'nope' doesn't exist yet", o)
        self.assertEqual(c, 0)

    def test_build_c_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.agni")
            with open(p, "w") as fh:
                fh.write('print(1 + 1)\n')
            o, e, c = agni("build", p, "--c-only")
            self.assertEqual(c, 0, e)
            self.assertTrue(os.path.exists(os.path.join(d, "a.c")))


if __name__ == "__main__":
    unittest.main()
