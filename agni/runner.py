"""Run Agni programs safely: friendly errors, deep recursion, Ctrl+C."""
import sys
import threading

from .errors import AgniError, AgniExit
from . import interpreter
from .interpreter import Interp, Stopped
from .parser import Loader

INTERNAL = ("[Agni] Internal error: %s\n"
            "[Agni] This is a bug in Agni itself, not in your program. Please report it with the file that caused it.")


def _big_stack(fn):
    """Run fn in a thread with a large stack so deep (but finite) recursion works."""
    result = {}

    def target():
        try:
            result["v"] = fn()
        except BaseException as ex:   # re-raised in the caller
            result["e"] = ex

    old_limit = sys.getrecursionlimit()
    for size in (256, 64, 16):
        try:
            threading.stack_size(size * 1024 * 1024)
            break
        except (ValueError, RuntimeError):
            continue
    sys.setrecursionlimit(max(old_limit, 60000 if size >= 64 else 12000))
    try:
        t = threading.Thread(target=target, daemon=True)
        t.start()
        interpreter.STOP[0] = False
        try:
            while t.is_alive():
                t.join(0.1)
        except KeyboardInterrupt:
            interpreter.STOP[0] = True
            t.join(2)
            raise
        finally:
            interpreter.STOP[0] = False
    finally:
        threading.stack_size(0)
        sys.setrecursionlimit(old_limit)
    if "e" in result:
        if isinstance(result["e"], Stopped):
            raise KeyboardInterrupt()
        raise result["e"]
    return result.get("v")


def run_source(src, file="<string>", argv=None, out=None, err=None):
    """Run a program. Returns the exit code (0 = fine)."""
    err = err or sys.stderr
    out = out or sys.stdout

    def go():
        loader = Loader()
        it = Interp(loader, argv=argv, out=out)
        it.run_program(loader.parse(src, file), file)

    try:
        _big_stack(go)
        return 0
    except AgniError as ex:
        out.flush()
        if ex.file is None:
            ex.file = file
        err.write("\n" + ex.render() + "\n")
        return 1
    except AgniExit as ex:
        return ex.code
    except RecursionError:
        out.flush()
        err.write("\n[Agni] Error: Too many calls inside calls.\n"
                  "[Agni] Hint: A function probably calls itself forever. Check its stopping rule.\n")
        return 1
    except KeyboardInterrupt:
        out.flush()
        err.write("\n[Agni] Stopped (Ctrl+C).\n")
        return 130
    except MemoryError:
        err.write("\n[Agni] Error: Ran out of memory.\n")
        return 1
    except Exception as ex:   # never show a Python traceback to an Agni user
        import traceback
        err.write("\n" + INTERNAL % ("%s: %s" % (type(ex).__name__, ex)) + "\n")
        if "AGNI_DEBUG" in __import__("os").environ:
            traceback.print_exc()
        return 70


def run_file(path, argv=None):
    try:
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
    except OSError as ex:
        sys.stderr.write("[Agni] Can't open '%s': %s\n" % (path, ex.strerror or ex))
        return 2
    except UnicodeDecodeError:
        sys.stderr.write("[Agni] '%s' isn't a text file (save it as UTF-8).\n" % path)
        return 2
    return run_source(src, path, argv=argv)
