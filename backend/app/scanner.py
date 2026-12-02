from pathlib import PurePosixPath

from tree_sitter_language_pack import get_parser

VERSION = "2"
LANGUAGES = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
    ".cjs": "javascript", ".ts": "typescript", ".tsx": "tsx", ".java": "java",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp",
    ".hpp": "cpp", ".cs": "csharp", ".go": "go", ".rs": "rust", ".php": "php",
    ".rb": "ruby", ".kt": "kotlin", ".kts": "kotlin", ".swift": "swift",
    ".sql": "sql", ".html": "html", ".css": "css", ".json": "json",
    ".yaml": "yaml", ".yml": "yaml",
}
IMPORTS = {
    "python": {"import_statement", "import_from_statement"},
    "javascript": {"import_statement"}, "typescript": {"import_statement"},
    "tsx": {"import_statement"}, "java": {"import_declaration"},
    "c": {"preproc_include"}, "cpp": {"preproc_include"},
    "csharp": {"using_directive"}, "go": {"import_spec"},
    "rust": {"use_declaration"}, "php": {"namespace_use_declaration"},
    "kotlin": {"import", "import_header"}, "swift": {"import_declaration"},
    "css": {"import_statement"},
}
SYMBOLS = {
    "function_definition", "function_declaration", "method_declaration",
    "class_definition", "class_declaration", "interface_declaration",
    "struct_declaration", "function_item", "struct_item", "enum_item",
    "method_definition", "method", "singleton_method", "class", "module",
    "type_alias_declaration", "type_spec", "enum_declaration", "protocol_declaration",
    "class_specifier", "struct_specifier", "enum_specifier",
}
NO_SYMBOLS = {"sql", "html", "css", "json", "yaml", "dockerfile"}


def classify(path: str) -> str:
    name = PurePosixPath(path).name.lower()
    if name == "dockerfile" or name.startswith("dockerfile.") or name.endswith(".dockerfile"):
        return "dockerfile"
    return LANGUAGES.get(PurePosixPath(name).suffix, "text")


def analyze(language: str, data: bytes) -> dict:
    result = {"parse": "NOT_SUPPORTED", "symbols_status": "NOT_SUPPORTED",
              "imports_status": "NOT_SUPPORTED", "symbols": [], "imports": []}
    if language == "text":
        return result
    try:
        root = get_parser(language).parse(data).root_node
    except (LookupError, ValueError, RuntimeError, ImportError):
        result["parse"] = "ERROR"
        return result
    status = "ERROR" if root.has_error else "PASSED"
    result["parse"] = status
    if language not in NO_SYMBOLS:
        result["symbols_status"] = status
    if language in IMPORTS:
        result["imports_status"] = status
    pending = [root]
    while pending:
        node = pending.pop()
        target = None
        if language not in NO_SYMBOLS and node.type in SYMBOLS:
            target = node.child_by_field_name("name")
            if target is None and language in {"c", "cpp"}:
                declarator = node.child_by_field_name("declarator")
                while declarator is not None:
                    if declarator.type in {"identifier", "field_identifier", "qualified_identifier"}:
                        target = declarator
                        break
                    declarator = declarator.child_by_field_name("declarator")
            if target is None:
                target = next((child for child in node.named_children
                               if child.type in {"identifier", "simple_identifier", "type_identifier"}), None)
        is_import = node.type in IMPORTS.get(language, set())
        if is_import or target:
            value = node if is_import else target
            end_line = node.end_point.row + bool(node.end_point.column)
            result["imports" if is_import else "symbols"].append({
                "name": data[value.start_byte:min(value.end_byte, value.start_byte + 240)].decode("utf-8", "replace"),
                "kind": node.type, "start_line": node.start_point.row + 1,
                "end_line": max(end_line, node.start_point.row + 1),
            })
            if len(result["imports"]) + len(result["symbols"]) >= 2000:
                for key in ("symbols_status", "imports_status"):
                    if result[key] == "PASSED":
                        result[key] = "UNVERIFIED"
                break
        pending.extend(reversed(node.named_children))
    return result
