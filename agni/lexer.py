"""Turns source text into tokens: (kind, value, line, col)."""
from .errors import AgniError

KEYWORDS = {"let", "fn", "return", "if", "else", "while", "for", "in", "true", "false",
            "and", "or", "not", "secret", "requires", "ensures", "to", "break", "continue",
            "import", "unit", "try", "catch", "nothing"}

TWO_CHAR = ("==", "!=", "<=", ">=", "**", "+=", "-=", "*=", "/=", "%=")
ONE_CHAR = "+-*/%<>=(){}[],@^:;."
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "0": "\0", "{": "{", "}": "}"}


def lex(src, file=None):
    toks, i, line, line_start, n = [], 0, 1, 0, len(src)
    if src.startswith("\ufeff"):
        i = 1
    while i < n:
        c = src[i]
        col = i - line_start + 1
        if c == "\n":
            line += 1; i += 1; line_start = i; continue
        if c in " \t\r":
            i += 1; continue
        if c == "#":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c.isdigit():
            j = i
            while j < n and (src[j].isdigit() or src[j] == "_"):
                j += 1
            if j + 1 < n and src[j] == "." and src[j + 1].isdigit():
                j += 1
                while j < n and (src[j].isdigit() or src[j] == "_"):
                    j += 1
            if j < n and src[j] in "eE":
                k = j + 1
                if k < n and src[k] in "+-":
                    k += 1
                if k < n and src[k].isdigit():
                    j = k
                    while j < n and src[j].isdigit():
                        j += 1
            text = src[i:j]
            if j < n and (src[j] == "." and j + 1 < n and src[j + 1].isdigit()):
                raise AgniError("'%s' is not a valid number." % (text + src[j:j + 2] + "..."), line, file=file, col=col)
            if text.endswith("_") or "__" in text:
                raise AgniError("'%s' is not a valid number." % text, line,
                                "Underscores may only sit between digits, e.g. 1_000_000.", file=file, col=col)
            toks.append(("num", text.replace("_", ""), line, col)); i = j; continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            w = src[i:j]
            toks.append(("kw" if w in KEYWORDS else "id", w, line, col)); i = j; continue
        if c in "\"'":
            q, j, out = c, i + 1, []
            while True:
                if j >= n or src[j] == "\n":
                    raise AgniError("This text was never closed with a %s mark." % q, line,
                                    "Text must start and end on the same line. Use \\n for a new line.",
                                    file=file, col=col)
                ch = src[j]
                if ch == q:
                    break
                if ch == "\\":
                    nxt = src[j + 1] if j + 1 < n else ""
                    if nxt not in ESCAPES:
                        raise AgniError("Unknown escape '\\%s' in text." % nxt, line,
                                        "Known escapes: \\n \\t \\\\ \\\" \\'", file=file, col=j - line_start + 1)
                    out.append(ESCAPES[nxt]); j += 2; continue
                out.append(ch); j += 1
            toks.append(("str", "".join(out), line, col)); i = j + 1; continue
        two = src[i:i + 2]
        if two in TWO_CHAR:
            toks.append(("op", two, line, col)); i += 2; continue
        if c in ONE_CHAR:
            toks.append(("op", c, line, col)); i += 1; continue
        raise AgniError("I don't understand the symbol '%s'." % c, line, file=file, col=col)
    toks.append(("eof", "", line, i - line_start + 1))
    return toks
