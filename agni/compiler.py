"""agnic: compiles Agni to C, then to a native program with any C compiler (clang, gcc, zig cc).

Units are checked at COMPILE time, so a km + s mix-up never becomes a program.
Compiled mode supports: numbers with units, true/false, text, secret text, nothing-returning and
value-returning functions (including recursion) with requires/ensures contracts, let/=/+= etc,
if/else, while, for i in range(...), break/continue, import, unit declarations, and the maths
builtins. Lists, maps, try/catch, text joining and file/web builtins need the interpreter.
"""
import os
import shutil
import subprocess
import sys
import tempfile

from .errors import AgniError, Unsupported
from .parser import Loader
from .units import dims_mul, dims_pow, dims_key, describe, dims_str


class T:
    """Compile-time type. kind: num | bool | str | secret | void | pending."""
    __slots__ = ("kind", "dims", "show", "isint")

    def __init__(self, kind, dims=None, show=None, isint=False):
        self.kind, self.dims, self.show, self.isint = kind, dims or {}, show, isint

    def key(self):
        return (self.kind, dims_key(self.dims), self.isint)


def NUM(d=None, show=None, isint=False):
    return T("num", d, show, isint)


PENDING = T("pending")
BOOL = T("bool")
STR = T("str")
VOID = T("void")


class Scope:
    def __init__(self, parent=None):
        self.vars, self.parent = {}, parent

    def find(self, name):
        s = self
        while s:
            if name in s.vars:
                return s.vars[name]
            s = s.parent
        return None


def c_string(s):
    out = []
    for ch in s:
        o = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif o < 32 or o == 127:
            out.append("\\%03o" % o)
        elif o > 127:
            out.append("".join("\\%03o" % b for b in ch.encode("utf-8")))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def c_double(v):
    r = repr(float(v))
    if r in ("inf", "-inf", "nan"):
        raise AgniError("The number %s is too big for compiled mode." % v)
    return r


MATH1 = {"sqrt", "abs", "exp", "log", "sin", "cos", "tan", "asin", "acos", "atan", "tanh",
         "sigmoid", "relu", "floor", "ceil"}


class Compiler:
    def __init__(self):
        self.globals = Scope()
        self.funcs = {}         # name -> fn ast
        self.specs = {}         # (name, sig) -> [cname, ret_type]
        self.fn_code = []
        self.protos = []
        self.global_decls = []
        self.n = 0
        self.file = None
        self.ret_stack = []     # return type being inferred for the function being compiled
        self.loop_depth = 0

    def fresh(self, base):
        self.n += 1
        return "%s_%d" % (base, self.n)

    def err(self, msg, line, hint=None):
        raise AgniError(msg, line, hint)

    def unsupported(self, what, line):
        raise Unsupported("%s isn't supported in compiled mode yet." % what, line,
                          "Run this file with the interpreter instead:  agni run <file>")

    # ------------------------------------------------------------ expressions
    def expr(self, e, sc):
        k = e[0]
        line = e[-1]
        if k == "qty":
            v, d, show = e[1], e[2], e[3]
            if not d and v == v.to_integral_value() and abs(v) < 2 ** 62 and not show:
                return "%dLL" % int(v), NUM(isint=True)
            return c_double(v), NUM(d, show)
        if k == "bool":
            return ("1" if e[1] else "0"), BOOL
        if k == "str":
            return c_string(e[1]), STR
        if k == "nothing":
            self.unsupported("'nothing'", line)
        if k == "attr":
            self.unsupported("Python libraries and '.name' access", line)
        if k == "var":
            found = sc.find(e[1])
            if found is None:
                if e[1] == "pi":
                    return "3.141592653589793", NUM()
                if e[1] in self.funcs:
                    self.unsupported("Using a function as a value", line)
                self.err("'%s' doesn't exist yet." % e[1], line, "Create it first with: let %s = ..." % e[1])
            t, cname = found
            return cname, t
        if k == "secret":
            c, t = self.expr(e[1], sc)
            if t.kind not in ("str", "secret"):
                self.unsupported("A secret that isn't text", line)
            return c, T("secret")
        if k == "neg":
            c, t = self.expr(e[1], sc)
            if t.kind == "pending":
                return "0", PENDING
            self.need_num(t, line)
            if t.isint:
                return "agni_neg_i(%s, %d)" % (c, line), t
            return "(-%s)" % c, t
        if k == "not":
            c, t = self.expr(e[1], sc)
            return "(!%s)" % self.cond(c, t, line), BOOL
        if k == "to":
            c, t = self.expr(e[1], sc)
            label, f, d = e[2]
            if t.kind == "pending":
                return "0", PENDING
            if t.kind != "num" or t.dims != d:
                self.err("Can't convert %s into %s." % (describe(t.dims) if t.kind == "num" else t.kind, label), line)
            return "((double)%s)" % c, NUM(d, (label, f))
        if k == "bin":
            return self.binop(e, sc)
        if k == "call":
            return self.call(e, sc)
        if k == "list":
            self.unsupported("Lists", line)
        if k == "map":
            self.unsupported("Maps", line)
        if k == "index":
            self.unsupported("Indexing", line)
        if k == "lambda":
            self.unsupported("Functions without names", line)
        self.unsupported("This expression", line)

    def need_num(self, t, line):
        if t.kind != "num":
            self.err("Expected a number but got %s." % {"str": "text", "bool": "true/false", "secret": "a secret",
                                                         "void": "nothing"}.get(t.kind, t.kind), line)

    def cond(self, c, t, line):
        if t.kind == "secret":
            self.err("A secret can't be used as a yes/no condition.", line)
        if t.kind == "str":
            return "(%s[0] != 0)" % c
        if t.kind == "void":
            self.err("This gives nothing, so it can't be a condition.", line)
        return c

    def binop(self, e, sc):
        op, line = e[1], e[4]
        a, ta = self.expr(e[2], sc)
        b, tb = self.expr(e[3], sc)
        if op in ("and", "or"):
            return "(%s %s %s)" % (self.cond(a, ta, line), "&&" if op == "and" else "||", self.cond(b, tb, line)), BOOL
        if ta.kind == "pending" or tb.kind == "pending":
            if op in ("==", "!=", "<", ">", "<=", ">="):
                return "0", BOOL
            return "0", PENDING
        if op == "in":
            self.unsupported("'in'", line)
        if op in ("==", "!=", "<", ">", "<=", ">="):
            textish = ("str", "secret")
            if ta.kind in textish or tb.kind in textish:
                if ta.kind not in textish or tb.kind not in textish:
                    return ("0" if op == "==" else "1"), BOOL
                if op not in ("==", "!="):
                    if "secret" in (ta.kind, tb.kind):
                        self.err("Secrets can only be checked with == or !=.", line)
                    return "(strcmp(%s, %s) %s 0)" % (a, b, op), BOOL
                fn = "agni_secret_eq" if "secret" in (ta.kind, tb.kind) else "agni_str_eq"
                return "(%s%s(%s, %s))" % ("" if op == "==" else "!", fn, a, b), BOOL
            if ta.kind == "bool" or tb.kind == "bool":
                if ta.kind != tb.kind or op not in ("==", "!="):
                    self.err("Can't compare %s with %s using %s." % (ta.kind, tb.kind, op), line)
                return "((%s) %s (%s))" % (a, op, b), BOOL
            self.need_num(ta, line); self.need_num(tb, line)
            if ta.dims != tb.dims and not (self.is_zero(e[2]) or self.is_zero(e[3])):
                self.err("Unit mismatch: can't compare %s with %s." % (describe(ta.dims), describe(tb.dims)), line,
                         "Caught at compile time, before the program even exists.")
            if ta.isint and tb.isint:
                return "(%s %s %s)" % (a, op, b), BOOL
            if op == "==":
                return "agni_eq(%s, %s)" % (a, b), BOOL
            if op == "!=":
                return "(!agni_eq(%s, %s))" % (a, b), BOOL
            return "(%s %s %s)" % (a, op, b), BOOL
        if op == "+" and (ta.kind in ("str", "secret") or tb.kind in ("str", "secret")):
            self.unsupported("Joining text with +", line)
        self.need_num(ta, line); self.need_num(tb, line)
        both_int = ta.isint and tb.isint
        if op in "+-":
            if ta.dims != tb.dims:
                self.err("Unit mismatch: can't %s %s and %s." % ("add" if op == "+" else "subtract",
                         describe(ta.dims), describe(tb.dims)), line,
                         "Caught at compile time: this bug can never reach a rocket.")
            show = ta.show if (ta.show == tb.show or not tb.show) else None
            if both_int:
                return "agni_%s_i(%s, %s, %d)" % ("add" if op == "+" else "sub", a, b, line), NUM(isint=True)
            return "(%s %s %s)" % (a, op, b), NUM(ta.dims, show)
        if op == "*":
            show = (ta.show or tb.show) if not (ta.dims and tb.dims) else None
            if both_int:
                return "agni_mul_i(%s, %s, %d)" % (a, b, line), NUM(isint=True)
            return "(%s * %s)" % (a, b), NUM(dims_mul(ta.dims, tb.dims), show)
        if op == "/":
            return "agni_div(%s, %s, %d)" % (a, b, line), NUM(dims_mul(ta.dims, tb.dims, -1),
                                                              ta.show if not tb.dims else None)
        if op == "%":
            if tb.dims and ta.dims != tb.dims:
                self.err("Unit mismatch: can't take %s %% %s." % (describe(ta.dims), describe(tb.dims)), line)
            if both_int:
                return "agni_mod_i(%s, %s, %d)" % (a, b, line), NUM(isint=True)
            return "agni_mod(%s, %s, %d)" % (a, b, line), NUM(ta.dims, ta.show)
        if op == "**":
            if tb.dims:
                self.err("A power can't have a unit.", line)
            if ta.dims:
                lit = e[3]
                if lit[0] != "qty" or lit[1] != lit[1].to_integral_value():
                    self.err("A number with a unit can only be raised to a fixed whole power.", line)
                return "pow(%s, %s)" % (a, b), NUM(dims_pow(ta.dims, int(lit[1])))
            return "agni_pow(%s, %s, %d)" % (a, b, line), NUM()
        if op == "@":
            self.unsupported("@ (dot product)", line)
        self.unsupported("The operator %s" % op, line)

    @staticmethod
    def is_zero(e):
        return e[0] == "qty" and e[1] == 0

    def call(self, e, sc):
        fn, line = e[1], e[3]
        if fn[0] != "var":
            self.unsupported("Calling something that isn't a named function", line)
        name = fn[1]
        if any(a[0] == "kwarg" for a in e[2]):
            self.unsupported("Named inputs (name=value)", line)
        args = [self.expr(a, sc) for a in e[2]]
        user = sc.find(name) is None and name in self.funcs
        if not user:
            return self.builtin(name, args, line)
        ast = self.funcs[name]
        if len(args) != len(ast[2]):
            self.err("%s needs %d input(s) but got %d." % (name, len(ast[2]), len(args)), line)
        if any(t.kind == "pending" for _, t in args):
            return "0", PENDING
        cname, ret = self.specialize(name, [t for _, t in args], line)
        call = "%s(%s)" % (cname, ", ".join(["%d" % line] + [c for c, _ in args]))
        return call, ret

    def builtin(self, name, args, line):
        def one():
            if len(args) != 1:
                self.err("%s() takes 1 input, got %d." % (name, len(args)), line)
            c, t = args[0]
            if t.kind == "pending":
                return None, None
            self.need_num(t, line)
            return c, t

        if name == "print":
            return self.print_call(args), VOID
        if name == "write":
            return self.print_call(args, newline=False), VOID
        if name in MATH1:
            c, t = one()
            if c is None:
                return "0", PENDING
            if name == "abs":
                return ("agni_abs_i(%s, %d)" % (c, line) if t.isint else "fabs(%s)" % c), t
            if name == "relu":
                return ("(%s > 0 ? %s : 0)" % (c, c) if t.isint else "fmax(%s, 0.0)" % c), t
            if name in ("floor", "ceil"):
                if t.show:
                    f = c_double(t.show[1])
                    return "(%s((%s)/%s)*%s)" % (name, c, f, f), NUM(t.dims, t.show)
                return "%s(%s)" % (name, c), NUM(t.dims)
            if name == "sqrt":
                if any(v % 2 for v in t.dims.values()):
                    self.err("Can't take the square root of %s." % describe(t.dims), line)
                return "agni_sqrt(%s, %d)" % (c, line), NUM({k: v // 2 for k, v in t.dims.items()})
            if t.dims:
                self.err("%s() needs a plain number, not %s." % (name, describe(t.dims)), line)
            if name == "sigmoid":
                return "(1.0/(1.0+exp(-(double)(%s))))" % c, NUM()
            if name == "log":
                return "agni_log(%s, %d)" % (c, line), NUM()
            return "%s(%s)" % (name, c), NUM()
        if name == "round":
            if not args or len(args) > 2:
                self.err("round() takes 1 or 2 inputs.", line)
            c, t = args[0]
            if t.kind == "pending":
                return "0", PENDING
            self.need_num(t, line)
            places = args[1][0] if len(args) > 1 else "0"
            if t.isint:
                return c, t
            if t.show:
                f = c_double(t.show[1])
                return "(agni_round((%s)/%s, %s)*%s)" % (c, f, places, f), t
            return "agni_round(%s, %s)" % (c, places), t
        if name in ("min", "max"):
            if len(args) != 2:
                self.unsupported("%s() with other than 2 inputs" % name, line)
            (a, ta), (b, tb) = args
            if "pending" in (ta.kind, tb.kind):
                return "0", PENDING
            self.need_num(ta, line); self.need_num(tb, line)
            if ta.dims != tb.dims:
                self.err("Unit mismatch in %s(): %s and %s." % (name, describe(ta.dims), describe(tb.dims)), line)
            op = "<" if name == "min" else ">"
            if ta.isint and tb.isint:
                return "agni_%s_i(%s, %s)" % (name, a, b), ta
            return "f%s(%s, %s)" % (name, a, b), NUM(ta.dims, ta.show if ta.show == tb.show else None)
        if name == "assert":
            if not args or len(args) > 2:
                self.err("assert() takes 1 or 2 inputs.", line)
            c, t = args[0]
            msg = "Check failed."
            if len(args) == 2:
                if args[1][1].kind != "str":
                    self.unsupported("assert() with a message that isn't plain text", line)
                return "agni_check(%s, %d, %s)" % (self.cond(c, t, line), line, args[1][0]), VOID
            return "agni_check(%s, %d, %s)" % (self.cond(c, t, line), line, c_string(msg)), VOID
        if name == "error":
            if len(args) != 1 or args[0][1].kind != "str":
                self.unsupported("error() with a message that isn't plain text", line)
            return "agni_fail_msg(%d, %s)" % (line, args[0][0]), VOID
        if name == "exit":
            c = args[0][0] if args else "0"
            return "exit((int)(%s))" % c, VOID
        if name == "clock":
            return "agni_clock()", NUM({"s": 1})
        if name == "range":
            self.unsupported("range() outside a for loop", line)
        if name in ("hash", "sha256", "reveal"):
            if name == "reveal":
                self.err("Secrets can't be revealed with print or logs.", line)
            self.unsupported("%s()" % name, line)
        self.unsupported("The builtin %s()" % name if name in BUILTIN_NAMES else "Calling '%s' (not defined)" % name,
                         line)

    def print_call(self, args, newline=True):
        parts = []
        for i, (c, t) in enumerate(args):
            sep = "" if i == 0 or not newline else 'fputs(" ", stdout); '
            if t.kind == "pending":
                continue
            if t.kind == "str":
                parts.append(sep + "fputs(%s, stdout);" % c)
            elif t.kind == "secret":
                parts.append(sep + 'fputs("******", stdout);')
            elif t.kind == "bool":
                parts.append(sep + 'fputs((%s) ? "true" : "false", stdout);' % c)
            elif t.kind == "void":
                self.err("print() was given something that produces nothing.", None)
            else:
                if t.show:
                    label, f = t.show
                    parts.append(sep + "agni_print_num((double)(%s)/%s); fputs(%s, stdout);" %
                                 (c, c_double(f), c_string(" " + label)))
                elif t.isint:
                    parts.append(sep + 'printf("%%lld", (long long)(%s));' % c)
                else:
                    u = dims_str(t.dims)
                    parts.append(sep + "agni_print_num(%s);%s" % (c, (" fputs(%s, stdout);" % c_string(" " + u)) if u else ""))
        return "do { %s%s } while (0)" % (" ".join(parts), ' fputc(\'\\n\', stdout);' if newline else "")

    # ------------------------------------------------------------ functions
    def specialize(self, name, sig, line):
        key = (name, tuple(t.key() for t in sig))
        if key in self.specs:
            cname, ret = self.specs[key]
            return cname, (ret if ret is not None else PENDING)
        cname = self.fresh("f_" + name)
        self.specs[key] = [cname, None]
        _, _, params, req, ens, body, fline = self.funcs[name]
        # pass 1 infers the return type (recursive calls are 'pending'); pass 2 generates the code
        ret = self.compile_fn(name, cname, params, sig, req, ens, body, dry=True)
        self.specs[key] = [cname, ret]
        ret2 = self.compile_fn(name, cname, params, sig, req, ens, body, dry=False)
        if ret2.key() != ret.key():
            self.err("Can't work out what %s() returns in compiled mode." % name, line,
                     "Make sure it has a non-recursive 'return' (a base case).")
        return cname, ret

    def compile_fn(self, name, cname, params, sig, req, ens, body, dry):
        saved = (list(self.global_decls), list(self.fn_code), list(self.protos), dict(self.specs), self.n)
        sc = Scope(self.globals)
        pnames = []
        for p, t in zip(params, sig):
            pc = self.fresh("p_" + p)
            sc.vars[p] = (t, pc)
            pnames.append(pc)
        self.ret_stack.append(None)
        saved_loop = self.loop_depth
        self.loop_depth = 0
        try:
            pre = ""
            if req is not None:
                c, t = self.expr(req, sc)
                pre = ('if (!(%s)) agni_fail(agni_line, "Contract broken: %s was called with inputs that break its '
                       '\'requires\' rule.", "The call was blocked before anything ran, so nothing unsafe happened.");'
                       % (self.cond(c, t, None), name))
            body_code = self.block(body, sc)
            ret = self.ret_stack[-1] or VOID
        finally:
            self.ret_stack.pop()
            self.loop_depth = saved_loop
        if dry:
            self.global_decls, self.fn_code, self.protos, self.specs, self.n = saved
            return ret
        ctype = self.ctype(ret)
        lines = [pre]
        if ret.kind != "void":
            lines.append("%s v_result = 0;" % ctype)
        lines.append(body_code)
        lines.append("agni_done: ;")
        if ens is not None:
            sc2 = Scope(sc)
            sc2.vars["result"] = (ret, "v_result")
            c, t = self.expr(ens, sc2)
            lines.append('if (!(%s)) agni_fail(agni_line, "Contract broken: %s returned a result that breaks its '
                         '\'ensures\' promise.", 0);' % (self.cond(c, t, None), name))
        lines.append("return v_result;" if ret.kind != "void" else "return;")
        ptypes = ", ".join(["int agni_line"] + ["%s %s" % (self.ctype(t), pc) for t, pc in zip(sig, pnames)])
        head = "static %s %s(%s)" % (ctype, cname, ptypes)
        self.protos.append(head + ";")
        self.fn_code.append(head + " {\n  (void)agni_line;\n  " + "\n  ".join(l for l in lines if l) + "\n}\n")
        return ret

    # ------------------------------------------------------------ statements
    def block(self, stmts, sc):
        return " ".join(filter(None, (self.stmt(s, sc) for s in stmts)))

    def ctype(self, t):
        if t.kind in ("str", "secret"):
            return "const char*"
        if t.kind == "bool":
            return "int"
        if t.kind == "void":
            return "void"
        return "long long" if t.isint else "double"

    def stmt(self, s, sc):
        k = s[0]
        line = s[-1]
        if k == "let":
            c, t = self.expr(s[2], sc)
            if t.kind == "void":
                self.err("This gives nothing, so there is nothing to store.", line)
            cname = self.fresh("v_" + s[1])
            sc.vars[s[1]] = (t, cname)
            if sc is self.globals:
                self.global_decls.append("static %s %s;" % (self.ctype(t), cname))
                return "%s = %s;" % (cname, c)
            return "%s %s = %s;" % (self.ctype(t), cname, c)
        if k == "set":
            found = sc.find(s[1])
            if found is None:
                self.err("Can't change '%s' because it was never created." % s[1], line, "Use: let %s = ..." % s[1])
            t0, cname = found
            c, t = self.expr(s[2], sc)
            if t.kind == "pending":
                return ""
            if t.kind != t0.kind or t.dims != t0.dims:
                self.err("'%s' holds %s, so it can't be changed to %s." % (
                    s[1], describe(t0.dims) if t0.kind == "num" else t0.kind,
                    describe(t.dims) if t.kind == "num" else t.kind), line, "Units never silently change in Agni.")
            if t0.isint and not t.isint:
                self.err("'%s' holds whole numbers, but this gives a decimal." % s[1], line,
                         "In compiled mode, create it with a decimal, e.g. let %s = 0.0" % s[1])
            return "%s = %s;" % (cname, c)
        if k == "setindex":
            self.unsupported("Changing list or map items", line)
        if k == "fn":
            if sc is not self.globals:
                self.unsupported("Functions defined inside blocks or functions", line)
            self.funcs[s[1]] = s
            return ""
        if k == "return":
            if s[1] is None:
                t, c = VOID, None
            else:
                c, t = self.expr(s[1], sc)
            if t.kind == "pending":
                return ""
            prev = self.ret_stack[-1]
            if prev is not None and prev.key() != t.key():
                if prev.kind == t.kind == "num" and prev.dims == t.dims:
                    t = NUM(t.dims)       # mix of whole and decimal numbers: use decimals
                else:
                    self.err("This function returns different kinds of values in different places.", line)
            self.ret_stack[-1] = t
            if c is None:
                return "goto agni_done;"
            return "{ v_result = %s; goto agni_done; }" % c
        if k == "if":
            c, t = self.expr(s[1], sc)
            out = "if (%s) { %s }" % (self.cond(c, t, line), self.block(s[2], Scope(sc)))
            if s[3]:
                out += " else { %s }" % self.block(s[3], Scope(sc))
            return out
        if k == "while":
            c, t = self.expr(s[1], sc)
            self.loop_depth += 1
            body = self.block(s[2], Scope(sc))
            self.loop_depth -= 1
            return "while (%s) { %s }" % (self.cond(c, t, line), body)
        if k == "for":
            it = s[2]
            if not (it[0] == "call" and it[1][0] == "var" and it[1][1] == "range" and sc.find("range") is None):
                self.unsupported("for loops over anything but range()", line)
            rargs = [self.expr(a, sc) for a in it[2]]
            if not 1 <= len(rargs) <= 3:
                self.err("range() takes 1 to 3 inputs.", line)
            for c, t in rargs:
                if t.kind != "num" or not t.isint:
                    self.err("range() needs whole numbers without units.", line)
            lo, hi, step = ("0LL", rargs[0][0], "1LL") if len(rargs) == 1 else \
                (rargs[0][0], rargs[1][0], rargs[2][0] if len(rargs) == 3 else "1LL")
            inner = Scope(sc)
            v = self.fresh("v_" + s[1])
            inner.vars[s[1]] = (NUM(isint=True), v)
            end, st = self.fresh("end"), self.fresh("step")
            self.loop_depth += 1
            body = self.block(s[3], inner)
            self.loop_depth -= 1
            return ("{ long long %s = %s, %s = %s; if (%s == 0) agni_fail(%d, \"range() step can't be 0.\", 0); "
                    "for (long long %s = %s; %s > 0 ? %s < %s : %s > %s; %s += %s) { %s } }" %
                    (end, hi, st, step, st, line, v, lo, st, v, end, v, end, v, st, body))
        if k == "break":
            return "break;"
        if k == "continue":
            return "continue;"
        if k == "try":
            self.unsupported("try/catch", line)
        if k == "import":
            return self.block(s[2], self.globals) if sc is self.globals else self.unsupported("import inside a block", line)
        if k == "nop":
            return ""
        if k == "expr":
            c, _ = self.expr(s[1], sc)
            return c + ";"
        self.unsupported("This statement", line)

    def compile_ast(self, prog):
        main_body = self.block(prog, self.globals)
        return (RUNTIME + "\n".join(self.global_decls) + "\n\n" + "\n".join(self.protos) + "\n\n" +
                "\n".join(self.fn_code) + "\nint main(void) {\n  " +
                main_body + "\n  return 0;\n}\n")


def compile_source(src, file="<string>"):
    prog = Loader().parse(src, file)
    return Compiler().compile_ast(prog)


from .builtins import make_builtins as _mb  # noqa: E402  (names only, for messages)
BUILTIN_NAMES = set()
try:
    class _Dummy:
        loader = None
        out = sys.stdout
        argv = []
    BUILTIN_NAMES = set(_mb(_Dummy()).keys())
except Exception:   # pragma: no cover
    pass


RUNTIME = r'''/* generated by agnic 1.0 - https://github.com/sun1-lucky/agni */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>

static void agni_fail(int line, const char *msg, const char *hint) {
  fflush(stdout);
  fprintf(stderr, "\n[Agni] Error on line %d: %s\n", line, msg);
  if (hint) fprintf(stderr, "[Agni] Hint: %s\n", hint);
  exit(1);
}
static void agni_fail_msg(int line, const char *msg) { agni_fail(line, msg, 0); }
static void agni_check(int ok, int line, const char *msg) {
  if (!ok) { char buf[512]; snprintf(buf, sizeof buf, "Check failed: %s", msg); agni_fail(line, buf, 0); }
}
static int agni_eq(double a, double b) {
  double d = fabs(a - b), m = fmax(fabs(a), fabs(b));
  return d <= 1e-12 * (m > 1 ? m : 1);   /* 0.1 + 0.2 == 0.3 is true */
}
static int agni_str_eq(const char *a, const char *b) { return strcmp(a, b) == 0; }
static int agni_secret_eq(const char *a, const char *b) {   /* constant-time compare */
  size_t la = strlen(a), lb = strlen(b), n = la > lb ? la : lb, i; unsigned char d = (unsigned char)(la != lb);
  for (i = 0; i < n; i++) d |= (unsigned char)((i < la ? a[i] : 0) ^ (i < lb ? b[i] : 0));
  return d == 0;
}
#define AGNI_OVF "Whole number too big (over 9 quintillion).", "Use a decimal like 1.0 for huge values."
static long long agni_add_i(long long a, long long b, int line) { long long r; if (__builtin_add_overflow(a, b, &r)) agni_fail(line, AGNI_OVF); return r; }
static long long agni_sub_i(long long a, long long b, int line) { long long r; if (__builtin_sub_overflow(a, b, &r)) agni_fail(line, AGNI_OVF); return r; }
static long long agni_mul_i(long long a, long long b, int line) { long long r; if (__builtin_mul_overflow(a, b, &r)) agni_fail(line, AGNI_OVF); return r; }
static long long agni_neg_i(long long a, int line) { if (a == (-9223372036854775807LL - 1)) agni_fail(line, AGNI_OVF); return -a; }
static long long agni_abs_i(long long a, int line) { return a < 0 ? agni_neg_i(a, line) : a; }
static long long agni_min_i(long long a, long long b) { return a < b ? a : b; }
static long long agni_max_i(long long a, long long b) { return a > b ? a : b; }
static long long agni_mod_i(long long a, long long b, int line) {
  long long r; if (b == 0) agni_fail(line, "Division by zero (in %).", 0);
  if (b == -1) return 0;
  r = a % b; if (r != 0 && ((r < 0) != (b < 0))) r += b; return r;
}
static double agni_mod(double a, double b, int line) {
  double r; if (b == 0) agni_fail(line, "Division by zero (in %).", 0);
  r = fmod(a, b); if (r != 0 && ((r < 0) != (b < 0))) r += b; return r;
}
static double agni_div(double a, double b, int line) { if (b == 0) agni_fail(line, "Division by zero.", 0); return a / b; }
static double agni_sqrt(double a, int line) { if (a < 0) agni_fail(line, "Can't take the square root of a negative number.", 0); return sqrt(a); }
static double agni_log(double a, int line) { if (a <= 0) agni_fail(line, "log() needs a number above 0.", 0); return log(a); }
static double agni_pow(double a, double b, int line) {
  double r = pow(a, b);
  if (isnan(r)) agni_fail(line, "Can't raise a negative number to a fractional power.", 0);
  if (isinf(r)) agni_fail(line, "That power is too big to calculate.", 0);
  return r;
}
static double agni_round(double x, double p) {
  double f = pow(10, p), y = x * f, r = floor(fabs(y) + 0.5);
  if (fabs(fabs(y) - floor(fabs(y)) - 0.5) < 1e-9) r = floor(fabs(y)) + 1;  /* half away from zero */
  return (y < 0 ? -r : r) / f;
}
static double agni_clock(void) { return (double)clock() / CLOCKS_PER_SEC; }
static void agni_print_num(double x) {
  char buf[64]; int n;
  if (x == 0) x = 0;  /* no -0 */
  if (isnan(x) || isinf(x)) { fputs(isnan(x) ? "NaN" : (x > 0 ? "Infinity" : "-Infinity"), stdout); return; }
  if (x == floor(x) && fabs(x) < 1e15) { printf("%.0f", x); return; }
  if (fabs(x) >= 1e15) { printf("%.15g", x); return; }
  if (fabs(x) < 5e-11) { printf("%g", x); return; }
  { int digits = (int)floor(log10(fabs(x))) + 1, dec = 15 - (digits > 0 ? digits : 0);
    if (dec > 10) dec = 10; if (dec < 0) dec = 0;
    n = snprintf(buf, sizeof buf, "%.*f", dec, x); }
  while (n > 1 && buf[n - 1] == '0') buf[--n] = 0;
  if (n > 1 && buf[n - 1] == '.') buf[--n] = 0;
  fputs(buf, stdout);
}

'''


# ---------------------------------------------------------------- building
def find_cc(preferred=None):
    if preferred:
        return preferred.split()
    env = os.environ.get("CC")
    if env:
        return env.split()
    for cc in ("clang", "gcc", "cc"):
        if shutil.which(cc):
            return [cc]
    try:
        import ziglang  # noqa: F401
        return [sys.executable, "-m", "ziglang", "cc"]
    except ImportError:
        return None


def build(c_code, out_path, cc=None, opt="-O2"):
    compiler = find_cc(cc)
    if not compiler:
        raise FileNotFoundError("no C compiler")
    fd, c_path = tempfile.mkstemp(suffix=".c", prefix="agni_")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(c_code)
    try:
        cmd = compiler + [opt, "-std=gnu99", "-o", out_path, c_path]
        if os.name != "nt":
            cmd.append("-lm")      # Windows has maths in the C runtime; there is no m.lib
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr.strip() or "C compiler failed")
    finally:
        os.unlink(c_path)
    return out_path
