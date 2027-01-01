"""Parser: tokens -> a tree of plain tuples (fast and easy to walk).

Statements
  ("let", name, expr, line)            ("set", name, expr, line)
  ("setindex", seq, index, expr, line) ("expr", expr, line)
  ("fn", name, params, requires, ensures, body, line)
  ("return", expr|None, line)          ("if", cond, body, else_body, line)
  ("while", cond, body, line)          ("for", name, iterable, body, line)
  ("break", line) ("continue", line)   ("try", body, err_name, handler, line)
  ("import", path, stmts, line)        ("nop", line)
Expressions
  ("qty", base_value, dims, show, line)  ("str", s, line) ("bool", b, line) ("nothing", line)
  ("var", name, line) ("list", items, line) ("map", pairs, line) ("secret", e, line)
  ("neg", e, line) ("not", e, line) ("to", e, (label, factor, dims), line)
  ("bin", op, a, b, line) ("index", seq, idx, line) ("call", f, args, line)
  ("lambda", params, body, line)      ("attr", e, name, line)
  call arguments may include ("kwarg", name, expr, line) for Python libraries: f(x, color="red")
"""
import os
from decimal import Decimal, InvalidOperation

from .errors import AgniError, SOURCES
from .lexer import lex
from .units import new_units, dims_mul, dims_pow

COMPOUND = {"+=": "+", "-=": "-", "*=": "*", "/=": "/", "%=": "%"}
STD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "std")


class Loader:
    """Shared state for one program: its unit table and the modules already imported."""

    def __init__(self):
        self.units = new_units()
        self.done = set()      # absolute paths already included
        self.stack = []        # paths being parsed (to catch import cycles)

    def resolve(self, path, from_file, line):
        name = path if path.endswith(".agni") else path + ".agni"
        roots = []
        if from_file and from_file not in ("<repl>", "<string>"):
            roots.append(os.path.dirname(os.path.abspath(from_file)))
        else:
            roots.append(os.getcwd())
        roots += [p for p in os.environ.get("AGNI_PATH", "").split(os.pathsep) if p]
        roots.append(STD_DIR)
        for r in roots:
            full = os.path.abspath(os.path.join(r, name))
            if os.path.isfile(full):
                return full
        raise AgniError("Can't find the module '%s'." % path, line, "Looked in: " + ", ".join(roots), file=from_file)

    def parse_file(self, full, line=None, from_file=None):
        if full in self.stack:
            raise AgniError("Import loop: %s imports itself (through %s)." %
                            (os.path.basename(full), " -> ".join(os.path.basename(s) for s in self.stack)),
                            line, file=from_file)
        try:
            with open(full, encoding="utf-8") as fh:
                src = fh.read()
        except OSError as ex:
            raise AgniError("Can't read '%s': %s" % (full, ex.strerror), line, file=from_file)
        return self.parse(src, full)

    def parse(self, src, file="<string>"):
        SOURCES[file] = src
        self.stack.append(file)
        try:
            return Parser(lex(src, file), self, file).program()
        finally:
            self.stack.pop()


def parse(src, file="<string>", loader=None):
    return (loader or Loader()).parse(src, file)


class Parser:
    def __init__(self, toks, loader, file):
        self.t, self.i, self.loader, self.file = toks, 0, loader, file
        self.units = loader.units
        self.fn_depth = 0
        self.loop_depth = 0

    # ------------------------------------------------------------ helpers
    def err(self, msg, tk=None, hint=None):
        tk = tk or self.peek()
        return AgniError(msg, tk[2], hint, file=self.file, col=tk[3])

    def peek(self, k=0):
        return self.t[min(self.i + k, len(self.t) - 1)]

    def at(self, kind, val=None):
        tk = self.peek()
        return tk[0] == kind and (val is None or tk[1] == val)

    def at_op(self, *vals):
        tk = self.peek()
        return tk[0] == "op" and tk[1] in vals

    def eat(self, kind, val=None):
        tk = self.peek()
        if not self.at(kind, val):
            want = val or {"id": "a name", "str": "text", "num": "a number"}.get(kind, kind)
            got = tk[1] or "the end of the file"
            hint = None
            if tk[0] == "kw" and kind == "id":
                hint = "'%s' is a reserved word in Agni; pick another name." % tk[1]
            raise self.err("Expected '%s' but found '%s'." % (want, got), tk, hint)
        self.i += 1
        return tk

    def skip_semis(self):
        while self.at_op(";"):
            self.i += 1

    # ------------------------------------------------------------ statements
    def program(self):
        out = []
        self.skip_semis()
        while not self.at("eof"):
            out.append(self.stmt())
            self.skip_semis()
        return out

    def block(self):
        self.eat("op", "{")
        out = []
        self.skip_semis()
        while not self.at_op("}"):
            if self.at("eof"):
                raise self.err("A block opened with '{' was never closed with '}'.")
            out.append(self.stmt())
            self.skip_semis()
        self.eat("op", "}")
        return out

    def loop_body(self):
        self.loop_depth += 1
        try:
            return self.block()
        finally:
            self.loop_depth -= 1

    def fn_rest(self):
        self.eat("op", "(")
        params = []
        while not self.at_op(")"):
            p = self.eat("id")[1]
            if p in params:
                raise self.err("The input name '%s' is used twice." % p)
            params.append(p)
            if not self.at_op(")"):
                self.eat("op", ",")
        self.eat("op", ")")
        return params

    def fn_body(self):
        saved = self.loop_depth
        self.fn_depth += 1; self.loop_depth = 0
        try:
            return self.block()
        finally:
            self.fn_depth -= 1; self.loop_depth = saved

    def stmt(self):
        tk = self.peek()
        line = tk[2]
        if tk[0] == "kw":
            w = tk[1]
            if w == "secret":
                self.i += 1; self.eat("kw", "let")
                name = self.eat("id")[1]; self.eat("op", "=")
                return ("let", name, ("secret", self.expr(), line), line)
            if w == "let":
                self.i += 1; name = self.eat("id")[1]; self.eat("op", "=")
                return ("let", name, self.expr(), line)
            if w == "fn" and self.peek(1)[0] == "id":
                self.i += 1; name = self.eat("id")[1]
                params = self.fn_rest()
                req = ens = None
                if self.at("kw", "requires"):
                    self.i += 1; req = self.expr()
                if self.at("kw", "ensures"):
                    self.i += 1; ens = self.expr()
                return ("fn", name, params, req, ens, self.fn_body(), line)
            if w == "return":
                self.i += 1
                if self.fn_depth == 0:
                    raise self.err("'return' only works inside a function.", tk)
                nxt = self.peek()
                if (nxt[0] == "op" and nxt[1] in "};") or nxt[0] == "eof" or nxt[2] != line:
                    return ("return", None, line)
                return ("return", self.expr(), line)
            if w in ("break", "continue"):
                self.i += 1
                if self.loop_depth == 0:
                    raise self.err("'%s' only works inside a loop." % w, tk)
                return (w, line)
            if w == "if":
                self.i += 1; cond = self.expr(); body = self.block(); other = []
                if self.at("kw", "else"):
                    self.i += 1
                    other = [self.stmt()] if self.at("kw", "if") else self.block()
                return ("if", cond, body, other, line)
            if w == "while":
                self.i += 1; cond = self.expr()
                return ("while", cond, self.loop_body(), line)
            if w == "for":
                self.i += 1; name = self.eat("id")[1]; self.eat("kw", "in")
                it = self.expr()
                return ("for", name, it, self.loop_body(), line)
            if w == "try":
                self.i += 1; body = self.block()
                self.eat("kw", "catch")
                name = self.eat("id")[1] if self.at("id") else None
                return ("try", body, name, self.block(), line)
            if w == "import":
                self.i += 1
                path = self.eat("str")[1]
                full = self.loader.resolve(path, self.file, line)
                if full in self.loader.done:
                    return ("import", full, [], line)
                stmts = self.loader.parse_file(full, line, self.file)
                self.loader.done.add(full)
                return ("import", full, stmts, line)
            if w == "unit":
                self.i += 1
                return self.unit_decl(line)
        e = self.expr()
        if self.at_op("=", *COMPOUND):
            optk = self.eat("op")
            op = optk[1]
            rhs = self.expr()
            if op != "=":
                rhs = ("bin", COMPOUND[op], e, rhs, optk[2])
            if e[0] == "var":
                return ("set", e[1], rhs, line)
            if e[0] == "index":
                return ("setindex", e[1], e[2], rhs, line)
            raise self.err("You can only assign to a name or a list/map item.", optk)
        return ("expr", e, line)

    def unit_decl(self, line):
        nametk = self.eat("id")
        name = nametk[1]
        if name in self.units:
            raise self.err("'%s' is already a unit." % name, nametk)
        if not self.at_op("="):
            self.units[name] = (Decimal(1), {name: 1})     # a brand-new dimension, e.g. usd
            return ("nop", line)
        self.eat("op", "=")
        factor, dims = Decimal(1), {}
        if self.at("num"):
            factor = self.number(self.eat("num"))
            if self.at("id") and self.peek()[1] in self.units:
                _, f, dims = self.unit_expr()
                factor *= f
        else:
            _, factor, dims = self.unit_expr()
        self.units[name] = (factor, dims)
        return ("nop", line)

    # ------------------------------------------------------------ units
    def number(self, tk):
        try:
            return Decimal(tk[1])
        except InvalidOperation:
            raise self.err("'%s' is not a valid number." % tk[1], tk)

    def unit_atom(self):
        tk = self.eat("id")
        if tk[1] not in self.units:
            raise self.err("'%s' is not a unit I know." % tk[1], tk,
                           "Declare your own with: unit %s   or   unit %s = 1000 m" % (tk[1], tk[1]))
        f, d = self.units[tk[1]]
        label = tk[1]
        if self.at_op("^"):
            self.i += 1
            neg = False
            if self.at_op("-"):
                self.i += 1; neg = True
            ptk = self.eat("num")
            try:
                p = int(ptk[1])
            except ValueError:
                raise self.err("A unit power must be a whole number.", ptk)
            p = -p if neg else p
            f, d = f ** p, dims_pow(d, p)
            label += "^" + ("-" if neg else "") + ptk[1]
        return label, f, d, tk[2]

    def unit_expr(self, same_line=None):
        label, f, d, line = self.unit_atom()
        while self.at_op("/", "*"):
            optk, nxt = self.peek(), self.peek(1)
            if not (nxt[0] == "id" and nxt[1] in self.units and (same_line is None or nxt[2] == same_line)):
                break
            if same_line is not None and optk[1] == "*":
                # in a literal, '*' joins units only when written tight (kg*m); '1200 kg * g' multiplies by g
                prev = self.t[self.i - 1]
                if not (prev[3] + len(prev[1]) == optk[3] and nxt[3] == optk[3] + 1):
                    break
            op = self.eat("op")[1]
            l2, f2, d2, _ = self.unit_atom()
            if op == "/":
                f, d = f / f2, dims_mul(d, d2, -1)
            else:
                f, d = f * f2, dims_mul(d, d2)
            label += op + l2
        return label, f, d

    # ------------------------------------------------------------ expressions
    def expr(self):
        e = self.or_()
        while self.at("kw", "to"):
            line = self.eat("kw", "to")[2]
            e = ("to", e, self.unit_expr(), line)
        return e

    def or_(self):
        e = self.and_()
        while self.at("kw", "or"):
            line = self.eat("kw", "or")[2]; e = ("bin", "or", e, self.and_(), line)
        return e

    def and_(self):
        e = self.not_()
        while self.at("kw", "and"):
            line = self.eat("kw", "and")[2]; e = ("bin", "and", e, self.not_(), line)
        return e

    def not_(self):
        if self.at("kw", "not"):
            line = self.eat("kw", "not")[2]
            return ("not", self.not_(), line)
        return self.cmp()

    def cmp(self):
        e = self.add()
        while self.at_op("==", "!=", "<", ">", "<=", ">=") or self.at("kw", "in"):
            tk = self.peek(); self.i += 1
            op = "in" if tk[0] == "kw" else tk[1]
            e = ("bin", op, e, self.add(), tk[2])
        return e

    def add(self):
        e = self.mul()
        while self.at_op("+", "-"):
            tk = self.peek(); self.i += 1
            e = ("bin", tk[1], e, self.mul(), tk[2])
        return e

    def mul(self):
        e = self.unary()
        while self.at_op("*", "/", "%", "@"):
            tk = self.peek(); self.i += 1
            e = ("bin", tk[1], e, self.unary(), tk[2])
        return e

    def unary(self):
        if self.at_op("-"):
            line = self.eat("op", "-")[2]
            inner = self.unary()
            if inner[0] == "qty":
                return ("qty", -inner[1], inner[2], inner[3], line)
            return ("neg", inner, line)
        if self.at_op("+"):
            self.i += 1
            return self.unary()
        return self.power()

    def power(self):
        e = self.postfix()
        if self.at_op("**", "^"):
            line = self.eat("op")[2]
            return ("bin", "**", e, self.unary(), line)
        return e

    def args(self, close):
        items = []
        while not self.at_op(close):
            items.append(self.expr())
            if not self.at_op(close):
                self.eat("op", ",")
        self.eat("op", close)
        return items

    def call_args(self):
        items, named = [], False
        while not self.at_op(")"):
            tk, nxt = self.peek(), self.peek(1)
            if tk[0] == "id" and nxt is not None and nxt[0] == "op" and nxt[1] == "=":
                self.i += 2
                items.append(("kwarg", tk[1], self.expr(), tk[2])); named = True
            else:
                if named:
                    raise self.err("Named inputs (like color=...) must come after the plain ones.", tk)
                items.append(self.expr())
            if not self.at_op(")"):
                self.eat("op", ",")
        self.eat("op", ")")
        return items

    def postfix(self):
        e = self.atom()
        while True:
            if self.at_op("("):
                line = self.eat("op", "(")[2]
                e = ("call", e, self.call_args(), line)
            elif self.at_op("."):
                line = self.eat("op", ".")[2]
                tk = self.peek()
                if tk[0] not in ("id", "kw"):
                    raise self.err("Expected a name after '.'.", tk)
                self.i += 1
                e = ("attr", e, tk[1], line)
            elif self.at_op("["):
                line = self.eat("op", "[")[2]; idx = self.expr(); self.eat("op", "]")
                e = ("index", e, idx, line)
            else:
                return e

    def atom(self):
        tk = self.peek()
        kind, val, line = tk[0], tk[1], tk[2]
        if kind == "num":
            self.i += 1
            v = self.number(tk)
            nxt = self.peek()
            # a number followed by a unit name ON THE SAME LINE is a quantity: 5 km, 9.81 m/s^2
            if nxt[0] == "id" and nxt[1] in self.units and nxt[2] == line:
                label, f, d = self.unit_expr(same_line=line)
                return ("qty", v * f, d, (label, f), line)
            return ("qty", v, {}, None, line)
        if kind == "str":
            self.i += 1; return ("str", val, line)
        if kind == "kw":
            if val in ("true", "false"):
                self.i += 1; return ("bool", val == "true", line)
            if val == "nothing":
                self.i += 1; return ("nothing", line)
            if val == "fn":
                self.i += 1
                params = self.fn_rest()
                return ("lambda", params, self.fn_body(), line)
        if kind == "id":
            self.i += 1; return ("var", val, line)
        if self.at_op("("):
            self.eat("op", "("); e = self.expr(); self.eat("op", ")"); return e
        if self.at_op("["):
            self.eat("op", "[")
            return ("list", self.args("]"), line)
        if self.at_op("{"):
            self.eat("op", "{")
            pairs = []
            while not self.at_op("}"):
                k = self.expr(); self.eat("op", ":"); v = self.expr()
                pairs.append((k, v))
                if not self.at_op("}"):
                    self.eat("op", ",")
            self.eat("op", "}")
            return ("map", pairs, line)
        if kind == "eof":
            raise self.err("The program ended in the middle of something.", tk,
                           "Check for a missing ')' , ']' or '}'.")
        raise self.err("I didn't expect '%s' here." % val, tk)
