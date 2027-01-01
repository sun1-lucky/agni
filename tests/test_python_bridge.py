import unittest

from helpers import run


class PythonBridge(unittest.TestCase):
    def test_stdlib_module(self):
        out, _, code = run('let m = python("math")\nprint(m.gcd(84, 36), m.factorial(10), m.sqrt(16))')
        self.assertEqual((out, code), ("12 3628800 4\n", 0))

    def test_named_inputs_and_callbacks(self):
        out, _, code = run('let b = python("builtins")\nprint(b.sorted([3, 1, 2], key=fn(x) { return -x }, reverse=false))')
        self.assertEqual(out, "[3, 2, 1]\n")

    def test_objects_stay_python(self):
        src = 'let c = python("collections")\nlet k = c.Counter("banana")\nprint(k["a"], len(k))\nk["z"] = 5\nprint(k["z"])'
        out, _, code = run(src)
        self.assertEqual((out, code), ("3 3\n5\n", 0))

    def test_operators_on_python_objects(self):
        out, _, code = run('let f = python("fractions")\nlet h = f.Fraction(1, 2)\nprint(h + h == 1, h * 4)')
        self.assertEqual(out, "true 2\n")

    def test_map_dot_access(self):
        out, _, _ = run('let p = {"name": "Agni", "year": 2027}\nprint(p.name, p.year)')
        self.assertEqual(out, "Agni 2027\n")

    def test_python_errors_are_catchable(self):
        out, _, code = run('let m = python("math")\ntry { m.sqrt(-1) } catch err { print("caught") }')
        self.assertEqual((out, code), ("caught\n", 0))

    def test_missing_library_hint(self):
        out, err, code = run('python("surely_not_a_real_lib_42")')
        self.assertEqual(code, 1)
        self.assertIn("pip install surely_not_a_real_lib_42", err)

    def test_units_and_secrets_are_protected(self):
        _, err, code = run('let m = python("math")\nprint(m.sqrt(4 km))')
        self.assertEqual(code, 1); self.assertIn("units", err)
        _, err, code = run('let j = python("json")\nsecret let k = "x"\nprint(j.dumps(k))')
        self.assertEqual(code, 1); self.assertIn("secret", err)

    def test_loop_over_python_iterable(self):
        out, _, _ = run('let it = python("itertools")\nfor p in it.permutations([1, 2]) { print(p) }')
        self.assertEqual(out, "[1, 2]\n[2, 1]\n")


if __name__ == "__main__":
    unittest.main()
