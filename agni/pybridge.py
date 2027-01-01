"""The Python bridge: use any Python library from Agni.

    let np = python("numpy")
    let a = np.array([1, 2, 3])
    print(a * 2)                       # numpy does the work, at C speed

Agni values become Python values on the way in and come back as Agni values on the way out.
Plain numbers, text, yes/no, lists and maps are copied; everything else (a numpy array, a
DataFrame, a file, a model) stays a Python object you can keep calling.
"""
import importlib
import numbers
from decimal import Decimal
from fractions import Fraction

from .errors import AgniError
from .values import Q, Secret, Fn, Builtin, show


class PyObj:
    """A Python object living inside an Agni program."""
    __slots__ = ("obj",)

    def __init__(self, obj):
        self.obj = obj

    def __repr__(self):
        try:
            text = str(self.obj)
        except Exception:
            text = object.__repr__(self.obj)
        return text if len(text) <= 2000 else text[:2000] + " ..."

    def __eq__(self, other):
        return isinstance(other, PyObj) and self.obj is other.obj

    def __hash__(self):
        return id(self.obj)


def _short(ex):
    msg = str(ex).strip().splitlines()
    return "%s: %s" % (type(ex).__name__, msg[0] if msg else "")


def py_error(where, ex, line):
    return AgniError("Python error in %s: %s" % (where, _short(ex)), line,
                     "This came from the Python library, not from Agni. You can catch it with try { } catch err { }.")


def to_py(v, line, interp=None):
    """Agni value -> Python value."""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, Q):
        if v.d:
            raise AgniError("Can't pass %s to Python: Python libraries don't know Agni units." % show(v), line,
                            "Divide by the unit you want first, e.g. speed / (1 km/h).")
        x = v.v
        if x == x.to_integral_value() and x.is_finite():
            return int(x)
        return float(x)
    if isinstance(v, PyObj):
        return v.obj
    if isinstance(v, list):
        return [to_py(x, line, interp) for x in v]
    if isinstance(v, dict):
        return {to_py(k, line, interp): to_py(x, line, interp) for k, x in v.items()}
    if isinstance(v, Secret):
        raise AgniError("A secret can't be handed to a Python library.", line,
                        "That could leak it. Secrets stay inside Agni.")
    if isinstance(v, (Fn, Builtin)) and interp is not None:
        def callback(*args, **kwargs):
            if kwargs:
                raise TypeError("Agni functions don't take named inputs")
            return to_py(interp.call(v, [to_agni(a) for a in args], line), line, interp)
        callback.__name__ = getattr(v, "name", "agni_fn")
        return callback
    raise AgniError("Can't pass a %s to Python." % type(v).__name__, line)


def to_agni(x):
    """Python value -> Agni value (simple values are copied, the rest stay Python objects)."""
    if x is None or isinstance(x, (bool, str)):
        return x
    if isinstance(x, int):
        return Q(Decimal(int(x)))
    if isinstance(x, float):
        x = float(x)              # numpy.float64 is a float too, but prints differently
        return Q(Decimal(repr(x)) if x == x and x not in (float("inf"), float("-inf")) else Decimal(x))
    if isinstance(x, Decimal):
        return Q(x)
    if isinstance(x, Fraction):
        return Q(Decimal(x.numerator) / Decimal(x.denominator))
    if isinstance(x, (list, tuple)):
        return [to_agni(i) for i in x]
    if isinstance(x, dict):
        out = {}
        for k, val in x.items():
            ak = to_agni(k)
            try:
                out[ak] = to_agni(val)
            except TypeError:
                return PyObj(x)
        return out
    # numpy / other numeric scalars (but not arrays, which also claim to be numbers sometimes)
    if not hasattr(x, "__len__") and not hasattr(x, "shape") or getattr(x, "shape", None) == ():
        if isinstance(x, numbers.Integral):
            return Q(Decimal(int(x)))
        if isinstance(x, numbers.Real):
            return to_agni(float(x))
        if type(x).__name__ in ("bool_", "bool") and hasattr(x, "item"):
            return bool(x.item())
    return PyObj(x)


def import_module(name, line):
    try:
        return PyObj(importlib.import_module(name))
    except ModuleNotFoundError as ex:
        missing = ex.name or name
        raise AgniError("The Python library '%s' isn't installed." % missing, line,
                        "Install it with:  pip install %s" % missing.split(".")[0])
    except Exception as ex:
        raise py_error("import of '%s'" % name, ex, line)


def get_attr(v, name, line):
    if isinstance(v, dict):                 # maps allow m.key as a short form of m["key"]
        if name in v:
            return v[name]
        raise AgniError("The map has no key \"%s\"." % name, line)
    if isinstance(v, PyObj):
        try:
            return to_agni(getattr(v.obj, name))
        except AttributeError:
            raise AgniError("The Python object %s has no '%s'." % (type(v.obj).__name__, name), line)
        except Exception as ex:
            raise py_error("." + name, ex, line)
    raise AgniError("Only maps and Python objects have '.%s'." % name, line)


def call_py(f, args, kwargs, line, interp):
    fn = f.obj
    if not callable(fn):
        raise AgniError("This Python %s can't be called." % type(fn).__name__, line)
    pa = [to_py(a, line, interp) for a in args]
    pk = {k: to_py(v, line, interp) for k, v in kwargs.items()}
    try:
        return to_agni(fn(*pa, **pk))
    except AgniError:
        raise
    except Exception as ex:
        raise py_error(getattr(fn, "__name__", type(fn).__name__) + "()", ex, line)


PY_OPS = {
    "+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b, "/": lambda a, b: a / b,
    "%": lambda a, b: a % b, "**": lambda a, b: a ** b, "@": lambda a, b: a @ b,
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b, ">": lambda a, b: a > b,
    "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b, "in": lambda a, b: a in b,
}


def py_op(op, a, b, line, interp=None):
    try:
        return to_agni(PY_OPS[op](to_py(a, line, interp), to_py(b, line, interp)))
    except AgniError:
        raise
    except Exception as ex:
        raise py_error("'%s'" % op, ex, line)
