"""Errors and how they are shown to people."""

# file name -> source text, so errors can quote the line that caused them
SOURCES = {}


class AgniError(Exception):
    """A problem in an Agni program, reported in plain English."""

    def __init__(self, msg, line=None, hint=None, file=None, col=None):
        super().__init__(msg)
        self.msg, self.line, self.hint, self.file, self.col = msg, line, hint, file, col

    def render(self, kind="Error"):
        where = ""
        if self.file and self.file != "<repl>":
            where += " in " + self.file
        if self.line:
            where += (", line %d" if where else " on line %d") % self.line
        out = ["[Agni] %s%s: %s" % (kind, where, self.msg)]
        src = SOURCES.get(self.file)
        if src is not None and self.line:
            lines = src.splitlines()
            if 0 < self.line <= len(lines):
                text = lines[self.line - 1]
                out.append("  %4d | %s" % (self.line, text.rstrip()))
                if self.col:
                    out.append("       | " + " " * (self.col - 1) + "^")
        if self.hint:
            out.append("[Agni] Hint: " + self.hint)
        return "\n".join(out)


class Unsupported(AgniError):
    """Valid Agni that the native compiler can't build yet."""


class AgniExit(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code
