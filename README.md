# Agni 1.0 🔥

[![tests](https://github.com/sun1-lucky/agni/actions/workflows/ci.yml/badge.svg)](https://github.com/sun1-lucky/agni/actions/workflows/ci.yml)

A small, safe programming language for **space, crypto and AI maths**.
Units, exact numbers, secrets and contracts are built into the language, so whole classes of
real-world bugs (unit mix-ups, money rounding, leaked keys, bad inputs) are stopped before they happen.

```agni
let moon = 384400 km
let speed = moon / 3 day
print("Speed to the Moon:", speed to km/h)     # 5338.8888888889 km/h

let oops = moon + 3 day
# [Agni] Error on line 5: Unit mismatch: can't add m and s.
```

![Agni demo](docs/demo.gif)

## Install

Needs Python 3.9 or newer. Works on Windows, macOS, Linux and Android.

```bash
git clone https://github.com/sun1-lucky/agni && cd agni
pip install .              # gives you the `agni` command
agni demo                  # see what it can do
agni examples/rocket.agni  # run a program
agni                       # interactive prompt
```

**Android:** in Termux run `pkg install python clang`, then the commands above.
In Pydroid 3, open `play.py` and press Play (it runs the demos, then opens the prompt).

**No install:** `python -m agni examples/rocket.agni` from this folder works too.

## Commands

| Command | What it does |
|---|---|
| `agni FILE [args]` | Run a program (everything supported) |
| `agni build FILE [-o OUT]` | Compile to a native program, about 50-1000x faster |
| `agni check FILE` | Find errors, including unit mix-ups, without running |
| `agni repl` | Interactive prompt (`:help`, `:vars`, `:quit`) |
| `agni demo` | Built-in demos |

`agni build` needs a C compiler: clang or gcc, or `pip install ziglang` on any OS
(Termux: `pkg install clang`). Without one it writes the `.c` file for you.

## What makes it special

- **Units in the language**: `9.81 m/s^2`, `1.52 AU to km`, `1 kWh to MJ`. Adding km to seconds is an error,
  caught at compile time by `agni build` and `agni check`. 60+ units plus your own: `unit usd`, `unit ft2 = 0.092903 m^2`.
- **Exact maths**: `0.1 + 0.2 == 0.3` is true. 50 significant digits, so no money rounding bugs.
- **Secrets**: `secret let key = "..."` prints as `******`, can't be written to files, turned into text,
  measured, sliced or put in JSON, and is compared in constant time.
- **Contracts**: `fn transfer(a) requires a > 0 coin ensures result >= 0 coin { ... }` blocks bad calls before they run.
- **AI maths**: vectors and matrices, `@` for dot and matrix products, `sigmoid`, `relu`, `softmax`, `tanh`,
  `mean`, `std`, `argmax`, `zeros`, `transpose`. See `examples/neural.agni`, a network that learns XOR.
- **Friendly errors**: plain English, the line number, the line itself, and a hint. Never a Python traceback.
- **Batteries**: lists, maps, closures, `try`/`catch`, `import`, files, JSON, HTTP, random numbers, time.
- **Standard library**: `import "physics"` (constants, escape velocity, rocket equation),
  `import "money"` (percent, compound growth, splitting without losing a cent).

## Examples

| File | Shows |
|---|---|
| `examples/space.agni` | units and the Mars Climate Orbiter bug being stopped |
| `examples/rocket.agni` | a two-stage launch budget with the physics library |
| `examples/crypto.agni` | exact money, secrets, contracts |
| `examples/wallet.agni` | your own currencies, maps, error handling |
| `examples/ai.agni`, `examples/neural.agni` | neural-net maths, training a network |
| `examples/primes.agni`, `examples/fib.agni` | compile these with `agni build` to feel the speed |

## Learn the language

Read [docs/LANGUAGE.md](docs/LANGUAGE.md). It covers every statement, operator, unit and builtin.

## Tests

```bash
python -m unittest discover -s tests
```

64 tests: the language, secrets, contracts, imports, the CLI and REPL, every example, a fuzzer that feeds
thousands of random programs in and checks Agni never crashes, and tests that compiled programs print
exactly what the interpreter prints. CI runs them on Windows, macOS and Linux.

## Honest limits (1.0)

- The interpreter is written in Python. It's fine for scripts, learning and tools; use `agni build` for heavy loops.
- Compiled mode covers numbers with units, text, secrets, functions (with recursion and contracts), loops and
  the maths builtins. Lists, maps, `try`/`catch` and file/web builtins run in the interpreter only for now;
  `agni check` tells you which line needs it.
- Compiled numbers are 64-bit floats (with a tolerant `==`) and checked 64-bit whole numbers;
  the interpreter is exact.
- Secrets stop *accidental* leaks (prints, logs, files). They don't protect against someone who can read
  your computer's memory.

## License

MIT. See [LICENSE](LICENSE).
