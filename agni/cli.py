"""The `agni` command.

  agni FILE [args...]          run a program (same as: agni run FILE)
  agni run FILE [args...]      run with the interpreter (everything supported)
  agni run --fast FILE         compile to native code and run it (C speed), if the program allows
  agni install LIB             install a Python library to use with python("LIB")
  agni build FILE [-o OUT]     compile to a native program (fast)
  agni check FILE              find errors (including unit mix-ups) without running
  agni repl                    interactive prompt (also: just `agni`)
  agni demo                    run the built-in demos
  agni --version
"""
import argparse
import os
import sys

from . import __version__
from .errors import AgniError, Unsupported

COMMANDS = ("run", "build", "check", "repl", "demo", "help", "install")


def _err(ex, kind="Error"):
    sys.stderr.write(ex.render(kind) + "\n")


def cmd_run(a):
    from .runner import run_file
    if a.fast:
        code = run_fast(a.file, a.args)
        if code is not None:
            return code
    return run_file(a.file, argv=a.args)


def run_fast(path, args):
    """Compile to a cached native program and run it. Returns None to fall back to the interpreter."""
    import hashlib
    import subprocess
    from .parser import Loader
    from .compiler import Compiler, build, find_cc
    try:
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        c_code = Compiler().compile_ast(Loader().parse(src, path))
    except Unsupported as ex:
        sys.stderr.write("[Agni] --fast: line %s uses %s, so this runs in the interpreter instead.\n" %
                         (ex.line, ex.msg.split(" isn't")[0].lower()))
        return None
    except (AgniError, OSError):
        return None                       # the interpreter will report it properly
    if not find_cc():
        sys.stderr.write("[Agni] --fast needs a C compiler (Termux: pkg install clang, elsewhere: pip install ziglang). "
                         "Running in the interpreter instead.\n")
        return None
    cache = os.path.join(os.environ.get("AGNI_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "agni"))
    os.makedirs(cache, exist_ok=True)
    exe = os.path.join(cache, hashlib.sha256(c_code.encode("utf-8")).hexdigest()[:20] + (".exe" if os.name == "nt" else ""))
    if not os.path.exists(exe):
        try:
            build(c_code, exe, None, "-O2")
        except (RuntimeError, OSError) as ex:
            sys.stderr.write("[Agni] --fast: the C build failed (%s). Running in the interpreter instead.\n" % ex)
            return None
    sys.stdout.flush()
    return subprocess.call([exe] + list(args))


def cmd_install(a):
    import subprocess
    print("[Agni] Installing Python libraries: " + " ".join(a.libs))
    code = subprocess.call([sys.executable, "-m", "pip", "install"] + a.libs)
    if code == 0:
        print("[Agni] Done. Use it with:  let lib = python(\"%s\")" % a.libs[0])
    return code


def cmd_check(a):
    from .errors import AgniError
    from .parser import Loader
    from .compiler import Compiler
    try:
        with open(a.file, encoding="utf-8") as fh:
            src = fh.read()
    except OSError as ex:
        sys.stderr.write("[Agni] Can't open '%s': %s\n" % (a.file, ex.strerror or ex))
        return 2
    try:
        prog = Loader().parse(src, a.file)
    except AgniError as ex:
        ex.file = ex.file or a.file
        _err(ex, "Syntax error")
        return 1
    try:
        Compiler().compile_ast(prog)
        print("[Agni] %s: OK (syntax and units checked; it can also be compiled with `agni build`)." % a.file)
    except Unsupported as ex:
        print("[Agni] %s: syntax OK. Units are checked when it runs (line %s uses %s)." %
              (a.file, ex.line, ex.msg.split(" isn't")[0].lower()))
    except AgniError as ex:
        ex.file = ex.file or a.file
        _err(ex, "Error")
        return 1
    return 0


def cmd_build(a):
    from .parser import Loader
    from .compiler import Compiler, build, find_cc
    try:
        with open(a.file, encoding="utf-8") as fh:
            src = fh.read()
    except OSError as ex:
        sys.stderr.write("[Agni] Can't open '%s': %s\n" % (a.file, ex.strerror or ex))
        return 2
    try:
        c_code = Compiler().compile_ast(Loader().parse(src, a.file))
    except AgniError as ex:
        ex.file = ex.file or a.file
        _err(ex, "Compile error")
        sys.stderr.write("[Agni] No program was built.\n")
        return 1
    base = os.path.splitext(a.file)[0]
    if a.c_only:
        out = a.output or base + ".c"
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(c_code)
        print("[Agni] Wrote " + out)
        return 0
    out = a.output or base + (".exe" if os.name == "nt" else "")
    if not find_cc(a.cc):
        c_path = base + ".c"
        with open(c_path, "w", encoding="utf-8") as fh:
            fh.write(c_code)
        sys.stderr.write("[Agni] No C compiler found, so I wrote %s instead.\n"
                         "[Agni] Install one to build programs:\n"
                         "         Android (Termux): pkg install clang\n"
                         "         Windows/Mac/Linux: pip install ziglang   (or install clang / gcc)\n" % c_path)
        return 3
    try:
        build(c_code, out, a.cc, "-O2")
    except RuntimeError as ex:
        sys.stderr.write("[Agni] The C compiler failed (this is a bug in agnic, please report it):\n%s\n" % ex)
        return 70
    print("[Agni] Built native program: " + out)
    return 0


def cmd_repl(a):
    from .repl import repl
    return repl()


def cmd_demo(a):
    from .runner import run_source
    from .demos import DEMOS
    for name, src in DEMOS:
        print("\n========== AGNI DEMO: %s ==========" % name.upper())
        run_source(src, "demo-%s.agni" % name)
    print("\nTip: run your own file with  agni myfile.agni")
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")   # never crash on an emoji in a Windows console
        except (AttributeError, ValueError):
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in COMMANDS and not argv[0].startswith("-"):
        argv = ["run"] + argv                  # agni file.agni
    p = argparse.ArgumentParser(prog="agni", description="Agni %s: a small, safe language for space, crypto and AI."
                                % __version__)
    p.add_argument("--version", action="version", version="agni " + __version__)
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="run a program")
    r.add_argument("--fast", action="store_true", help="compile to native code first (C speed)")
    r.add_argument("file")
    r.add_argument("args", nargs=argparse.REMAINDER, help="passed to the program as args()")
    b = sub.add_parser("build", help="compile to a native program")
    b.add_argument("file")
    b.add_argument("-o", "--output")
    b.add_argument("--c-only", action="store_true", help="only write the C file")
    b.add_argument("--cc", help="C compiler to use, e.g. clang or 'zig cc'")
    c = sub.add_parser("check", help="check for errors without running")
    c.add_argument("file")
    sub.add_parser("repl", help="interactive prompt")
    sub.add_parser("demo", help="run the built-in demos")
    sub.add_parser("help", help="show this help")
    ins = sub.add_parser("install", help="install Python libraries for python(\"...\")")
    ins.add_argument("libs", nargs="+")
    a = p.parse_args(argv)
    if a.cmd == "help":
        p.print_help(); return 0
    if a.cmd is None:
        return cmd_repl(a)
    return {"run": cmd_run, "build": cmd_build, "check": cmd_check, "repl": cmd_repl, "demo": cmd_demo,
            "install": cmd_install}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
