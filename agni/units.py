"""Units of measure. Every value is stored in base units; dims say what it measures.

dims is a dict {base_dimension: power}, e.g. speed = {"m": 1, "s": -1}.
"""
import decimal
from decimal import Decimal, getcontext

# 50 significant digits everywhere, including threads started later
decimal.DefaultContext.prec = 50
getcontext().prec = 50

PI = Decimal("3.14159265358979323846264338327950288419716939937511")

BASE_DIMS = ("m", "s", "kg", "A", "K", "mol", "cd", "coin")


def _u(factor, **dims):
    return (Decimal(factor), {k: v for k, v in dims.items() if v})


def _build():
    u = {}
    # length
    u["m"] = _u(1, m=1)
    for name, f in (("km", "1000"), ("cm", "0.01"), ("mm", "0.001"), ("um", "1e-6"), ("nm", "1e-9"),
                    ("ft", "0.3048"), ("mi", "1609.344"), ("nmi", "1852"),
                    ("AU", "149597870700"), ("ly", "9460730472580800"), ("pc", "30856775814913673")):
        u[name] = _u(f, m=1)
    # time
    u["s"] = _u(1, s=1)
    for name, f in (("ms", "0.001"), ("us", "1e-6"), ("ns", "1e-9"), ("min", "60"), ("h", "3600"),
                    ("day", "86400"), ("week", "604800"), ("year", "31557600")):
        u[name] = _u(f, s=1)
    # mass
    u["kg"] = _u(1, kg=1)
    for name, f in (("g", "0.001"), ("mg", "1e-6"), ("t", "1000"), ("lb", "0.45359237")):
        u[name] = _u(f, kg=1)
    # other SI bases
    u["A"] = _u(1, A=1); u["mA"] = _u("0.001", A=1)
    u["K"] = _u(1, K=1)
    u["mol"] = _u(1, mol=1)
    u["cd"] = _u(1, cd=1)
    # volume
    u["L"] = _u("0.001", m=3); u["mL"] = _u("1e-6", m=3)
    # derived
    u["Hz"] = _u(1, s=-1); u["kHz"] = _u(1000, s=-1); u["MHz"] = _u("1e6", s=-1); u["GHz"] = _u("1e9", s=-1)
    u["N"] = _u(1, kg=1, m=1, s=-2); u["kN"] = _u(1000, kg=1, m=1, s=-2); u["MN"] = _u("1e6", kg=1, m=1, s=-2)
    u["J"] = _u(1, kg=1, m=2, s=-2); u["kJ"] = _u(1000, kg=1, m=2, s=-2); u["MJ"] = _u("1e6", kg=1, m=2, s=-2)
    u["kWh"] = _u("3600000", kg=1, m=2, s=-2)
    u["eV"] = _u("1.602176634e-19", kg=1, m=2, s=-2)
    u["W"] = _u(1, kg=1, m=2, s=-3); u["kW"] = _u(1000, kg=1, m=2, s=-3)
    u["MW"] = _u("1e6", kg=1, m=2, s=-3); u["GW"] = _u("1e9", kg=1, m=2, s=-3)
    u["Pa"] = _u(1, kg=1, m=-1, s=-2); u["kPa"] = _u(1000, kg=1, m=-1, s=-2)
    u["bar"] = _u(100000, kg=1, m=-1, s=-2); u["atm"] = _u(101325, kg=1, m=-1, s=-2)
    u["C"] = _u(1, A=1, s=1)
    u["V"] = _u(1, kg=1, m=2, s=-3, A=-1)
    u["ohm"] = _u(1, kg=1, m=2, s=-3, A=-2)
    # angles (plain numbers)
    u["rad"] = _u(1)
    u["deg"] = (PI / 180, {})
    # money
    u["coin"] = _u(1, coin=1)
    return u


UNITS = _build()

# nicer names to show for common derived dimensions
PRETTY = [({"kg": 1, "m": 1, "s": -2}, "N"), ({"kg": 1, "m": 2, "s": -2}, "J"),
          ({"kg": 1, "m": 2, "s": -3}, "W"), ({"kg": 1, "m": -1, "s": -2}, "Pa"),
          ({"kg": 1, "m": 2, "s": -3, "A": -1}, "V"), ({"kg": 1, "m": 2, "s": -3, "A": -2}, "ohm"),
          ({"A": 1, "s": 1}, "C")]


def new_units():
    """A fresh unit table for one program (programs may declare their own units)."""
    return {k: (f, dict(d)) for k, (f, d) in UNITS.items()}


def dims_mul(a, b, sign=1):
    out = dict(a)
    for k, v in b.items():
        out[k] = out.get(k, 0) + sign * v
        if out[k] == 0:
            del out[k]
    return out


def dims_pow(a, p):
    return {k: v * p for k, v in a.items()} if p else {}


def dims_key(d):
    return tuple(sorted(d.items()))


def dims_str(d):
    if not d:
        return ""
    for dims, name in PRETTY:
        if dims == d:
            return name
    top = [k + ("^%d" % v if v != 1 else "") for k, v in sorted(d.items()) if v > 0]
    bot = [k + ("^%d" % -v if v != -1 else "") for k, v in sorted(d.items()) if v < 0]
    s = "*".join(top) or "1"
    if bot:
        s += "/" + "/".join(bot)
    return s


def describe(d):
    return dims_str(d) or "a plain number"
