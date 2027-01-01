"""Runtime values: numbers with units (Q), secrets, functions."""
from decimal import Decimal

from .units import dims_str, dims_key


class Q:
    """An exact number with a unit, stored in base units. show = (label, factor) for display."""
    __slots__ = ("v", "d", "show")

    def __init__(self, v, d=None, show=None):
        self.v = v if isinstance(v, Decimal) else Decimal(v)
        self.d = d or {}
        self.show = show

    def __eq__(self, other):
        return isinstance(other, Q) and self.v == other.v and self.d == other.d

    def __hash__(self):
        return hash((self.v, dims_key(self.d)))

    def __repr__(self):
        if self.show:
            name, factor = self.show
            return fmt(self.v / factor) + " " + name
        u = dims_str(self.d)
        return fmt(self.v) + (" " + u if u else "")


def fmt(x):
    if not x.is_finite():
        return {"Infinity": "Infinity", "-Infinity": "-Infinity"}.get(str(x), "NaN")
    if x == x.to_integral_value():
        s = format(x, "f").split(".")[0]
        if len(s.lstrip("-")) > 60:
            return format(x.normalize(), "e")
        return "0" if s == "-0" else s
    if abs(x) < Decimal("1e-10"):
        return format(x.normalize(), "e")
    try:
        r = x.quantize(Decimal("1e-10"))
    except ArithmeticError:
        r = x
    s = format(r.normalize(), "f")
    return "0" if s in ("-0", "0") else s


class Secret:
    __slots__ = ("inner",)

    def __init__(self, inner):
        self.inner = inner

    def __repr__(self):
        return "******"


class Fn:
    __slots__ = ("name", "params", "req", "ens", "body", "env", "file")

    def __init__(self, name, params, req, ens, body, env, file=None):
        self.name, self.params, self.req, self.ens, self.body, self.env = name, params, req, ens, body, env
        self.file = file


class Builtin:
    __slots__ = ("name", "fn")

    def __init__(self, name, fn):
        self.name, self.fn = name, fn


def type_name(v):
    if v is None:
        return "nothing"
    if isinstance(v, bool):
        return "yes/no"
    if isinstance(v, Q):
        return "number"
    if isinstance(v, str):
        return "text"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "map"
    if isinstance(v, Secret):
        return "secret"
    if isinstance(v, (Fn, Builtin)):
        return "function"
    if type(v).__name__ == "PyObj":
        return "Python " + type(v.obj).__name__
    return "value"


def show(v, nested=False, _seen=None):
    if v is None:
        return "nothing"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Q):
        return repr(v)
    if isinstance(v, str):
        return '"%s"' % v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") if nested else v
    if isinstance(v, (list, dict)):
        _seen = _seen or set()
        if id(v) in _seen:
            return "[...]" if isinstance(v, list) else "{...}"
        _seen.add(id(v))
        try:
            if isinstance(v, list):
                return "[" + ", ".join(show(x, True, _seen) for x in v) + "]"
            return "{" + ", ".join(show(k, True, _seen) + ": " + show(x, True, _seen) for k, x in v.items()) + "}"
        finally:
            _seen.discard(id(v))
    if isinstance(v, Fn):
        return "<fn %s>" % v.name
    if isinstance(v, Builtin):
        return "<builtin %s>" % v.name
    return repr(v)
