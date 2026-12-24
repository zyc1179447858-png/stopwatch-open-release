#!/usr/bin/env python3
"""Round-2: run C source text where no C compiler exists.

Translates a deliberately SMALL subset of C -- exactly what the left-key
gesture core (src/stopwatch_keys.h) and toggle_hint()/gesture_hint()/
gesture_name() in src/stopwatch_ha.c use -- into Python, function by
function, straight from the file text. Anything outside the subset raises
NotSupported, so a construct it does not understand can never be silently
mistranslated into a passing test. Struct member names are checked against
the typedef, as a compiler would.

Subset: if/else, return, blocks, local declarations (int64_t/int/bool/
sw_left_act_t/const char *), assignment (=, also inside a condition), the
statement `*p = (T){0};`, `x[n++] = y;`, ?:, || && ! == != < <= > >=,
+ - *, ->, calls, string/integer literals (LL/U/L suffixes dropped).

What this is NOT: a compile. It does not check types, includes, prototypes,
format strings, integer width/overflow or undefined behaviour. Those stay
the job of tests/test_stopwatch_left_gesture_c.py and the cc part of
tests/test_stopwatch_ha_gesture.py: run them with cc too.
"""
import re

class NotSupported(Exception):
    pass

TYPES = {"int64_t", "int", "bool", "sw_left_act_t", "uint8_t", "uint32_t", "const", "char", "size_t", "unsigned", "sw_left_t", "void"}
TOK = re.compile(r'\s*(?:(?P<str>"(?:\\.|[^"\\])*")|(?P<num>\d+(?:LL|ULL|UL|U|L)?)\b|(?P<id>[A-Za-z_]\w*)|(?P<op>->|\+\+|--|&&|\|\||==|!=|<=|>=|[{}()\[\];,?:=<>+\-*!&.]))')

def tokens(src):
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    src = re.sub(r"//[^\n]*", " ", src)
    out, i = [], 0
    while i < len(src):
        if src[i:].strip() == "":
            break
        m = TOK.match(src, i)
        if not m or m.end() == i:
            raise NotSupported("cannot tokenize at: %r" % src[i:i + 30])
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        i = m.end()
    return out

def extract(source, name):
    """The whole definition of a function `name` (static or static inline)."""
    m = re.search(r"(?:static\s+(?:inline\s+)?)?[A-Za-z_][\w\s\*]*?\b" + name + r"\s*\(([^)]*)\)\s*\{", source)
    if not m:
        raise NotSupported(name + "() not found; refusing to test less")
    b = source.index("{", m.end() - 1)
    depth, e = 1, b + 1
    while depth:
        depth += (source[e] == "{") - (source[e] == "}")
        e += 1
    return name, m.group(1), source[b:e]

class Parser:
    PREC = {"||": 3, "&&": 4, "==": 8, "!=": 8, "<": 9, "<=": 9, ">": 9, ">=": 9, "+": 11, "-": 11, "*": 12}
    PY = {"||": "or", "&&": "and"}

    def __init__(self, toks, names, fields=None):
        self.t, self.i, self.names, self.fields = toks, 0, names, fields

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else ("eof", "")

    def take(self, want=None):
        tok = self.peek()
        if want is not None and tok[1] != want:
            raise NotSupported("expected %r, got %r" % (want, tok[1]))
        self.i += 1
        return tok

    def expr(self, min_prec=0):
        if self.peek()[0] == "id" and self.peek(1)[1] == "=":   # assignment expression
            name = self.take()[1]; self.take("=")
            return "(%s := %s)" % (name, self.expr(2))
        left = self.unary()
        while True:
            op = self.peek()[1]
            if op == "?" and min_prec <= 2:
                self.take("?"); a = self.expr(0); self.take(":"); b = self.expr(2)
                left = "(%s if %s else %s)" % (a, left, b)
                continue
            p = self.PREC.get(op)
            if p is None or p < min_prec or self.peek()[0] != "op":
                return left
            self.take()
            right = self.expr(p + 1)
            left = "(%s %s %s)" % (left, self.PY.get(op, op), right)

    def unary(self):
        kind, v = self.peek()
        if v == "!":
            self.take(); return "(not %s)" % self.unary()
        if v == "-":
            self.take(); return "(-%s)" % self.unary()
        if v == "(" and self.peek(1)[0] == "id" and self.peek(1)[1] in TYPES:
            raise NotSupported("casts are outside the subset")
        return self.postfix(self.primary())

    def primary(self):
        kind, v = self.take()
        if kind == "num":
            return re.sub(r"[A-Za-z]+$", "", v)
        if kind == "str":
            s = v
            while self.peek()[0] == "str":
                s = s[:-1] + self.take()[1][1:]
            return s
        if kind == "id":
            return self.names.get(v, v)
        if v == "(":
            e = self.expr(0); self.take(")"); return e
        raise NotSupported("unexpected %r" % v)

    def postfix(self, e):
        while True:
            v = self.peek()[1]
            if v == "->" or v == ".":
                self.take(); member = self.take()[1]
                if v == "->" and self.fields is not None and member not in self.fields:
                    raise NotSupported("no member %r in the struct" % member)
                e = "%s.%s" % (e, member)
            elif v == "(":
                self.take(); args = []
                while self.peek()[1] != ")":
                    args.append(self.expr(0))
                    if self.peek()[1] == ",": self.take()
                self.take(")"); e = "%s(%s)" % (e, ", ".join(args))
            elif v == "[":
                self.take(); idx = self.expr(0); self.take("]"); e = "%s[%s]" % (e, idx)
            elif v in ("++", "--"):
                raise NotSupported("++/-- only as x[n++] = y;")
            else:
                return e

    def block(self, ind):
        self.take("{"); out = []
        while self.peek()[1] != "}":
            out += self.stmt(ind)
        self.take("}")
        return out or [(ind, "pass")]

    def stmt(self, ind):
        kind, v = self.peek()
        if v == "{":
            return self.block(ind)
        if v == ";":
            self.take(); return []
        if v == "if":
            self.take(); self.take("("); c = self.expr(0); self.take(")")
            out = [(ind, "if %s:" % c)] + self.stmt(ind + 1)
            if self.peek()[1] == "else":
                self.take(); out += [(ind, "else:")] + self.stmt(ind + 1)
            return out
        if v == "return":
            self.take()
            if self.peek()[1] == ";":
                self.take(); return [(ind, "return None")]
            e = self.expr(0); self.take(";"); return [(ind, "return " + e)]
        if v == "*":                                   # *p = (T){0};
            self.take(); p = self.take()[1]; self.take("="); self.take("(")
            t = self.take()[1]; self.take(")"); self.take("{"); z = self.take()[1]; self.take("}"); self.take(";")
            if z != "0": raise NotSupported("only {0} compound literals")
            return [(ind, "_zero(%s)" % p)]
        if kind == "id" and v in TYPES:                # declaration
            while (self.peek()[0] == "id" and self.peek()[1] in TYPES) or self.peek()[1] == "*":
                self.take()
            out = []
            while True:
                name = self.take()[1]
                if self.peek()[1] == "[":
                    raise NotSupported("local arrays are outside the subset")
                if self.peek()[1] == "=":
                    self.take(); out.append((ind, "%s = %s" % (name, self.expr(2))))
                else:
                    out.append((ind, "%s = None" % name))
                if self.peek()[1] == ",":
                    self.take(); continue
                self.take(";"); return out
        start = self.i
        if (kind == "id" and self.peek(1)[1] == "[" and self.peek(2)[0] == "id" and self.peek(3)[1] == "++"
                and self.peek(4)[1] == "]" and self.peek(5)[1] == "="):
            arr = self.take()[1]; self.take("["); n = self.take()[1]; self.take("++"); self.take("]"); self.take("=")
            e = self.expr(2); self.take(";")
            return [(ind, "%s[%s] = %s" % (arr, n, e)), (ind, "%s += 1" % n)]
        lhs = self.postfix(self.primary())
        if self.peek()[1] == "=":
            self.take(); rhs = self.expr(2); self.take(";")
            return [(ind, "%s = %s" % (lhs, rhs))]
        self.i = start
        e = self.expr(0); self.take(";")
        return [(ind, e)]

def translate(source, name, names, fields=None):
    fname, params, body = extract(source, name)
    pn = []
    for p in [x.strip() for x in params.split(",") if x.strip() and x.strip() != "void"]:
        m = re.search(r"([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$", p)
        pn.append(m.group(1))
    ps = Parser(tokens(body), names, fields)
    lines = ps.block(1)
    if ps.peek()[0] != "eof":
        raise NotSupported("trailing tokens")
    return "def %s(%s):\n" % (fname, ", ".join(pn)) + "\n".join("    " * i + l for i, l in lines) + "\n"

def defines(source):
    return {m.group(1): m.group(2) for m in re.finditer(r"^#define\s+([A-Z_][A-Z0-9_]*)\s+\(?(-?\d+)\)?", source, re.M)}

def struct_fields(source, tname):
    m = re.search(r"typedef struct \{([^}]*)\}\s*" + tname + r";", source)
    if not m:
        raise NotSupported("struct %s not found" % tname)
    fields = []
    for decl in m.group(1).split(";"):
        decl = decl.strip()
        if decl:
            fields += [n.strip() for n in decl.split(None, 1)[1].split(",")]
    return fields

class _Struct:
    """A zero-initialised sw_left_t (member names checked at translation)."""
    def __init__(self, fields):
        for f in fields:
            setattr(self, f, 0)

ENUM = {"SW_LEFT_NONE": "'NONE'", "SW_LEFT_TAP": "'TAP'", "SW_LEFT_DOUBLE": "'DOUBLE'", "SW_LEFT_LONG": "'LONG'",
        "true": "True", "false": "False", "NULL": "None"}

def load_left_core(header_text):
    """Every `static inline ... sw_left_*()` of stopwatch_keys.h, translated."""
    d = defines(header_text)
    fields = struct_fields(header_text, "sw_left_t")
    names = dict(d); names.update(ENUM)
    fnames = re.findall(r"static inline \w+ (sw_left_\w+)\(", header_text)
    code = ""
    for f in fnames:
        code += translate(header_text, f, names, set(fields)) + "\n"
    ns = {"_zero": lambda p: [setattr(p, f, 0) for f in fields]}
    exec(compile(code, "stopwatch_keys.h(translated)", "exec"), ns)
    ns["new_state"] = lambda: _Struct(fields)
    ns["_source"] = code
    ns["_functions"] = fnames
    ns["_defines"] = d
    return ns

def json_field_is(body, key, value):
    """Python twin of stopwatch_ha.c json_field_is() (unchanged since 1.2.37;
    the C itself is exercised by tests/test_stopwatch_ha_client.py with cc)."""
    needle = '"%s"' % key
    at = body.find(needle)
    if at < 0:
        return False
    at += len(needle)
    while at < len(body) and body[at] in " \t\r\n": at += 1
    if at >= len(body) or body[at] != ":":
        return False
    at += 1
    while at < len(body) and body[at] in " \t\r\n": at += 1
    if not body.startswith(value, at):
        return False
    c = body[at + len(value):at + len(value) + 1]
    return not (c and c.isascii() and (c.isalnum() or c == "_"))

def load_hints(ha_c_text, functions=("toggle_hint", "gesture_hint", "gesture_name")):
    ns = {"json_field_is": json_field_is}
    code = ""
    for f in functions:
        code += translate(ha_c_text, f, dict(ENUM)) + "\n"
    exec(compile(code, "stopwatch_ha.c(translated)", "exec"), ns)
    ns["_source"] = code
    return ns
