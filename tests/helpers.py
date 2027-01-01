import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agni.runner import run_source  # noqa: E402


def run(src, file="<test>", argv=None):
    """Run Agni source. Returns (stdout, stderr, exit_code)."""
    out, err = io.StringIO(), io.StringIO()
    code = run_source(src, file, argv=argv, out=out, err=err)
    return out.getvalue(), err.getvalue(), code


def out_of(src):
    o, e, c = run(src)
    if c != 0:
        raise AssertionError("program failed (%d):\n%s\n---\n%s" % (c, src, e))
    return o
