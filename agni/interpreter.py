"""The Agni interpreter: walks the tree the parser builds."""
import hmac
from decimal import Decimal

from .errors import AgniError
from .units import dims_mul, dims_pow, describe
from .values import Q, Secret, Fn, Builtin, show, type_name
from .pybridge import PyObj, to_py, to_agni, get_attr, call_py, py_op, py_error

ZERO = Decimal(0)
ONE = Decimal(1)


STOP = [False]   # set by Ctrl+C handling to stop a running program


class Stopped(Exception):
    pass


class Return(Exception):
    __slots__ = ("v",)

    def __init__(self, v):
        self.v = v


class BreakLoop(Exception):
    pass


class ContinueLoop(Exception):
    pass


import operator as _op
FAST = {"+": _op.add, "-": _op.sub, "*": _op.mul, "/": _op.truediv, "%": _op.mod,
        "<": _op.lt, ">": _op.gt, "<=": _op.le, ">=": _op.ge, "==": _op.eq, "!=": _op.ne}
_new = object.__new__


def qplain(v):
    """Make a plain (unitless) number quickly."""
    q = _new(Q)
    q.v = v; q.d = {}; q.show = None
    return q


# ------------------------------------------------------------------ helpers
def num_of(v, line, what="a number"):
    if isinstance(v, Q):
        return v
    if isinstance(v, Secret):
        raise AgniError("A secret can't be used here.", line, "Secrets can only be compared, combined or hashed.")
    raise AgniError("Expected %s but got %s (%s)." % (what, type_name(v), show(v, True)), line)


def whole(v, line, what="a whole number"):
    q = num_of(v, line, what)
    if q.d:
        raise AgniError("Expected %s without a unit, got %s." % (what, show(q)), line)
    if q.v != q.v.to_integral_value():
        raise AgniError("Expected %s, got %s." % (what, show(q)), line)
    return int(q.v)


def no_secret(v, line, what):
    if isinstance(v, Secret):
        raise AgniError("Secrets can't be %s." % what, line,
                        "That would leak it. Secrets can only be compared (==), combined or hashed.")


def truthy(v, line=None):
    if v is True or v is False:
        return v
    if isinstance(v, Q):
        return v.v != 0
    if isinstance(v, Secret):
        raise AgniError("A secret can't be used as a yes/no condition.", line, "Compare it instead: if key == other { ... }")
    if v is None:
        return False
    if isinstance(v, (str, list, dict)):
        return len(v) > 0
    if isinstance(v, PyObj):
        try:
            return bool(v.obj)
        except Exception as ex:
            raise py_error("a yes/no check", ex, line)
    return True


def is_matrix(x):
    return isinstance(x, list) and x and all(isinstance(r, list) for r in x)


def matmul(a, b, line):
    if not (isinstance(a, list) and isinstance(b, list)):
        raise AgniError("@ needs lists (vectors or matrices) on both sides.", line)
    if is_matrix(a):
        if is_matrix(b):
            cols = list(zip(*b))
            if any(len(r) != len(b) for r in a):
                raise AgniError("Matrix sizes don't fit for @ (%dx%d @ %dx%d)." %
                                (len(a), len(a[0]), len(b), len(b[0])), line)
            return [[matmul(r, list(c), line) for c in cols] for r in a]
        return [matmul(r, b, line) for r in a]
    if is_matrix(b):
        return matmul([a], b, line)[0]
    if len(a) != len(b):
        raise AgniError("@ (dot product) needs two lists of the same length, got %d and %d." % (len(a), len(b)), line)
    total = None
    for x, y in zip(a, b):
        p = arith("*", x, y, line)
        total = p if total is None else arith("+", total, p, line)
    return total if total is not None else Q(0)


def arith(op, a, b, line):
    if isinstance(a, Q) and isinstance(b, Q):
        return arith_q(op, a, b, line)
    if isinstance(a, PyObj) or isinstance(b, PyObj):
        return py_op(op, a, b, line)
    if isinstance(a, Secret) or isinstance(b, Secret):
        ia = a.inner if isinstance(a, Secret) else a
        ib = b.inner if isinstance(b, Secret) else b
        return Secret(arith(op, ia, ib, line))
    if op == "@":
        return matmul(a, b, line)
    if isinstance(a, list) or isinstance(b, list):
        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                raise AgniError("Can't combine lists of length %d and %d." % (len(a), len(b)), line,
                                "Maths on lists works item by item. To join lists use concat(a, b).")
            return [arith(op, x, y, line) for x, y in zip(a, b)]
        if isinstance(a, list):
            if isinstance(b, str):
                raise AgniError("Can't do list %s text." % op, line)
            return [arith(op, x, b, line) for x in a]
        if isinstance(a, str):
            raise AgniError("Can't do text %s list." % op, line)
        return [arith(op, a, y, line) for y in b]
    if op == "+" and (isinstance(a, str) or isinstance(b, str)):
        return show(a) + show(b)
    if op == "*" and (isinstance(a, str) and isinstance(b, Q) or isinstance(b, str) and isinstance(a, Q)):
        text, times = (a, b) if isinstance(a, str) else (b, a)
        k = max(whole(times, line), 0)
        if len(text) * k > 100_000_000:
            raise AgniError("That text would be too long (over 100 million characters).", line)
        return text * k
    bad = a if not isinstance(a, Q) else b
    raise AgniError("Can't use %s with %s (%s)." % (op, type_name(bad), show(bad, True)), line)


def arith_q(op, a, b, line):
    if op == "+" or op == "-":
        if a.d != b.d:
            raise AgniError("Unit mismatch: can't %s %s and %s." % ("add" if op == "+" else "subtract",
                            describe(a.d), describe(b.d)), line,
                            "Space missions have been lost to unit mix-ups. Agni stops them before launch.")
        return Q(a.v + b.v if op == "+" else a.v - b.v, a.d, a.show if a.show == b.show or not b.show else None)
    if op == "*":
        return Q(a.v * b.v, dims_mul(a.d, b.d) if b.d else a.d,
                 (a.show or b.show) if not (a.d and b.d) else None)
    if op == "/":
        if b.v == 0:
            raise AgniError("Division by zero.", line)
        return Q(a.v / b.v, dims_mul(a.d, b.d, -1), a.show if not b.d else None)
    if op == "%":
        if b.v == 0:
            raise AgniError("Division by zero (in %).", line)
        if b.d and a.d != b.d:
            raise AgniError("Unit mismatch: can't take %s %% %s." % (describe(a.d), describe(b.d)), line)
        r = a.v % b.v
        if r != 0 and (r < 0) != (b.v < 0):    # result takes the sign of the divisor, like maths
            r += b.v
        return Q(r, a.d, a.show)
    if op == "**":
        if b.d:
            raise AgniError("A power can't have a unit.", line)
        integral = b.v == b.v.to_integral_value()
        if a.d and not integral:
            raise AgniError("A number with a unit can only be raised to a whole power.", line)
        if a.v == 0 and b.v < 0:
            raise AgniError("Division by zero (0 to a negative power).", line)
        if a.v < 0 and not integral:
            raise AgniError("Can't raise a negative number to a fractional power.", line)
        if integral and abs(b.v) > 100000 and abs(a.v) != 1:
            raise AgniError("That power is too big to calculate.", line)
        return Q(a.v ** (int(b.v) if integral else b.v), dims_pow(a.d, int(b.v)) if a.d else {})
    if op == "@":
        raise AgniError("@ (dot product) needs lists on both sides.", line)
    raise AgniError("Unknown operator %s." % op, line)


def compare(op, a, b, line):
    if isinstance(a, PyObj) or isinstance(b, PyObj):
        return py_op(op, a, b, line)
    if op == "in":
        no_secret(b, line, "searched")
        no_secret(a, line, "searched for")
        if isinstance(b, dict):
            try:
                return a in b
            except TypeError:
                return False
        if isinstance(b, list):
            return any(x == a for x in b)
        if isinstance(b, str):
            if not isinstance(a, str):
                raise AgniError("'in' on text needs text on the left.", line)
            return a in b
        raise AgniError("'in' needs a list, map or text on the right.", line)
    sa, sb = isinstance(a, Secret), isinstance(b, Secret)
    ia = a.inner if sa else a
    ib = b.inner if sb else b
    if (sa or sb) and isinstance(ia, str) and isinstance(ib, str) and op in ("==", "!="):
        same = hmac.compare_digest(ia.encode("utf-8"), ib.encode("utf-8"))   # constant time
        return same if op == "==" else not same
    if isinstance(ia, Q) and isinstance(ib, Q):
        if ia.d != ib.d and ia.v != 0 and ib.v != 0:
            raise AgniError("Unit mismatch: can't compare %s with %s." % (describe(ia.d), describe(ib.d)), line)
        x, y = ia.v, ib.v
    else:
        x, y = ia, ib
        if op in ("==", "!="):
            r = (x == y) and type(x) is type(y)
            return r if op == "==" else not r
        if not (isinstance(x, str) and isinstance(y, str)):
            raise AgniError("Can't compare %s with %s using %s." % (type_name(a), type_name(b), op), line)
    if op == "==":
        return x == y
    if op == "!=":
        return x != y
    if op == "<":
        return x < y
    if op == ">":
        return x > y
    if op == "<=":
        return x <= y
    return x >= y


def env_get(env, name):
    try:
        return env.lookup(name)
    except KeyError:
        return None


class Env:
    __slots__ = ("vars", "parent")

    def __init__(self, parent=None):
        self.vars, self.parent = {}, parent

    def lookup(self, name):
        e = self
        while e is not None:
            v = e.vars
            if name in v:
                return v[name]
            e = e.parent
        raise KeyError(name)

    def set(self, name, val, line):
        e = self
        while e is not None:
            if name in e.vars:
                e.vars[name] = val
                return
            e = e.parent
        raise AgniError("Can't change '%s' because it was never created." % name, line,
                        "Create it first with: let %s = ..." % name)


# ------------------------------------------------------------------ interpreter
class Interp:
    def __init__(self, loader=None, argv=None, out=None):
        from .builtins import make_builtins
        from .parser import Loader
        import sys
        self.loader = loader or Loader()
        self.argv = list(argv or [])
        self.out = out or sys.stdout
        self.file = None
        self.builtins = make_builtins(self)
        self.g = Env()
        self.g.vars.update(self.builtins)
        self.g.vars["pi"] = Q(Decimal("3.14159265358979323846264338327950288419716939937511"))
        self.g = Env(self.g)   # user globals live above the builtins, so they can shadow them
        self.depth = 0
        self.S = {
            "let": self.s_let, "set": self.s_set, "setindex": self.s_setindex, "expr": self.s_expr,
            "fn": self.s_fn, "return": self.s_return, "if": self.s_if, "while": self.s_while,
            "for": self.s_for, "break": self.s_break, "continue": self.s_continue, "try": self.s_try,
            "import": self.s_import, "nop": self.s_nop,
        }
        self.E = {
            "qty": self.e_qty, "str": self.e_lit, "bool": self.e_lit, "nothing": self.e_nothing,
            "var": self.e_var, "list": self.e_list, "map": self.e_map, "secret": self.e_secret,
            "neg": self.e_neg, "not": self.e_not, "to": self.e_to, "bin": self.e_bin,
            "index": self.e_index, "call": self.e_call, "lambda": self.e_lambda,
            "attr": self.e_attr,
        }

    # ---- running
    def run_program(self, stmts, file="<string>"):
        self.file = file
        try:
            self.run(stmts, self.g)
        except AgniError as err:
            if err.file is None:
                err.file = file
            raise

    def run(self, stmts, env):
        S = self.S
        for s in stmts:
            S[s[0]](s, env)

    # ---- statements
    def s_let(self, s, env):
        env.vars[s[1]] = self.eval(s[2], env)

    def s_set(self, s, env):
        env.set(s[1], self.eval(s[2], env), s[3])

    def s_setindex(self, s, env):
        seq = self.eval(s[1], env)
        key = self.eval(s[2], env)
        val = self.eval(s[3], env)
        line = s[4]
        if isinstance(seq, list):
            i = whole(key, line, "a whole-number position")
            if not -len(seq) <= i < len(seq):
                raise AgniError("Position %d is outside the list (it has %d items)." % (i, len(seq)), line)
            seq[i] = val
        elif isinstance(seq, PyObj):
            try:
                seq.obj[to_py(key, line, self)] = to_py(val, line, self)
            except AgniError:
                raise
            except Exception as ex:
                raise py_error("setting an item", ex, line)
        elif isinstance(seq, dict):
            no_secret(key, line, "used as map keys")
            try:
                seq[key] = val
            except TypeError:
                raise AgniError("A %s can't be a map key." % type_name(key), line)
        else:
            raise AgniError("Only lists and maps can have items set, not %s." % type_name(seq), line)

    def s_expr(self, s, env):
        self.eval(s[1], env)

    def s_fn(self, s, env):
        env.vars[s[1]] = Fn(s[1], s[2], s[3], s[4], s[5], env, self.file)

    def s_return(self, s, env):
        raise Return(None if s[1] is None else self.eval(s[1], env))

    def s_if(self, s, env):
        if truthy(self.eval(s[1], env), s[4]):
            self.run(s[2], Env(env))
        elif s[3]:
            self.run(s[3], Env(env))

    def s_while(self, s, env):
        cond, body, line = s[1], s[2], s[3]
        run, ev = self.run, self.eval
        while truthy(ev(cond, env), line):
            if STOP[0]:
                raise Stopped()
            try:
                run(body, Env(env))
            except BreakLoop:
                break
            except ContinueLoop:
                continue

    def s_for(self, s, env):
        name, body, line = s[1], s[3], s[4]
        src = s[2]
        if src[0] == "call" and src[1][0] == "var" and src[1][1] == "range" and \
                env_get(env, "range") is self.builtins["range"]:
            nums = [whole(self.eval(a, env), line) for a in src[2]]
            if not 1 <= len(nums) <= 3:
                raise AgniError("range() takes 1 to 3 inputs, got %d." % len(nums), line)
            if len(nums) == 3 and nums[2] == 0:
                raise AgniError("range() step can't be 0.", line)
            return self._loop(name, body, (Q(i) for i in range(*nums)), env)
        it = self.eval(s[2], env)
        no_secret(it, line, "looped over")
        if isinstance(it, dict):
            it = list(it.keys())
        elif isinstance(it, str):
            it = list(it)
        elif isinstance(it, PyObj):
            try:
                it = [to_agni(x) for x in it.obj]
            except Exception as ex:
                raise py_error("looping", ex, line)
        elif not isinstance(it, list):
            raise AgniError("'for ... in' needs a list, map, text or range(), not %s." % type_name(it), line)
        return self._loop(name, body, list(it), env)

    def _loop(self, name, body, items, env):
        run = self.run
        for x in items:
            if STOP[0]:
                raise Stopped()
            e = Env(env)
            e.vars[name] = x
            try:
                run(body, e)
            except BreakLoop:
                break
            except ContinueLoop:
                continue

    def s_break(self, s, env):
        raise BreakLoop()

    def s_continue(self, s, env):
        raise ContinueLoop()

    def s_try(self, s, env):
        try:
            self.run(s[1], Env(env))
        except AgniError as err:
            e = Env(env)
            if s[2]:
                e.vars[s[2]] = err.msg
            self.run(s[3], e)

    def s_import(self, s, env):
        if not s[2]:
            return
        saved = self.file
        self.file = s[1]
        try:
            self.run(s[2], self.g)
        except AgniError as err:
            if err.file is None:
                err.file = s[1]
            raise
        finally:
            self.file = saved

    def s_nop(self, s, env):
        pass

    # ---- expressions
    def eval(self, e, env):
        return self.E[e[0]](e, env)

    def e_qty(self, e, env):
        if not e[2] and e[3] is None:
            return qplain(e[1]) if e[1].__class__ is Decimal else Q(e[1])
        return Q(e[1], e[2], e[3])

    def e_lit(self, e, env):
        return e[1]

    def e_nothing(self, e, env):
        return None

    def e_var(self, e, env):
        name = e[1]
        while env is not None:
            v = env.vars
            if name in v:
                return v[name]
            env = env.parent
        if True:
            raise AgniError("'%s' doesn't exist yet." % e[1], e[2], "Create it first with: let %s = ..." % e[1])

    def e_list(self, e, env):
        return [self.eval(x, env) for x in e[1]]

    def e_map(self, e, env):
        out = {}
        for k, v in e[1]:
            key = self.eval(k, env)
            no_secret(key, e[2], "used as map keys")
            try:
                out[key] = self.eval(v, env)
            except TypeError:
                raise AgniError("A %s can't be a map key." % type_name(key), e[2])
        return out

    def e_secret(self, e, env):
        v = self.eval(e[1], env)
        return v if isinstance(v, Secret) else Secret(v)

    def e_neg(self, e, env):
        v = self.eval(e[1], env)
        if isinstance(v, Q):
            return Q(-v.v, v.d, v.show)
        return arith("*", v, Q(-1), e[2])

    def e_not(self, e, env):
        return not truthy(self.eval(e[1], env), e[2])

    def e_to(self, e, env):
        v = self.eval(e[1], env)
        label, f, d = e[2]
        if isinstance(v, list):
            return [self._conv(x, label, f, d, e[3]) for x in v]
        return self._conv(v, label, f, d, e[3])

    def _conv(self, v, label, f, d, line):
        v = num_of(v, line)
        if v.d != d:
            raise AgniError("Can't convert %s into %s." % (describe(v.d), label), line,
                            "%s measures %s." % (label, describe(d)))
        return Q(v.v, v.d, (label, f))

    def e_bin(self, e, env):
        op, line = e[1], e[4]
        E = self.E
        if op == "and":
            return truthy(self.eval(e[2], env), line) and truthy(self.eval(e[3], env), line)
        if op == "or":
            return truthy(self.eval(e[2], env), line) or truthy(self.eval(e[3], env), line)
        x, y = e[2], e[3]
        a = E[x[0]](x, env)
        b = E[y[0]](y, env)
        # fast path: two plain numbers (no units, no display label) - the hot case in loops
        if type(a) is Q and type(b) is Q and not a.d and not b.d and a.show is None and b.show is None:
            f = FAST.get(op)
            if f is not None:
                av, bv = a.v, b.v
                try:
                    if op == "/" or op == "%":
                        if bv:
                            r = f(av, bv)
                            if op == "%" and r and (r < 0) != (bv < 0):
                                r += bv
                            return qplain(r)
                    else:
                        r = f(av, bv)
                        return r if r.__class__ is bool else qplain(r)
                except ArithmeticError:
                    pass                      # let the slow path report it nicely
        try:
            if op in ("==", "!=", "<", ">", "<=", ">=", "in"):
                return compare(op, a, b, line)
            return arith(op, a, b, line)
        except ArithmeticError as ex:
            raise AgniError("Maths error: %s." % (type(ex).__name__.replace("Operation", " operation")), line)

    def e_index(self, e, env):
        seq = self.eval(e[1], env)
        key = self.eval(e[2], env)
        line = e[3]
        no_secret(seq, line, "split into pieces")
        if isinstance(seq, dict):
            try:
                return seq[key]
            except (KeyError, TypeError):
                raise AgniError("The map has no key %s." % show(key, True), line,
                                "Check first with: if key in map { ... }   or use get(map, key, default)")
        if isinstance(seq, (list, str)):
            i = whole(key, line, "a whole-number position")
            if not -len(seq) <= i < len(seq):
                raise AgniError("Position %d is outside the %s (it has %d items)." %
                                (i, "list" if isinstance(seq, list) else "text", len(seq)), line,
                                "Positions start at 0.")
            return seq[i]
        if isinstance(seq, PyObj):
            try:
                return to_agni(seq.obj[to_py(key, line, self)])
            except AgniError:
                raise
            except Exception as ex:
                raise py_error("indexing", ex, line)
        raise AgniError("Only lists, maps and text can be indexed, not %s." % type_name(seq), line)

    def e_lambda(self, e, env):
        return Fn("anonymous", e[1], None, None, e[2], env, self.file)

    def e_attr(self, e, env):
        return get_attr(self.eval(e[1], env), e[2], e[3])

    def e_call(self, e, env):
        f = self.eval(e[1], env)
        args, kwargs = [], None
        for a in e[2]:
            if a[0] == "kwarg":
                if kwargs is None:
                    kwargs = {}
                kwargs[a[1]] = self.eval(a[2], env)
            else:
                args.append(self.eval(a, env))
        if isinstance(f, PyObj):
            return call_py(f, args, kwargs or {}, e[3], self)
        if kwargs:
            raise AgniError("Named inputs like %s=... only work with Python libraries." % next(iter(kwargs)), e[3])
        return self.call(f, args, e[3])

    def call(self, f, args, line):
        if isinstance(f, Builtin):
            try:
                return f.fn(args, line)
            except ArithmeticError as ex:
                raise AgniError("Maths error in %s(): the numbers are out of range (%s)." %
                                (f.name, type(ex).__name__), line)
            except (OverflowError, ValueError) as ex:
                raise AgniError("%s() can't handle that input (%s)." % (f.name, ex), line)
        if isinstance(f, PyObj):
            return call_py(f, args, {}, line, self)
        if not isinstance(f, Fn):
            raise AgniError("%s is not a function." % show(f, True), line)
        if len(args) != len(f.params):
            raise AgniError("%s needs %d input(s) but got %d." % (f.name, len(f.params), len(args)), line)
        if STOP[0]:
            raise Stopped()
        fe = Env(f.env)
        fe.vars.update(zip(f.params, args))
        saved_file = self.file
        self.file = f.file or saved_file
        self.depth += 1
        try:
            if self.depth > 3000:
                raise AgniError("Too many calls inside calls (over 3000 deep).", line,
                                "A function probably calls itself forever. Check its stopping rule.")
            if f.req is not None and not truthy(self.eval(f.req, fe), line):
                given = ", ".join("%s = %s" % (p, show(a, True)) for p, a in zip(f.params, args))
                raise AgniError("Contract broken: %s(%s) breaks its 'requires' rule." % (f.name, given), line,
                                "The call was blocked before anything ran, so nothing unsafe happened.",
                                file=saved_file)
            result = None
            try:
                self.run(f.body, fe)
            except Return as r:
                result = r.v
            if f.ens is not None:
                fe.vars["result"] = result
                if not truthy(self.eval(f.ens, fe), line):
                    raise AgniError("Contract broken: %s returned %s, which breaks its 'ensures' promise." %
                                    (f.name, show(result, True)), line, file=saved_file)
            return result
        except AgniError as err:
            if err.file is None:
                err.file = self.file
            raise
        finally:
            self.depth -= 1
            self.file = saved_file

