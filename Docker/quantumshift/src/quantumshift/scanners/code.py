"""Source-code scanner: tree-sitter parsing + YAML call-pattern rules."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import tree_sitter_javascript as tsjs
import tree_sitter_python as tspy
import tree_sitter_typescript as tsts
from tree_sitter import Language, Node, Parser

from ..models import Family, Finding, Location, Source, Usage, make_finding_id
from ..redact import redact
from ..rules import ArgSpec, Rule

MAX_FILE_BYTES = 1_000_000
DEFAULT_IGNORE_DIRS = frozenset(
    {
        ".git", "node_modules", "vendor", "build", "dist", "__pycache__", ".venv", "venv",
        ".tox", ".mypy_cache", ".ruff_cache", ".pytest_cache", ".idea", ".next", "target",
    }
)
EXT_TO_LANG = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
    ".cjs": "javascript", ".ts": "typescript", ".tsx": "tsx",
}
RULE_LANG = {"python": "python", "javascript": "javascript", "typescript": "javascript",
             "tsx": "javascript"}

_LANGS: dict[str, Language] = {
    "python": Language(tspy.language()),
    "javascript": Language(tsjs.language()),
    "typescript": Language(tsts.language_typescript()),
    "tsx": Language(tsts.language_tsx()),
}
_PARSERS: dict[str, Parser] = {}


def _parser(lang: str) -> Parser:
    if lang not in _PARSERS:
        _PARSERS[lang] = Parser(_LANGS[lang])
    return _PARSERS[lang]


# --- resolution of argument values -----------------------------------------------------------

UNRESOLVED = "unresolved"
ABSENT = "absent"
OK = "ok"


@dataclass
class Resolved:
    status: str
    values: list[str | int] = field(default_factory=list)


def _text(node: Node) -> str:
    return node.text.decode("utf-8", "replace") if node.text else ""


def _string_literal(node: Node) -> str | None:
    if node.type == "string":  # python and js
        if any(c.type in ("interpolation", "template_substitution") for c in node.children):
            return None
        parts = [_text(c) for c in node.children if c.type in ("string_content", "string_fragment")]
        if parts or len(node.children) <= 2:
            return "".join(parts)
        return None
    if node.type == "template_string":
        if any(c.type == "template_substitution" for c in node.children):
            return None
        raw = _text(node)
        return raw[1:-1]
    return None


def _int_literal(node: Node) -> int | None:
    if node.type in ("integer", "number"):
        raw = _text(node).replace("_", "")
        try:
            return int(raw, 0)
        except ValueError:
            try:
                f = float(raw)
            except ValueError:
                return None
            return int(f) if f.is_integer() else None
    return None


def _segments(node: Node) -> list[str]:
    """Dotted name segments of a callee/expression; '*' marks parts that are not plain names."""
    if node.type in ("identifier", "property_identifier"):
        return [_text(node)]
    if node.type == "attribute":  # python
        obj, attr = node.child_by_field_name("object"), node.child_by_field_name("attribute")
        if obj is not None and attr is not None:
            return [*_segments(obj), _text(attr)]
    if node.type == "member_expression":  # js
        obj, prop = node.child_by_field_name("object"), node.child_by_field_name("property")
        if obj is not None and prop is not None:
            return [*_segments(obj), _text(prop)]
    if node.type == "call" or node.type == "call_expression":
        fn = node.child_by_field_name("function")
        return _segments(fn) if fn is not None else ["*"]
    return ["*"]


@dataclass
class FileContext:
    language: str
    constants: dict[str, str | int | None]
    imports: set[str]


def _collect_context(root: Node, language: str) -> FileContext:
    constants: dict[str, str | int | None] = {}
    imports: set[str] = set()

    def record(name: str, value: str | int | None) -> None:
        if name in constants and constants[name] != value:
            constants[name] = None  # ambiguous: assigned different values
        else:
            constants[name] = value

    stack = [root]
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        if language == "python":
            if n.type == "assignment":
                left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
                if left is not None and right is not None and left.type == "identifier":
                    v: str | int | None = _int_literal(right)
                    if v is None:
                        v = _string_literal(right)
                    record(_text(left), v)
            elif n.type == "import_statement":
                for c in n.named_children:
                    target = c.child_by_field_name("name") if c.type == "aliased_import" else c
                    if target is not None:
                        imports.add(_text(target))
            elif n.type == "import_from_statement":
                mod = n.child_by_field_name("module_name")
                if mod is not None:
                    imports.add(_text(mod))
        else:
            if n.type == "variable_declarator":
                name, value = n.child_by_field_name("name"), n.child_by_field_name("value")
                if name is not None and value is not None and name.type == "identifier":
                    v2: str | int | None = _int_literal(value)
                    if v2 is None:
                        v2 = _string_literal(value)
                    record(_text(name), v2)
            elif n.type == "import_statement":
                src = n.child_by_field_name("source")
                if src is not None and (s := _string_literal(src)) is not None:
                    imports.add(s)
            elif n.type == "call_expression":
                fn = n.child_by_field_name("function")
                args = n.child_by_field_name("arguments")
                if fn is not None and _text(fn) == "require" and args is not None:
                    for a in args.named_children[:1]:
                        if (s := _string_literal(a)) is not None:
                            imports.add(s)
    return FileContext(language=language, constants=constants, imports=imports)


def _imports_match(ctx: FileContext, wanted: list[str]) -> bool:
    for imp in ctx.imports:
        for w in wanted:
            if imp == w or imp.startswith(w + ".") or imp.startswith(w + "/"):
                return True
    return False


def _positional_args(call: Node) -> tuple[list[Node], dict[str, Node], bool]:
    """Return (positional nodes, keyword nodes, has_splat_before_end)."""
    args = call.child_by_field_name("arguments")
    pos: list[Node] = []
    kw: dict[str, Node] = {}
    splat = False
    if args is None:
        return pos, kw, splat
    for c in args.named_children:
        if c.type == "comment":
            continue
        if c.type == "keyword_argument":
            name, value = c.child_by_field_name("name"), c.child_by_field_name("value")
            if name is not None and value is not None:
                kw[_text(name)] = value
        elif c.type in ("list_splat", "dictionary_splat", "spread_element"):
            splat = True
        else:
            pos.append(c)
    return pos, kw, splat


def _convert(node: Node, kind: str, ctx: FileContext) -> Resolved:
    if kind == "int":
        v = _int_literal(node)
        if v is None and node.type == "identifier":
            c = ctx.constants.get(_text(node))
            v = c if isinstance(c, int) else None
        return Resolved(OK, [v]) if v is not None else Resolved(UNRESOLVED)
    if kind == "string":
        s = _string_literal(node)
        if s is None and node.type == "identifier":
            c2 = ctx.constants.get(_text(node))
            s = c2 if isinstance(c2, str) else None
        return Resolved(OK, [s]) if s is not None else Resolved(UNRESOLVED)
    if kind == "name":
        if node.type in ("identifier", "attribute", "member_expression", "call",
                         "call_expression"):
            segs = _segments(node)
            if segs and segs[-1] != "*":
                return Resolved(OK, [segs[-1]])
        return Resolved(UNRESOLVED)
    if kind == "string_list":
        if node.type in ("list", "tuple", "array", "set"):
            vals: list[str | int] = []
            for el in node.named_children:
                r = _convert(el, "string", ctx)
                if r.status == OK:
                    vals.extend(r.values)
            return Resolved(OK, vals) if vals else Resolved(UNRESOLVED)
        r = _convert(node, "string", ctx)
        return r
    return Resolved(UNRESOLVED)


def _object_property(node: Node, prop: str, ctx: FileContext) -> Node | None | str:
    """Find `prop` in an object/dict literal. Returns Node, None (absent) or 'unresolved'."""
    if node.type not in ("object", "dictionary"):
        return "unresolved"
    for pair in node.named_children:
        if pair.type == "pair":
            key = pair.child_by_field_name("key")
            if key is None:
                continue
            key_text = _string_literal(key) if key.type == "string" else _text(key)
            if key_text == prop:
                val = pair.child_by_field_name("value")
                return val if val is not None else "unresolved"
        elif pair.type == "shorthand_property_identifier" and _text(pair) == prop:
            return pair
        elif pair.type in ("spread_element", "dictionary_splat"):
            return "unresolved"
    return None


def resolve_arg(spec: ArgSpec, call: Node, ctx: FileContext) -> Resolved:
    pos, kw, splat = _positional_args(call)
    node: Node | None = None
    if spec.arg is not None and spec.arg in kw:
        node = kw[spec.arg]
    elif spec.position is not None:
        if spec.position < len(pos):
            if splat:
                return Resolved(UNRESOLVED)
            node = pos[spec.position]
        elif splat:
            return Resolved(UNRESOLVED)
    if node is None:
        return Resolved(ABSENT)
    if spec.property is not None:
        found = _object_property(node, spec.property, ctx)
        if found is None:
            return Resolved(ABSENT)
        if isinstance(found, str):
            return Resolved(UNRESOLVED)
        node = found
    return _convert(node, spec.kind, ctx)


# --- rule application ------------------------------------------------------------------------


def _callee_matches(segs: list[str], patterns: list[str]) -> bool:
    for p in patterns:
        want = p.split(".")
        if len(segs) >= len(want) and segs[-len(want):] == want:
            return True
    return False


def _key_or_curve(rule: Rule, call: Node, ctx: FileContext) -> tuple[str | None, float]:
    """Return (value, confidence multiplier)."""
    saw_unresolved = False
    for spec in rule.extract.values():
        r = resolve_arg(spec, call, ctx)
        if r.status == OK and r.values:
            return str(r.values[0]), 1.0
        if r.status == UNRESOLVED:
            saw_unresolved = True
    if saw_unresolved:
        return "unknown", 0.7
    return None, 1.0


def apply_rule(
    rule: Rule, call: Node, ctx: FileContext, path: str, source_lines: bytes
) -> Iterator[Finding]:
    base_conf = rule.confidence
    if rule.imports and not _imports_match(ctx, rule.imports):
        base_conf *= 0.6

    variants: list[tuple[str | None, Family, Usage, str | None, float]] = []
    sel = rule.selector
    if sel is not None:
        r = resolve_arg(sel, call, ctx)
        if r.status != OK:
            if sel.on_unresolved == "emit":
                variants.append((rule.algorithm, rule.family, rule.usage, None, 0.5))
        else:
            table = {(k.lower() if sel.case_insensitive else k): v for k, v in sel.values.items()}
            for raw in r.values:
                key = str(raw).lower() if sel.case_insensitive else str(raw)
                sv = table.get(key)
                if sv is None:
                    continue
                variants.append(
                    (sv.algorithm or rule.algorithm or str(raw).upper(),
                     sv.family or rule.family, sv.usage or rule.usage,
                     sv.key_size_or_curve, 1.0)
                )
    else:
        variants.append((rule.algorithm, rule.family, rule.usage, None, 1.0))

    line = call.start_point[0] + 1
    for algorithm, family, usage, fixed_key, mult in variants:
        key_val: str | None
        if fixed_key is not None:
            key_val, kmult = fixed_key, 1.0
        else:
            key_val, kmult = _key_or_curve(rule, call, ctx)
        conf = round(max(0.05, min(1.0, base_conf * mult * kmult)), 2)
        assert algorithm is not None
        yield Finding(
            id=make_finding_id(rule.id, path, line, algorithm, key_val),
            source=Source.CODE,
            location=Location(file=path, line=line),
            algorithm=algorithm,
            family=family,
            key_size_or_curve=key_val,
            usage=usage,
            library=rule.library,
            confidence=conf,
            evidence=redact(_text(call)),
            rule_id=rule.id,
        )


def scan_source(
    source: str | bytes, language: str, rules: list[Rule], path: str = "<snippet>"
) -> list[Finding]:
    """Scan one source string. `language` is python|javascript|typescript|tsx."""
    data = source.encode("utf-8") if isinstance(source, str) else source
    tree = _parser(language).parse(data)
    rule_lang = RULE_LANG[language]
    active = [r for r in rules if r.language == rule_lang]
    if not active:
        return []
    ctx = _collect_context(tree.root_node, rule_lang)
    call_type = "call" if rule_lang == "python" else "call_expression"
    findings: dict[str, Finding] = {}
    stack: list[Node] = [tree.root_node]
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        if n.type != call_type:
            continue
        fn = n.child_by_field_name("function")
        if fn is None:
            continue
        segs = _segments(fn)
        for rule in active:
            if _callee_matches(segs, rule.call):
                for f in apply_rule(rule, n, ctx, path, data):
                    findings.setdefault(f.id, f)
    return sorted(findings.values(), key=lambda f: f.sort_key())


def iter_source_files(
    root: Path, ignore_dirs: frozenset[str] = DEFAULT_IGNORE_DIRS
) -> Iterator[Path]:
    """Yield scannable files under root. Never follows symlinks out of the tree."""
    root = root.resolve()
    if root.is_file():
        yield root
        return
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in ignore_dirs)
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            yield p


def scan_path(root: Path, rules: list[Rule], ignore_dirs: frozenset[str] = DEFAULT_IGNORE_DIRS,
              ) -> list[Finding]:
    root = root.resolve()
    base = root if root.is_dir() else root.parent
    out: list[Finding] = []
    for p in iter_source_files(root, ignore_dirs):
        lang = EXT_TO_LANG.get(p.suffix.lower())
        if lang is None:
            continue
        try:
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
            data = p.read_bytes()
        except OSError:
            continue
        rel = p.relative_to(base).as_posix()
        out.extend(scan_source(data, lang, rules, rel))
    return sorted(out, key=lambda f: f.sort_key())

