"""Extract and fingerprint supported blocks from the T02 parser registry."""
from collections import defaultdict
from hashlib import sha256
import json
import re

from .scanner import get_parser

VERSION = "4"
JS = {"javascript", "typescript", "tsx"}
SUPPORTED = JS | {"python", "java", "go", "rust", "csharp"}
BLOCKS = {
    "function_definition", "function_declaration", "function_item", "method_definition",
    "method_declaration", "class_definition", "class_declaration",
    "arrow_function", "function_expression", "generator_function_declaration",
}
LITERALS = {"string", "string_literal", "template_string", "raw_string_literal", "interpreted_string_literal",
            "character_literal", "char_literal", "verbatim_string_literal", "regex",
            "real_literal", "float_literal", "integer_literal", "decimal_integer_literal",
            "decimal_floating_point_literal", "integer", "float", "number"}
IDENTIFIERS = {"identifier", "type_identifier", "field_identifier", "property_identifier", "shorthand_property_identifier"}
TOKEN = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{12,}|AKIA[A-Z0-9]{16}|sk[-_][A-Za-z0-9_-]{12,}|[A-Za-z0-9_]{32,})\b")
WORDS = re.compile(r"[\w]{2,}", re.UNICODE)
BLOCK_LIMIT = 120
SOURCE_LIMIT = 4800
NODE_LIMIT = 8000
SAFE_STRING_LITERALS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "utf-8", "ascii"}
SENSITIVE = re.compile(r"password|passwd|secret|token|credential|api[_-]?key|authorization|pin[_-]?code|\b(?:pin|otp)\b", re.I)
ARITHMETIC = {"+", "-", "*", "/", "//", "%", "**", "+=", "-=", "*=", "/="}


def sha(data):
    return sha256(data).hexdigest()


def safe_text(value):
    return TOKEN.sub("[REDACTED]", value)


def children(root):
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(reversed(node.named_children))


def extract(language, data):
    if language not in SUPPORTED:
        return {"status": "NOT_SUPPORTED", "blocks": []}
    source = data.removeprefix(b"\xef\xbb\xbf")
    root = get_parser(language).parse(source).root_node
    if root.has_error:
        return {"status": "ERROR", "blocks": []}
    blocks = []
    partial = False
    for node in children(root):
        if node.type not in BLOCKS:
            continue
        name = node.child_by_field_name("name")
        if name is None and node.type in {"arrow_function", "function_expression"} and node.parent.type == "variable_declarator":
            name = node.parent.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if name is None or body is None:
            continue
        statements = [child for child in body.named_children if "comment" not in child.type]
        if not statements and body.type in {"block", "statement_block", "class_body", "declaration_list"}:
            continue
        if node.end_byte - node.start_byte > 48000 or len(blocks) == BLOCK_LIMIT:
            partial = True
            continue
        result = fingerprint(node, name, source, len(statements))
        if result is None:
            partial = True
        elif result:
            blocks.append(result)
    return {"status": "UNVERIFIED" if partial else "PASSED", "blocks": blocks}


def fingerprint(block, name, source, statements):
    tokens = []
    edits = []
    identifiers = {}
    pending = [(block, False)]
    leaves = 0
    operators = set()
    # Sensitive declarations and calls may put the value on a different line.
    block_sensitive = SENSITIVE.search(source[block.start_byte:block.end_byte].decode("utf-8", "replace"))
    while pending:
        node, closing = pending.pop()
        if closing:
            tokens.append(")")
            continue
        if len(tokens) > NODE_LIMIT:
            return None
        if "comment" in node.type or node.type in LITERALS or "string" in node.type and node.is_named:
            raw = source[node.start_byte:node.end_byte]
            if "comment" not in node.type:
                tokens.extend((node.type, sha(raw)))
                leaves += 1
            literal = raw.decode("utf-8", "replace")
            quoted = len(literal) >= 2 and literal[0] in "'\"" and literal[-1] == literal[0]
            safe = not block_sensitive and (
                (quoted and literal[1:-1] in SAFE_STRING_LITERALS)
                or re.fullmatch(r"(?:[0-9]|[1-9][0-9])", literal)
            )
            if not safe:
                edits.append((node.start_byte, node.end_byte, b"[REDACTED]" + b"\n" * raw.count(b"\n")))
            continue
        tokens.append(node.type)
        if not node.child_count:
            raw = source[node.start_byte:node.end_byte].decode("utf-8", "replace")
            if raw in ARITHMETIC and not node.is_named:
                operators.add(raw.rstrip("="))
            if node.type in IDENTIFIERS:
                parent = node.parent
                callee = parent and parent.type in {"call", "call_expression", "invocation_expression"} and parent.child(0) == node
                if node.type in {"identifier", "shorthand_property_identifier"} and not callee:
                    tokens.append(str(identifiers.setdefault(raw, len(identifiers))))
                else:
                    tokens.append(sha(raw.encode()))
            elif node.is_named:
                tokens.append(sha(raw.encode()))
            leaves += 1
        else:
            tokens.append("(")
            pending.append((node, True))
            pending.extend((child, False) for child in reversed(node.children))
    cursor = block.start_byte
    pieces = []
    for start, end, text in edits:
        pieces.extend((source[cursor:start], text))
        cursor = end
    pieces.append(source[cursor:block.end_byte])
    redacted = safe_text(b"".join(pieces).decode("utf-8", "replace"))[:SOURCE_LIMIT]
    raw = source[block.start_byte:block.end_byte]
    return {"name": safe_text(source[name.start_byte:name.end_byte].decode("utf-8", "replace"))[:120],
            "kind": block.type, "start_line": block.start_point.row + 1,
            "end_line": max(block.start_point.row + 1, block.end_point.row + bool(block.end_point.column)),
            "fingerprint": sha(json.dumps(tokens, separators=(",", ":")).encode()),
            "clone_eligible": statements >= 2 and leaves >= 12, "operators": sorted(operators),
            "content_key": sha(redacted.encode()), "raw_hash": sha(raw), "text": redacted}


def location(block):
    return {key: block[key] for key in ("file", "name", "kind", "start_line", "end_line")}


def syntactic_groups(blocks):
    groups = defaultdict(list)
    for block in blocks:
        if not block.get("clone_eligible", True):
            continue
        groups[(block["language"], block["fingerprint"])].append(block)
    return [{"type": "syntactic", "fingerprint": key[1], "language": key[0],
             "match": "exact" if len({item["raw_hash"] for item in items}) == 1 else "normalized",
             "evidence": "Identical normalized AST SHA-256 across captured files.",
             "recommendation": "Review whether shared logic can be extracted while preserving callers and side effects.",
             "members": [location(item) for item in items]}
            for key, items in groups.items() if len({item["file"] for item in items}) > 1]


def words(text):
    expanded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).replace("_", " ")
    return {word.lower() for word in WORDS.findall(text + " " + expanded) if word.lower() != "redacted"}
