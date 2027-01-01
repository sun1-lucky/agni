"""Built-in functions available in every Agni program."""
import hashlib
import json
import math
import os
import random as _rnd
import secrets as _secrets
import time
from decimal import Decimal, InvalidOperation

from .errors import AgniError, AgniExit
from .interpreter import num_of, whole, no_secret, truthy, arith, compare
from .units import describe, dims_str
from .values import Q, Secret, Fn, Builtin, show, type_name, fmt

ZERO, ONE = Decimal(0), Decimal(1)


def make_builtins(it):
    B = {}

    def reg(name, n=None, lo=None, hi=None):
        """Register a builtin. n = exact number of inputs, or lo..hi range."""
        def deco(fn):
            def wrapped(args, line):
                k = len(args)
                if n is not None and k != n:
                    raise AgniError("%s() takes %d input(s), got %d." % (name, n, k), line)
                if lo is not None and k < lo or hi is not None and k > hi:
                    want = "%d to %d" % (lo, hi) if hi is not None else "at least %d" % lo
                    raise AgniError("%s() takes %s inputs, got %d." % (name, want, k), line)
                return fn(args, line)
            B[name] = Builtin(name, wrapped)
            return fn
        return deco

    def out(text, end="\n"):
        it.out.write(text + end)

    def plain(v, line, fname):
        q = num_of(v, line)
        if q.d:
            raise AgniError("%s() needs a plain number, not %s." % (fname, describe(q.d)), line,
                            "Divide by a unit to strip it, e.g. x / (1 m).")
        return q.v

    def each(fn):
        """Apply a one-number function to a number or to every item of a list."""
        def go(v, line):
            if isinstance(v, list):
                return [go(x, line) for x in v]
            return fn(v, line)
        return go

    def float_fn(name, f, lo_ok=None):
        def one(v, line):
            x = plain(v, line, name)
            try:
                return Q(Decimal(repr(f(float(x)))))
            except (ValueError, OverflowError):
                raise AgniError("%s() can't take %s." % (name, fmt(x)), line)
        g = each(one)
        B[name] = Builtin(name, lambda args, line: g(*_one(name, args, line), line))

    def _one(name, args, line):
        if len(args) != 1:
            raise AgniError("%s() takes 1 input, got %d." % (name, len(args)), line)
        return args

    # ---------------------------------------------------------- output / input
    @reg("print")
    def _print(args, line):
        out(" ".join(show(a) for a in args))

    @reg("write")
    def _write(args, line):
        out("".join(show(a) for a in args), end="")
        it.out.flush()

    @reg("input", lo=0, hi=1)
    def _input(args, line):
        if args:
            out(show(args[0]), end="")
            it.out.flush()
        try:
            return input()
        except EOFError:
            return None

    # ---------------------------------------------------------- types & conversion
    @reg("type", 1)
    def _type(args, line):
        return type_name(args[0])

    @reg("str", 1)
    def _str(args, line):
        no_secret(args[0], line, "turned into text")
        return show(args[0])

    @reg("num", 1)
    def _num(args, line):
        a = args[0]
        if isinstance(a, Q):
            return a
        if isinstance(a, bool):
            return Q(1 if a else 0)
        if not isinstance(a, str):
            raise AgniError("num() needs text like \"42\" or \"5 km\", got %s." % type_name(a), line)
        from .lexer import lex
        from .parser import Parser
        try:
            p = Parser(lex(a.strip()), it.loader, None)
            e = p.unary()
            if not p.at("eof") or e[0] != "qty":
                raise AgniError("x")
            return Q(e[1], e[2], e[3])
        except AgniError:
            raise AgniError("Can't read %s as a number." % show(a, True), line)

    @reg("unit_of", 1)
    def _unit_of(args, line):
        q = num_of(args[0], line)
        return q.show[0] if q.show else dims_str(q.d)

    @reg("fixed", 2)
    def _fixed(args, line):
        q = num_of(args[0], line)
        places = whole(args[1], line)
        v = q.v / q.show[1] if q.show else q.v
        txt = format(v.quantize(Decimal(1).scaleb(-places)) if places >= 0 else v, "f")
        unit = q.show[0] if q.show else dims_str(q.d)
        return txt + (" " + unit if unit else "")

    # ---------------------------------------------------------- maths
    @reg("abs", 1)
    def _abs(args, line):
        return each(lambda v, l: (lambda q: Q(abs(q.v), q.d, q.show))(num_of(v, l)))(args[0], line)

    def _sqrt1(v, line):
        q = num_of(v, line)
        if q.v < 0:
            raise AgniError("Can't take the square root of a negative number (%s)." % show(q), line)
        if any(p % 2 for p in q.d.values()):
            raise AgniError("Can't take the square root of %s." % describe(q.d), line)
        return Q(q.v.sqrt(), {k: p // 2 for k, p in q.d.items()})

    @reg("sqrt", 1)
    def _sqrt(args, line):
        return each(_sqrt1)(args[0], line)

    def _exp1(v, line):
        x = plain(v, line, "exp")
        try:
            return Q(x.exp())
        except ArithmeticError:
            raise AgniError("exp(%s) is too big." % fmt(x), line)

    @reg("exp", 1)
    def _exp(args, line):
        return each(_exp1)(args[0], line)

    @reg("log", lo=1, hi=2)
    def _log(args, line):
        def one(v, l):
            x = plain(v, l, "log")
            if x <= 0:
                raise AgniError("log() needs a number above 0, got %s." % fmt(x), l)
            r = x.ln()
            if len(args) == 2:
                b = plain(args[1], l, "log")
                if b <= 0 or b == 1:
                    raise AgniError("log() base must be above 0 and not 1.", l)
                r = r / b.ln()
            return Q(r)
        return each(one)(args[0], line)

    for _name, _f in (("sin", math.sin), ("cos", math.cos), ("tan", math.tan), ("asin", math.asin),
                      ("acos", math.acos), ("atan", math.atan), ("tanh", math.tanh)):
        float_fn(_name, _f)

    @reg("atan2", 2)
    def _atan2(args, line):
        y, x = num_of(args[0], line), num_of(args[1], line)
        if y.d != x.d:
            raise AgniError("atan2() needs two numbers with the same unit.", line)
        return Q(Decimal(repr(math.atan2(float(y.v), float(x.v)))))

    def _rounder(name, mode):
        @reg(name, lo=1, hi=2)
        def fn(args, line):
            places = whole(args[1], line) if len(args) > 1 else 0

            def one(v, l):
                q = num_of(v, l)
                f = q.show[1] if q.show else ONE
                x = q.v / f
                r = x.quantize(Decimal(1).scaleb(-places), rounding=mode) if places >= 0 else x
                return Q(r * f, q.d, q.show)
            return each(one)(args[0], line)

    from decimal import ROUND_HALF_EVEN, ROUND_FLOOR, ROUND_CEILING, ROUND_HALF_UP
    _rounder("round", ROUND_HALF_UP)
    _rounder("round_even", ROUND_HALF_EVEN)
    _rounder("floor", ROUND_FLOOR)
    _rounder("ceil", ROUND_CEILING)

    def _fold(name, pick):
        @reg(name, lo=1)
        def fn(args, line):
            items = args[0] if len(args) == 1 and isinstance(args[0], list) else args
            if not items:
                raise AgniError("%s() of an empty list." % name, line)
            best = items[0]
            for x in items[1:]:
                if compare(pick, x, best, line):
                    best = x
            return best
    _fold("min", "<")
    _fold("max", ">")

    # ---------------------------------------------------------- AI / lists of numbers
    @reg("sum", 1)
    def _sum(args, line):
        a = args[0]
        if not isinstance(a, list):
            raise AgniError("sum() needs a list.", line)
        if not a:
            return Q(0)
        total = a[0]
        for x in a[1:]:
            total = arith("+", total, x, line)
        return total

    @reg("mean", 1)
    def _mean(args, line):
        a = args[0]
        if not isinstance(a, list) or not a:
            raise AgniError("mean() needs a list with at least one item.", line)
        return arith("/", _sum([a], line), Q(len(a)), line)

    @reg("std", 1)
    def _std(args, line):
        a = args[0]
        if not isinstance(a, list) or not a:
            raise AgniError("std() needs a list with at least one item.", line)
        m = _mean([a], line)
        sq = [arith("*", d, d, line) for d in (arith("-", x, m, line) for x in a)]
        return _sqrt1(arith("/", _sum([sq], line), Q(len(a)), line), line)

    @reg("relu", 1)
    def _relu(args, line):
        return each(lambda v, l: (lambda q: Q(max(q.v, ZERO), q.d, q.show))(num_of(v, l)))(args[0], line)

    def _sig1(v, line):
        x = plain(v, line, "sigmoid")
        if x < -500:
            return Q(0)
        if x > 500:
            return Q(1)
        return Q(ONE / (ONE + (-x).exp()))

    @reg("sigmoid", 1)
    def _sigmoid(args, line):
        return each(_sig1)(args[0], line)

    @reg("softmax", 1)
    def _softmax(args, line):
        a = args[0]
        if not isinstance(a, list) or not a:
            raise AgniError("softmax() needs a list of numbers.", line)
        vals = [plain(x, line, "softmax") for x in a]
        m = max(vals)
        ex = [(v - m).exp() for v in vals]
        s = sum(ex)
        return [Q(e / s) for e in ex]

    @reg("argmax", 1)
    def _argmax(args, line):
        a = args[0]
        if not isinstance(a, list) or not a:
            raise AgniError("argmax() needs a non-empty list.", line)
        best = 0
        for i in range(1, len(a)):
            if compare(">", a[i], a[best], line):
                best = i
        return Q(best)

    @reg("zeros", lo=1, hi=2)
    def _zeros(args, line):
        n = whole(args[0], line)
        m = whole(args[1], line) if len(args) == 2 else 1
        if n < 0 or m < 0 or n * m > 10_000_000:
            raise AgniError("zeros() size must be between 0 and 10 million items.", line)
        if len(args) == 2:
            return [[Q(0) for _ in range(m)] for _ in range(n)]
        return [Q(0) for _ in range(n)]

    @reg("transpose", 1)
    def _transpose(args, line):
        a = args[0]
        if not (isinstance(a, list) and a and all(isinstance(r, list) and len(r) == len(a[0]) for r in a)):
            raise AgniError("transpose() needs a rectangular list of lists.", line)
        return [list(c) for c in zip(*a)]

    # ---------------------------------------------------------- lists
    @reg("python", 1)
    def _python(args, line):
        from .pybridge import import_module
        name = args[0]
        if not isinstance(name, str):
            raise AgniError("python() needs the library's name as text, e.g. python(\"numpy\").", line)
        return import_module(name, line)

    @reg("len", 1)
    def _len(args, line):
        a = args[0]
        no_secret(a, line, "measured")
        if isinstance(a, (list, str, dict)):
            return Q(len(a))
        if type(a).__name__ == "PyObj":
            try:
                return Q(len(a.obj))
            except TypeError:
                raise AgniError("This Python %s has no length." % type(a.obj).__name__, line)
        raise AgniError("len() needs a list, text or map, not %s." % type_name(a), line)

    @reg("range", lo=1, hi=3)
    def _range(args, line):
        nums = [whole(a, line) for a in args]
        if len(nums) == 3 and nums[2] == 0:
            raise AgniError("range() step can't be 0.", line)
        r = range(*nums)
        if len(r) > 10_000_000:
            raise AgniError("That range is too big (%d items)." % len(r), line,
                            "Use a while loop for very long counts.")
        return [Q(i) for i in r]

    def need_list(a, line, fname):
        if not isinstance(a, list):
            raise AgniError("%s() needs a list, not %s." % (fname, type_name(a)), line)
        return a

    @reg("push", 2)
    def _push(args, line):
        need_list(args[0], line, "push").append(args[1])
        return args[0]

    @reg("pop", lo=1, hi=2)
    def _pop(args, line):
        a = args[0]
        if isinstance(a, dict):
            if len(args) != 2:
                raise AgniError("pop(map, key) needs the key to remove.", line)
            if args[1] not in a:
                raise AgniError("The map has no key %s." % show(args[1], True), line)
            return a.pop(args[1])
        need_list(a, line, "pop")
        if not a:
            raise AgniError("pop() from an empty list.", line)
        i = whole(args[1], line) if len(args) == 2 else -1
        if not -len(a) <= i < len(a):
            raise AgniError("Position %d is outside the list." % i, line)
        return a.pop(i)

    @reg("insert", 3)
    def _insert(args, line):
        need_list(args[0], line, "insert").insert(whole(args[1], line), args[2])
        return args[0]

    @reg("concat", lo=1)
    def _concat(args, line):
        out_ = []
        for a in args:
            out_.extend(need_list(a, line, "concat"))
        return out_

    @reg("slice", lo=2, hi=3)
    def _slice(args, line):
        a = args[0]
        no_secret(a, line, "sliced")
        if not isinstance(a, (list, str)):
            raise AgniError("slice() needs a list or text.", line)
        lo_ = whole(args[1], line)
        hi_ = whole(args[2], line) if len(args) == 3 else len(a)
        return a[lo_:hi_]

    @reg("reverse", 1)
    def _reverse(args, line):
        a = args[0]
        if isinstance(a, str):
            return a[::-1]
        return list(reversed(need_list(a, line, "reverse")))

    @reg("sort", lo=1, hi=2)
    def _sort(args, line):
        import functools
        a = list(need_list(args[0], line, "sort"))
        key = args[1] if len(args) == 2 else None

        def k(x):
            return it.call(key, [x], line) if key is not None else x

        def cmp(x, y):
            kx, ky = k(x), k(y)
            return -1 if compare("<", kx, ky, line) else (1 if compare(">", kx, ky, line) else 0)
        return sorted(a, key=functools.cmp_to_key(cmp))

    @reg("contains", 2)
    def _contains(args, line):
        return compare("in", args[1], args[0], line)

    @reg("index_of", 2)
    def _index_of(args, line):
        a = args[0]
        if isinstance(a, str) and isinstance(args[1], str):
            return Q(a.find(args[1]))
        for i, x in enumerate(need_list(a, line, "index_of")):
            if x == args[1]:
                return Q(i)
        return Q(-1)

    @reg("map", 2)
    def _map(args, line):
        return [it.call(args[1], [x], line) for x in need_list(args[0], line, "map")]

    @reg("filter", 2)
    def _filter(args, line):
        return [x for x in need_list(args[0], line, "filter") if truthy(it.call(args[1], [x], line), line)]

    @reg("reduce", 3)
    def _reduce(args, line):
        acc = args[2]
        for x in need_list(args[0], line, "reduce"):
            acc = it.call(args[1], [acc, x], line)
        return acc

    # ---------------------------------------------------------- maps
    def need_map(a, line, fname):
        if not isinstance(a, dict):
            raise AgniError("%s() needs a map, not %s." % (fname, type_name(a)), line)
        return a

    @reg("keys", 1)
    def _keys(args, line):
        return list(need_map(args[0], line, "keys").keys())

    @reg("values", 1)
    def _values(args, line):
        return list(need_map(args[0], line, "values").values())

    @reg("has", 2)
    def _has(args, line):
        try:
            return args[1] in need_map(args[0], line, "has")
        except TypeError:
            return False

    @reg("get", 3)
    def _get(args, line):
        a = args[0]
        if isinstance(a, list):
            i = whole(args[1], line)
            return a[i] if -len(a) <= i < len(a) else args[2]
        try:
            return need_map(a, line, "get").get(args[1], args[2])
        except TypeError:
            return args[2]

    # ---------------------------------------------------------- text
    def need_text(a, line, fname):
        no_secret(a, line, "changed by %s()" % fname)
        if not isinstance(a, str):
            raise AgniError("%s() needs text, not %s." % (fname, type_name(a)), line)
        return a

    @reg("upper", 1)
    def _upper(args, line):
        return need_text(args[0], line, "upper").upper()

    @reg("lower", 1)
    def _lower(args, line):
        return need_text(args[0], line, "lower").lower()

    @reg("trim", 1)
    def _trim(args, line):
        return need_text(args[0], line, "trim").strip()

    @reg("split", lo=1, hi=2)
    def _split(args, line):
        t = need_text(args[0], line, "split")
        if len(args) == 1:
            return t.split()
        sep = need_text(args[1], line, "split")
        if sep == "":
            return list(t)
        return t.split(sep)

    @reg("join", lo=1, hi=2)
    def _join(args, line):
        items = need_list(args[0], line, "join")
        for x in items:
            no_secret(x, line, "joined into text")
        sep = need_text(args[1], line, "join") if len(args) == 2 else ""
        return sep.join(show(x) for x in items)

    @reg("replace", 3)
    def _replace(args, line):
        return need_text(args[0], line, "replace").replace(need_text(args[1], line, "replace"),
                                                           need_text(args[2], line, "replace"))

    @reg("starts_with", 2)
    def _sw(args, line):
        return need_text(args[0], line, "starts_with").startswith(need_text(args[1], line, "starts_with"))

    @reg("ends_with", 2)
    def _ew(args, line):
        return need_text(args[0], line, "ends_with").endswith(need_text(args[1], line, "ends_with"))

    # ---------------------------------------------------------- files, system, time
    def safe_path(p, line, fname):
        return need_text(p, line, fname)

    @reg("read_file", 1)
    def _read_file(args, line):
        p = safe_path(args[0], line, "read_file")
        try:
            with open(p, encoding="utf-8") as fh:
                return fh.read()
        except OSError as ex:
            raise AgniError("Can't read '%s': %s." % (p, ex.strerror or ex), line)

    def _writer(name, mode):
        @reg(name, 2)
        def fn(args, line):
            p = safe_path(args[0], line, name)
            no_secret(args[1], line, "written to files")
            try:
                with open(p, mode, encoding="utf-8") as fh:
                    fh.write(show(args[1]))
            except OSError as ex:
                raise AgniError("Can't write '%s': %s." % (p, ex.strerror or ex), line)
    _writer("write_file", "w")
    _writer("append_file", "a")

    @reg("file_exists", 1)
    def _exists(args, line):
        return os.path.exists(safe_path(args[0], line, "file_exists"))

    @reg("args", 0)
    def _args(args, line):
        return list(it.argv)

    @reg("env", 1)
    def _env(args, line):
        v = os.environ.get(need_text(args[0], line, "env"))
        return None if v is None else Secret(v) if any(w in args[0].upper() for w in ("KEY", "SECRET", "TOKEN", "PASS")) else v

    @reg("exit", lo=0, hi=1)
    def _exit(args, line):
        raise AgniExit(whole(args[0], line) if args else 0)

    @reg("now", 0)
    def _now(args, line):
        return Q(Decimal(repr(time.time())), {"s": 1})

    @reg("clock", 0)
    def _clock(args, line):
        return Q(Decimal(repr(time.perf_counter())), {"s": 1})

    @reg("date", 0)
    def _date(args, line):
        return time.strftime("%Y-%m-%d %H:%M:%S")

    @reg("sleep", 1)
    def _sleep(args, line):
        q = num_of(args[0], line)
        if q.d and q.d != {"s": 1}:
            raise AgniError("sleep() needs a time, like sleep(2 s).", line)
        time.sleep(max(float(q.v), 0))

    # ---------------------------------------------------------- random
    @reg("random", 0)
    def _random(args, line):
        return Q(Decimal(repr(_rnd.random())))

    @reg("random_int", 2)
    def _random_int(args, line):
        a, b = whole(args[0], line), whole(args[1], line)
        if a > b:
            raise AgniError("random_int(a, b) needs a <= b.", line)
        return Q(_rnd.randint(a, b))

    @reg("choice", 1)
    def _choice(args, line):
        a = need_list(args[0], line, "choice")
        if not a:
            raise AgniError("choice() from an empty list.", line)
        return _rnd.choice(a)

    @reg("shuffle", 1)
    def _shuffle(args, line):
        a = list(need_list(args[0], line, "shuffle"))
        _rnd.shuffle(a)
        return a

    @reg("seed", 1)
    def _seed(args, line):
        _rnd.seed(whole(args[0], line))

    # ---------------------------------------------------------- crypto & secrets
    def _bytes_of(a):
        inner = a.inner if isinstance(a, Secret) else a
        return show(inner).encode("utf-8")

    @reg("hash", 1)
    def _hash(args, line):
        return hashlib.sha256(_bytes_of(args[0])).hexdigest()[:16]

    @reg("sha256", 1)
    def _sha256(args, line):
        return hashlib.sha256(_bytes_of(args[0])).hexdigest()

    @reg("random_token", lo=0, hi=1)
    def _token(args, line):
        n = whole(args[0], line) if args else 32
        if not 1 <= n <= 1024:
            raise AgniError("random_token() size must be 1 to 1024 bytes.", line)
        return Secret(_secrets.token_hex(n))

    @reg("reveal", lo=0)
    def _reveal(args, line):
        raise AgniError("Secrets can't be revealed with print or logs.", line,
                        "Compare them instead, e.g. if password == entered { ... }")

    # ---------------------------------------------------------- errors
    @reg("error", 1)
    def _error(args, line):
        raise AgniError(show(args[0]), line)

    @reg("assert", lo=1, hi=2)
    def _assert(args, line):
        if not truthy(args[0], line):
            raise AgniError("Check failed" + (": " + show(args[1]) if len(args) > 1 else "."), line)

    # ---------------------------------------------------------- data (JSON) and web
    def to_py(v, line):
        if isinstance(v, Secret):
            raise AgniError("Secrets can't be turned into JSON.", line)
        if isinstance(v, Q):
            if v.d:
                raise AgniError("JSON can't hold units (%s). Convert to a plain number first." % show(v), line)
            return int(v.v) if v.v == v.v.to_integral_value() else float(v.v)
        if isinstance(v, list):
            return [to_py(x, line) for x in v]
        if isinstance(v, dict):
            return {show(k): to_py(x, line) for k, x in v.items()}
        if isinstance(v, (Fn, Builtin)):
            raise AgniError("Functions can't be turned into JSON.", line)
        return v

    def from_py(v):
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return v
        if isinstance(v, (int, float, Decimal)):
            return Q(Decimal(str(v)))
        if isinstance(v, list):
            return [from_py(x) for x in v]
        if isinstance(v, dict):
            return {k: from_py(x) for k, x in v.items()}
        return str(v)

    @reg("to_json", 1)
    def _to_json(args, line):
        return json.dumps(to_py(args[0], line))

    @reg("from_json", 1)
    def _from_json(args, line):
        try:
            return from_py(json.loads(need_text(args[0], line, "from_json"), parse_float=Decimal))
        except ValueError as ex:
            raise AgniError("That text isn't valid JSON: %s." % ex, line)

    @reg("http_get", 1)
    def _http_get(args, line):
        import urllib.request
        url = need_text(args[0], line, "http_get")
        if not url.startswith(("http://", "https://")):
            raise AgniError("http_get() needs a web address starting with https://", line)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "agni/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as ex:   # network errors come in many shapes
            raise AgniError("Couldn't load %s: %s." % (url, ex), line)

    return B
