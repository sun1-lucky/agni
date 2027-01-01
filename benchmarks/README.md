# Benchmarks

Same algorithm, same machine (Linux x86-64, Python 3.12, C built with `zig cc -O2`), measured 2027-01-01.
Times are for the finished program (Agni: the native program `agni run --fast` builds and caches).

| Program | C | Agni `--fast` | Python | Agni vs Python |
|---|---|---|---|---|
| `primes` (count primes below 300,000) | 0.040 s | 0.040 s | 1.97 s | ~49x faster |
| `fib` (naive fib(35), 30 million calls) | 0.020 s | 0.039 s | 0.98 s | ~25x faster |

Agni's native code runs at C speed on number crunching. It is a little slower on `fib` because every
Agni whole-number operation checks for overflow and every function checks its contract, which C doesn't do.

No language is "100x faster than C or Rust": optimised C, C++ and Rust already run close to what the
processor allows. Agni's goal is C-class speed with units, exact maths and safety checks built in.

Agni's interpreter (plain `agni run`) is for scripts and everything compiled mode can't do yet; it is
slower than Python on tight loops (primes: about 60 s).

Run them yourself:

```bash
time python benchmarks/primes.py
cc -O2 -o primes_c benchmarks/primes.c && time ./primes_c
agni run --fast benchmarks/primes.agni      # first run builds, later runs reuse the cached program
```
