# The Agni language (1.1)

## Basics

```agni
# comments start with #
let x = 5            # create a variable
x = x + 1            # change it
x += 2               # also -=, *=, /=, %=
print("x is", x)     # print takes any number of values
write("no newline")  # like print, without the newline
```

Statements end at the end of a line; `;` is optional. Names may use letters, digits and `_`.

Reserved words: `let fn return if else while for in true false and or not secret requires ensures to
break continue import unit try catch nothing`.

## Values

| Kind | Examples |
|---|---|
| number | `42`, `-3.5`, `1_000_000`, `6.674e-11`, `5 km`, `9.81 m/s^2` |
| text | `"hello"`, `'hi'`, escapes `\n \t \\ \" \'` |
| yes/no | `true`, `false` |
| list | `[1, 2, 3]`, `[[1, 2], [3, 4]]` |
| map | `{"name": "Agni", "year": 2027}` |
| nothing | `nothing` (what a function returns when it returns no value) |
| function | `fn(x) { return x * 2 }` |
| secret | `secret let key = "..."` |

## Numbers are exact

Numbers are decimal with 50 significant digits, so `0.1 + 0.2 == 0.3` is `true` and money adds up.
`7 / 2` is `3.5`. `%` takes the sign of the divisor (`-7 % 3` is `2`). `**` or `^` is power.

Rounding: `round(x)`, `round(x, 2)` (halves round away from zero), `round_even(x, 2)` (banker's rounding),
`floor`, `ceil`, `fixed(x, 2)` gives text like `"12.50 coin"`.

## Units

A number followed by a unit **on the same line** is a quantity:

```agni
let trip = 3 day
let g = 9.81 m/s^2          # or: 9.81 m / s / s
let area = 20 m^2
print(384400 km / trip to km/h)
```

- `+`, `-` and comparisons need matching units: `5 km + 3 s` is an error.
  Comparing with a plain `0` always works: `if balance > 0 { ... }`.
- `*` and `/` combine units: `1200 kg * g` is in newtons.
- `x to unit` converts for display: `1.52 AU to km`. It's an error if the dimensions differ.
- To get a plain number, divide by a unit: `speed / (1 km/h)`.
- In a literal, `/` always continues the unit (`5 km / h`), while `*` only does when written tight
  (`kg*m`); `3 kg * g` multiplies by a variable `g`.

**Built-in units**

- length: `m km cm mm um nm ft mi nmi AU ly pc`
- time: `s ms us ns min h day week year`
- mass: `kg g mg t lb`
- volume: `L mL` · electric: `A mA C V ohm` · temperature: `K` · amount: `mol` · light: `cd`
- frequency: `Hz kHz MHz GHz` · force: `N kN MN` · energy: `J kJ MJ kWh eV`
- power: `W kW MW GW` · pressure: `Pa kPa bar atm` · angles: `rad deg` · money: `coin`

**Your own units**

```agni
unit usd                      # a new kind of thing: can't be mixed with other units
unit btc
let rate = 97250 usd/btc
print(0.5 btc * rate)         # 48625 usd

unit furlong = 201.168 m      # a new name for an existing dimension
print(1 furlong to m)
```

## Control flow

```agni
if x > 10 { print("big") } else if x > 5 { print("medium") } else { print("small") }

while x < 100 { x *= 2 }

for i in range(5) { ... }            # 0..4
for i in range(2, 10, 2) { ... }     # 2, 4, 6, 8
for item in [1, 2, 3] { ... }
for key in {"a": 1} { ... }          # a map gives its keys
for ch in "hello" { ... }

break      # leave the loop
continue   # next round
```

Conditions: `false`, `0`, `nothing`, `""`, `[]` and `{}` count as no; everything else as yes.
Operators: `and`, `or`, `not`, `== != < > <= >=`, and `in` (`x in list`, `key in map`, `"ell" in "hello"`).

## Functions

```agni
fn area(w, h) {
    return w * h
}

fn transfer(amount) requires amount > 0 coin and amount <= balance ensures result >= 0 coin {
    balance = balance - amount
    return balance
}

let double = fn(x) { return x * 2 }        # functions are values
fn adder(n) { return fn(x) { return x + n } }
print(map([1, 2, 3], double))
```

- `requires` is checked before the body runs; if it fails, nothing runs.
- `ensures` is checked on the result (`result`) before it's returned.
- Functions can call themselves (recursion) and see variables around them (closures).

## Lists and maps

```agni
let a = [10, 20, 30]
a[0] = 5
print(a[-1], len(a))          # 30 3
push(a, 40)                   # add to the end
pop(a)                        # remove from the end (or pop(a, i))

let m = {"btc": 0.5}
m["eth"] = 2
print(keys(m), has(m, "btc"), get(m, "sol", 0))
```

Maths on lists works item by item: `[1, 2] + [3, 4]` is `[4, 6]`, `[1, 2] * 3` is `[3, 6]`.
`@` is the dot product of two lists, or the matrix product for lists of lists.
Join lists with `concat(a, b)`.

## Secrets

```agni
secret let key = "sk_live_123"
print(key)                    # ******
print(key == "sk_live_123")   # true (constant-time compare)
print(hash(key))              # a short fingerprint, safe to log
let token = random_token(32)  # a new random secret
```

A secret (and anything combined with one) can't be printed, turned into text with `str`, measured,
indexed, looped over, written to a file, put in JSON or used as a yes/no condition.
`env("API_KEY")` returns environment variables whose name contains KEY, SECRET, TOKEN or PASS as secrets.

## Errors

```agni
try {
    transfer(999 coin)
} catch problem {
    print("Refused:", problem)      # problem is the error message
}

error("Something went wrong")       # raise your own error
assert(total >= 0, "total can't be negative")
```

## Modules

```agni
import "physics"          # the standard library: agni/std/physics.agni
import "money"
import "lib/helpers"      # your own file, relative to this one (.agni is optional)
```

A module runs once, even if imported many times; its functions, variables and units become available.
Agni looks next to the importing file, then in the folders listed in `AGNI_PATH`, then in the standard library.

**physics**: `c_light G g0 earth_mass earth_radius moon_distance sun_mass`,
`escape_velocity(mass, radius)`, `orbital_speed(mass, radius)`, `delta_v(exhaust_speed, wet_mass, dry_mass)`.
**money**: `percent(amount, rate)`, `compound(amount, rate, periods)`, `split_evenly(amount, n, step)`.

## Builtins

| Area | Functions |
|---|---|
| output/input | `print write input` |
| types | `type str num unit_of fixed` |
| maths | `abs sqrt exp log sin cos tan asin acos atan atan2 tanh round round_even floor ceil min max pi` |
| AI | `sum mean std relu sigmoid softmax argmax zeros transpose` and `@` |
| lists | `len range push pop insert concat slice reverse sort contains index_of map filter reduce` |
| maps | `keys values has get pop` |
| text | `upper lower trim split join replace starts_with ends_with slice reverse` |
| files & system | `read_file write_file append_file file_exists args env exit` |
| time & random | `now clock date sleep random random_int choice shuffle seed` |
| crypto | `hash sha256 random_token` |
| data & web | `to_json from_json http_get` |
| errors | `error assert` |

`num("5 km")` reads a quantity from text. `sort(list, fn(x) { return key })` sorts by a key.
`args()` gives the words typed after the file name: `agni tool.agni a b`.

## Python libraries

Agni can use any Python library. Install it once (`agni install numpy`, or `pip install numpy`), then:

```agni
let np = python("numpy")
let a = np.array([1, 2, 3, 4])
print(a * 2, a.mean())                  # [2 4 6 8] 2.5
let xs = np.linspace(0, 1, num=5)       # named inputs: name=value, after the plain ones
print(xs[1], len(xs))

let b = python("builtins")
print(b.sorted([3, 1, 2], key=fn(x) { return -x }))   # Agni functions work as callbacks
```

- `.name` reads an attribute or method; call it like any function. `obj[key]`, `obj[key] = v`, `for x in obj`,
  `len(obj)` and the operators (`+ - * / % ** @`, comparisons) all go to Python.
- Plain numbers, text, yes/no, `nothing`, lists and maps are copied in both directions (tuples come back as lists).
  Anything else (a NumPy array, a DataFrame, a model) stays a Python object you keep using.
- Numbers with units can't be passed in: divide by the unit first (`speed / (1 km/h)`). Secrets can never be passed.
- A Python exception becomes an Agni error you can `try`/`catch`. A missing library tells you what to install.
- Maps also allow `m.key` as a short form of `m["key"]`.
- C libraries: use Python's `ctypes` the same way, e.g. `python("ctypes").CDLL(...)`.

## Fast mode

`agni run --fast file.agni` compiles the program to native code (see below), caches it in `~/.cache/agni`
(or `$AGNI_CACHE`) and runs it. The first run builds; later runs start instantly. If the program uses something
compiled mode doesn't support yet, or there is no C compiler, it says so and runs in the interpreter instead.
Fast mode uses 64-bit numbers like C, not the interpreter's exact decimals.

## Compiled mode

`agni build file.agni` turns a program into a native executable. Units are checked while compiling,
so a unit mix-up anywhere in the program (even in code that never runs) stops the build.

Supported: numbers with units, text, yes/no, secret text, `let`/`=`/`+=`, `if`/`else`, `while`,
`for i in range(...)`, `break`/`continue`, functions with contracts and recursion, `import`, `unit`,
and `print write abs sqrt exp log sin cos tan asin acos atan tanh sigmoid relu round floor ceil min max
assert error exit clock`.

Not yet: Python libraries, lists, maps, `try`/`catch`, joining text with `+`, functions as values, and the file, JSON, web,
random and crypto builtins. `agni check` tells you whether a file can be compiled.
