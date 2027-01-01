# Changelog

## 1.1.0 (2027-01-01)

- **Python libraries**: `python("numpy")` imports any Python library. Attribute access (`obj.name`), named inputs
  (`f(x, key=value)`), indexing, loops, `len` and operators work on Python objects; Agni functions can be callbacks.
  Units and secrets are blocked from leaking into Python.
- `m.key` works on maps as a short form of `m["key"]`.
- `agni run --fast`: compile, cache and run native code, with automatic fallback to the interpreter.
- `agni install LIB`: install Python libraries.
- Interpreter about 25% faster on number loops.
- Benchmarks against C and Python in `benchmarks/`.
- New example `examples/python_libs.agni`; 74 tests.

## 1.0.0 (2027-01-01)

**New**
- Real package with an `agni` command: `run`, `build`, `check`, `repl`, `demo`; installs with pip.
- Interactive prompt with multi-line blocks and history.
- Language: `break`/`continue`, `+= -= *= /= %=`, list/map item assignment, maps, lambdas and closures,
  `try`/`catch`, `error()`, `assert()`, `nothing`, `in`, text escapes and single quotes, `;` separators.
- `import` for your own files and a standard library (`physics`, `money`).
- Units: 60+ built in (SI prefixes, volume, energy, power, pressure, electricity, angles, imperial),
  unit powers (`m/s^2`), and your own units (`unit usd`, `unit ft2 = 0.092903 m^2`).
- 50+ new builtins: text, lists, maps, files, JSON, HTTP, time, random, `sha256`, `random_token`,
  matrices (`@` matrix product, `transpose`, `zeros`), `std`, `argmax`, `round_even`, `fixed`.
- Errors quote the offending line, name the file (even inside imported modules) and show contract inputs.
- Compiler: recursion, `break`/`continue`, `range(a, b, step)`, overflow-checked whole numbers, runtime
  checks for division by zero and bad maths, constant-time secret compares, string comparison, `import`, units.
- 64 automated tests including a fuzzer and interpreter-vs-compiler output checks; CI on Windows, macOS, Linux.

**Fixed** (bugs in 0.2)
- `384400 km / 3 day` (as written in the 0.1 README) was a syntax error.
- A unit name at the start of the next line was glued onto a number (`let x = 5` then `s = 1`).
- `1200 kg * g` used the gram unit instead of the variable `g`.
- Malformed numbers, `return` outside a function, huge powers and deep recursion crashed with Python tracebacks.
- Big numbers printed wrongly because threads used 28-digit precision.
- Secrets leaked through `len`, indexing, `str`, loops and files; compares weren't constant-time.
- The 10-million-iteration loop cap stopped legitimate programs (Ctrl+C now stops a runaway program instead).
- Compiler: redeclaring a variable produced invalid C, `"a" == "b"` didn't compile, `let x = 1` then
  `let x = 1.5` silently truncated, `%` disagreed with the interpreter on negative numbers, whole-number
  overflow went unnoticed, and printed numbers showed float noise (227388763.4639999866).
