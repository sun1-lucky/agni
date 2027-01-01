"""Interactive Agni prompt."""
import sys

from . import __version__
from .errors import AgniError, AgniExit
from .interpreter import Interp
from .parser import Loader
from .values import show

BANNER = """Agni %s  -  type code and press Enter. Blocks { } can span lines.
Commands:  :help  :demo  :vars  :quit""" % __version__

HELP = """Examples:
  let moon = 384400 km
  moon / 3 day to km/h
  0.1 + 0.2 == 0.3
  secret let key = "abc"
  [1, 2, 3] @ [4, 5, 6]
  import "physics"
Full guide: docs/LANGUAGE.md"""


def _complete(src):
    depth = 0
    quote = None
    i = 0
    while i < len(src):
        ch = src[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote or ch == "\n":
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            while i < len(src) and src[i] != "\n":
                i += 1
        elif ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        i += 1
    return depth <= 0


def repl(stdin=None, out=None):
    try:
        import readline  # noqa: F401  (arrow keys and history where available)
    except ImportError:
        pass
    out = out or sys.stdout
    loader = Loader()
    it = Interp(loader, out=out)
    print(BANNER, file=out)
    buf = []
    while True:
        try:
            line = input("... " if buf else "agni> ")
        except EOFError:
            print(file=out)
            return 0
        except KeyboardInterrupt:
            print("\n(cancelled)", file=out)
            buf = []
            continue
        cmd = line.strip()
        if not buf and cmd.startswith(":"):
            if cmd in (":q", ":quit", ":exit"):
                return 0
            if cmd == ":help":
                print(HELP, file=out)
            elif cmd == ":demo":
                from .cli import cmd_demo
                cmd_demo(None)
            elif cmd == ":vars":
                for k, v in it.g.vars.items():
                    print("  %s = %s" % (k, show(v, True)), file=out)
            else:
                print("Unknown command. Try :help", file=out)
            continue
        buf.append(line)
        src = "\n".join(buf)
        if not _complete(src):
            continue
        buf = []
        if not src.strip():
            continue
        try:
            stmts = loader.parse(src, "<repl>")
            # show the value of a lone expression, like a calculator
            if len(stmts) == 1 and stmts[0][0] == "expr":
                v = it.eval(stmts[0][1], it.g)
                if v is not None:
                    print(show(v, True), file=out)
            else:
                it.run_program(stmts, "<repl>")
        except AgniError as ex:
            print(ex.render(), file=out)
        except AgniExit:
            return 0
        except RecursionError:
            print("[Agni] Error: Too many calls inside calls.", file=out)
        except KeyboardInterrupt:
            print("\n[Agni] Stopped.", file=out)
        except Exception as ex:   # keep the prompt alive
            print("[Agni] Internal error: %s: %s" % (type(ex).__name__, ex), file=out)
