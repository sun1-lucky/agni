import os
import random
import tempfile
import unittest

from helpers import run, out_of, ROOT


def _read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


class Units(unittest.TestCase):
    def test_speed(self):
        self.assertEqual(out_of('print(384400 km / 3 day to km/h)'), "5338.8888888889 km/h\n")

    def test_literal_division_by_number(self):
        self.assertEqual(out_of('print(10 km / 2 to km)'), "5 km\n")

    def test_units_in_literals(self):
        self.assertEqual(out_of('print(1200 kg * 9.81 m/s^2 to N)'), "11772 N\n")
        self.assertEqual(out_of('print(1200 kg * 9.81 m / s / s)'), "11772 N\n")

    def test_multiply_by_variable_named_like_unit(self):
        self.assertEqual(out_of('let g = 2\nprint(3 kg * g)'), "6 kg\n")

    def test_unit_not_taken_from_next_line(self):
        self.assertEqual(out_of('let s = 0\nlet x = 5\ns = x + 1\nprint(s)'), "6\n")

    def test_mismatch(self):
        o, e, c = run('let x = 5 km + 3 s')
        self.assertEqual(c, 1)
        self.assertIn("Unit mismatch: can't add m and s", e)
        self.assertIn("line 1", e)

    def test_conversion_error(self):
        o, e, c = run('print(5 km to kg)')
        self.assertIn("Can't convert m into kg", e)

    def test_custom_units(self):
        o = out_of('unit usd\nunit btc\nlet r = 90000 usd/btc\nprint(0.5 btc * r)\nunit ft2 = 0.092903 m^2\nprint(100 ft2 to ft2)')
        self.assertEqual(o, "45000 usd\n100 ft2\n")
        o, e, c = run('unit usd\nunit eur\nprint(1 usd + 1 eur)')
        self.assertIn("can't add usd and eur", e)

    def test_compare_with_plain_zero(self):
        self.assertEqual(out_of('print(5 coin > 0, 0 == 0 m)'), "true true\n")

    def test_sqrt_units(self):
        self.assertEqual(out_of('print(sqrt(9 m^2))'), "3 m\n")

    def test_prefixes(self):
        self.assertEqual(out_of('print(1500 mm to m, 90 min to h, 1 kWh to MJ)'), "1.5 m 1.5 h 3.6 MJ\n")


class ExactMaths(unittest.TestCase):
    def test_point_one(self):
        self.assertEqual(out_of('print(0.1 + 0.2 == 0.3, 0.1 + 0.2)'), "true 0.3\n")

    def test_money(self):
        self.assertEqual(out_of('let t = 0 coin\nfor i in range(10) { t += 0.10 coin }\nprint(t == 1 coin)'), "true\n")

    def test_mod_sign(self):
        self.assertEqual(out_of('print(-7 % 3, 7 % -3, 7.5 % 2)'), "2 -2 1.5\n")

    def test_big_power(self):
        self.assertEqual(out_of('print(2 ** 100)'), "1267650600228229401496703205376\n")
        o, e, c = run('print(2 ** 10000000)')
        self.assertEqual(c, 1)
        self.assertIn("too big", e)

    def test_division_by_zero(self):
        o, e, c = run('print(1 / 0)')
        self.assertIn("Division by zero", e)

    def test_rounding(self):
        self.assertEqual(out_of('print(round(2.5), round(-2.5), round(3.14159, 2), floor(-1.5), ceil(1.2))'),
                         "3 -3 3.14 -2 2\n")
        self.assertEqual(out_of('print(fixed(12.5 coin, 2))'), "12.50 coin\n")


class Secrets(unittest.TestCase):
    def test_masked(self):
        self.assertEqual(out_of('secret let k = "abc"\nprint(k, "x" + k, [k])'), "****** ****** [******]\n")

    def test_compare(self):
        self.assertEqual(out_of('secret let k = "abc"\nprint(k == "abc", k != "abc")'), "true false\n")

    def test_no_leaks(self):
        for code in ('len(k)', 'k[0]', 'str(k)', 'if k { }', 'write_file("x.txt", k)', 'to_json([k])',
                     'for c in k { }', 'split(k, "")', 'join([k], "")', 'reveal(k)', 'upper(k)'):
            o, e, c = run('secret let k = "abc"\n' + code)
            self.assertEqual(c, 1, code)
            self.assertNotIn("abc", o + e, code)

    def test_hash_and_token(self):
        o = out_of('secret let k = "abc"\nprint(hash(k))\nprint(random_token(8))')
        self.assertEqual(o, "ba7816bf8f01cfea\n******\n")


class Contracts(unittest.TestCase):
    def test_requires(self):
        o, e, c = run('fn f(x) requires x > 0 { return x }\nprint(f(2))\nf(-1)')
        self.assertEqual(o, "2\n")
        self.assertIn("f(x = -1) breaks its 'requires' rule", e)
        self.assertIn("line 3", e)

    def test_ensures(self):
        o, e, c = run('fn f(x) ensures result > 0 { return x }\nf(-1)')
        self.assertIn("returned -1, which breaks its 'ensures'", e)


class Control(unittest.TestCase):
    def test_if_else_if(self):
        src = 'fn g(x) { if x < 0 { return "neg" } else if x == 0 { return "zero" } else { return "pos" } }\n' \
              'print(g(-1), g(0), g(5))'
        self.assertEqual(out_of(src), "neg zero pos\n")

    def test_break_continue(self):
        src = 'let s = 0\nfor i in range(100) { if i % 2 == 1 { continue }\n if i > 10 { break }\n s += i }\nprint(s)'
        self.assertEqual(out_of(src), "30\n")

    def test_while(self):
        self.assertEqual(out_of('let i = 0\nwhile i < 5 { i += 1 }\nprint(i)'), "5\n")

    def test_ranges(self):
        self.assertEqual(out_of('print(range(3), range(2, 5), range(10, 0, -4))'), "[0, 1, 2] [2, 3, 4] [10, 6, 2]\n")

    def test_for_over_things(self):
        self.assertEqual(out_of('for k in {"a": 1, "b": 2} { write(k) }\nfor c in "xy" { write(c) }\nprint("")'), "abxy\n")

    def test_recursion_deep(self):
        self.assertEqual(out_of('fn d(n) { if n == 0 { return 0 }\n return 1 + d(n - 1) }\nprint(d(2500))'), "2500\n")

    def test_recursion_forever(self):
        o, e, c = run('fn f(n) { return f(n + 1) }\nf(0)')
        self.assertEqual(c, 1)
        self.assertIn("calls itself forever", e)


class Functions(unittest.TestCase):
    def test_closures_and_lambdas(self):
        src = 'fn adder(n) { return fn(x) { return x + n } }\nlet add2 = adder(2)\nprint(add2(5))\n' \
              'print(map([1, 2, 3], fn(x) { return x * x }), filter(range(6), fn(x) { return x % 2 == 0 }))'
        self.assertEqual(out_of(src), "7\n[1, 4, 9] [0, 2, 4]\n")

    def test_sort(self):
        self.assertEqual(out_of('print(sort([3, 1, 2]), sort(["b", "a"]), sort([3, 1, 2], fn(x) { return -x }))'),
                         '[1, 2, 3] ["a", "b"] [3, 2, 1]\n')

    def test_return_nothing(self):
        self.assertEqual(out_of('fn f() { return }\nprint(f())'), "nothing\n")


class Collections(unittest.TestCase):
    def test_lists(self):
        src = 'let a = [1, 2, 3]\na[0] = 10\na[-1] += 5\npush(a, 4)\nprint(a, len(a))\nprint(pop(a), a, a[1], 2 in a)'
        self.assertEqual(out_of(src), "[10, 2, 8, 4] 4\n4 [10, 2, 8] 2 true\n")

    def test_vector_maths(self):
        self.assertEqual(out_of('print([1, 2] + [3, 4], [1, 2] * 3, [1, 2, 3] @ [4, 5, 6], [[1, 2], [3, 4]] @ [[1, 0], [0, 1]])'),
                         "[4, 6] [3, 6] 32 [[1, 2], [3, 4]]\n")

    def test_maps(self):
        src = 'let m = {"a": 1}\nm["b"] = 2\nprint(m, keys(m), has(m, "a"), get(m, "z", 0), "b" in m)'
        self.assertEqual(out_of(src), '{"a": 1, "b": 2} ["a", "b"] true 0 true\n')

    def test_index_errors(self):
        o, e, c = run('let a = [1]\nprint(a[5])')
        self.assertIn("Position 5 is outside the list", e)
        o, e, c = run('let m = {"a": 1}\nprint(m["zz"])')
        self.assertIn('no key "zz"', e)

    def test_text(self):
        src = 'print(upper("hi"), split("a,b", ","), join(["a", "b"], "-"), "ab" * 3, "x\\ty", len("héllo"))'
        self.assertEqual(out_of(src), "HI [\"a\", \"b\"] a-b ababab x\ty 5\n")

    def test_json(self):
        self.assertEqual(out_of('let d = from_json("{\\"a\\": [1, 2.5, true]}")\nprint(d["a"][1] + 0.5, to_json(d))'),
                         '3 {"a": [1, 2.5, true]}\n')

    def test_num(self):
        self.assertEqual(out_of('print(num("42") + 1, num("5 km") to m)'), "43 5000 m\n")


class Errors(unittest.TestCase):
    def check(self, src, text, line=None):
        o, e, c = run(src)
        self.assertEqual(c, 1, src)
        self.assertIn(text, e, src)
        if line:
            self.assertIn("line %d" % line, e)
        self.assertNotIn("Traceback", e)
        self.assertNotIn("Internal error", e)

    def test_parse_errors(self):
        self.check('print("hi)', "never closed", 1)
        self.check('if true {\nprint(1)\n', "never closed with '}'")
        self.check('let x = 1.2.3', "not a valid number")
        self.check('return 5', "only works inside a function")
        self.check('break', "only works inside a loop")
        self.check('let let = 2', "reserved word")
        self.check('let x = 5 $', "symbol '$'")
        self.check('print(1 +)', "didn't expect ')'")

    def test_runtime_errors(self):
        self.check('print(nope)', "'nope' doesn't exist yet", 1)
        self.check('x = 1', "never created")
        self.check('let f = 5\nf(1)', "is not a function", 2)
        self.check('fn f(a) { }\nf(1, 2)', "needs 1 input(s) but got 2")
        self.check('print("a" - 1)', "Can't use -")

    def test_try_catch(self):
        self.assertEqual(out_of('try { error("boom") } catch e { print("caught:", e) }'), "caught: boom\n")
        self.assertEqual(out_of('try { let x = 1 / 0 } catch { print("ok") }'), "ok\n")

    def test_assert(self):
        self.check('assert(1 == 2, "maths broke")', "Check failed: maths broke")

    def test_error_shows_source_line(self):
        o, e, c = run('let a = 1\nlet b = a + 2 km')
        self.assertIn("let b = a + 2 km", e)

    def test_exit(self):
        o, e, c = run('print("a")\nexit(3)\nprint("b")')
        self.assertEqual((o, c), ("a\n", 3))


class Imports(unittest.TestCase):
    def test_import_and_std(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "lib.agni"), "w") as fh:
                fh.write('unit usd\nfn double(x) { return x * 2 }\n')
            main = os.path.join(d, "main.agni")
            with open(main, "w") as fh:
                fh.write('import "lib"\nimport "lib.agni"\nimport "physics"\nprint(double(2 usd), g0)\n')
            o, e, c = run(_read(main), main)
            self.assertEqual((o, c), ("4 usd 9.80665 m/s^2\n", 0), e)

    def test_import_cycle_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            for a, b in (("a", "b"), ("b", "a")):
                with open(os.path.join(d, a + ".agni"), "w") as fh:
                    fh.write('import "%s"\n' % b)
            p = os.path.join(d, "a.agni")
            o, e, c = run(_read(p), p)
            self.assertIn("Import loop", e)
        o, e, c = run('import "no_such_module"')
        self.assertIn("Can't find the module", e)

    def test_error_in_imported_function_names_its_file(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "lib.agni"), "w") as fh:
                fh.write('fn bad() {\n  return 1 km + 1 s\n}\n')
            main = os.path.join(d, "main.agni")
            src = 'import "lib"\nbad()\n'
            o, e, c = run(src, main)
            self.assertIn("lib.agni, line 2", e)


class Fuzz(unittest.TestCase):
    """Random junk must always give a friendly Agni error, never a Python crash."""
    PIECES = ['let', 'x', 'y', '=', '1', '0', '2.5', 'km', 's', '+', '-', '*', '/', '%', '**', '@', '(', ')',
              '[', ']', '{', '}', ',', ':', 'if', 'else', 'while', 'for', 'in', 'fn', 'return', 'print', '"t"',
              'true', 'nothing', 'secret', 'to', 'and', 'not', '==', '<', 'range', 'len', 'break', 'try',
              'catch', 'unit', 'import', '\n', '1e400', 'sqrt', 'softmax', '[1,2]', '{"a":1}', 'x[0]', 'f(x)']

    def test_fuzz(self):
        rnd = random.Random(1234)
        for _ in range(1500):
            src = " ".join(rnd.choice(self.PIECES) for _ in range(rnd.randint(1, 14)))
            src = src.replace("while", "if")      # keep every program finite
            o, e, c = run(src)
            self.assertNotIn("Internal error", e, src)
            self.assertNotIn("Traceback", e, src)


class Examples(unittest.TestCase):
    def test_examples_run(self):
        expect_fail = {"space.agni", "crypto.agni", "crypto_c.agni"}
        ex = os.path.join(ROOT, "examples")
        for name in sorted(os.listdir(ex)):
            if not name.endswith(".agni"):
                continue
            if name == "primes.agni":
                continue   # slow in the interpreter; covered by the compiler tests
            p = os.path.join(ex, name)
            o, e, c = run(_read(p), p)
            self.assertNotIn("Internal error", e, name)
            self.assertEqual(c, 1 if name in expect_fail else 0, name + "\n" + e)


if __name__ == "__main__":
    unittest.main()
