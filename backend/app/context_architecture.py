"""Resolve static Python and JavaScript-family imports against captured paths."""
import ast
from collections import defaultdict, deque
from pathlib import PurePosixPath
import posixpath
import re
from sys import stdlib_module_names

import networkx as nx

from .context_syntax import JS, children, safe_text
from .scanner import get_parser

SUPPORTED = JS | {"python"}
MAX_EDGES = 10000
SPECIFIER = re.compile(r"[a-zA-Z0-9@_./:+-]{1,180}")
JS_EXT = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".json")


def imports(language, data):
    if language not in SUPPORTED:
        return "NOT_SUPPORTED", []
    data = data.removeprefix(b"\xef\xbb\xbf")
    if language == "python":
        try:
            root = ast.parse(data.decode())
        except (SyntaxError, ValueError, RecursionError):
            return "ERROR", []
        values = []
        for node in ast.walk(root):
            if isinstance(node, ast.Import):
                values.extend((item.name, node.lineno, ()) for item in node.names)
            elif isinstance(node, ast.ImportFrom):
                values.append(("." * node.level + (node.module or ""), node.lineno,
                               tuple(item.name for item in node.names)))
        return "PASSED", values
    root = get_parser(language).parse(data).root_node
    if root.has_error:
        return "ERROR", []
    values = []
    for node in children(root):
        if node.type in {"import_statement", "export_statement"}:
            target = node.child_by_field_name("source")
            if target is not None:
                value = data[target.start_byte + 1:target.end_byte - 1].decode()
                if not SPECIFIER.fullmatch(value) or "://" in value:
                    value = "[REDACTED]"
                values.append((value, node.start_point.row + 1, ()))
    return "PASSED", values


def python_names(path):
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    options = [".".join(parts)] if parts else []
    if len(parts) > 1 and parts[0] == "src":
        options.append(".".join(parts[1:]))
    return options


def graph_for(paths, declarations, python_externals=()):
    python = defaultdict(list)
    by_path = {path: lang for path, lang in paths}
    for path, lang in paths:
        if lang == "python":
            for module in python_names(path):
                python[module].append(path)
    edges = {}
    limited = False
    for path, specifier, line, names in declarations:
        if len(edges) >= MAX_EDGES:
            limited = True
            break
        language = by_path[path]
        if not SPECIFIER.fullmatch(specifier):
            targets = [(None, "unresolved", "unsupported specifier")]
        elif language in JS:
            targets = [resolve_js(path, specifier, by_path)]
        else:
            targets = resolve_python(path, specifier, names, python, python_externals)
        for target, kind, confidence in targets:
            if len(edges) >= MAX_EDGES:
                limited = True
                break
            displayable = SPECIFIER.fullmatch(specifier) and "://" not in specifier
            label = safe_text(specifier) if displayable else "[REDACTED]"
            edge = {"source": path, "target": target if kind == "internal" else None,
                    "dependency": label, "kind": kind, "confidence": confidence, "line": line}
            key = (path, target, label, kind)
            edges.setdefault(key, edge)
    internals = nx.DiGraph()
    internals.add_nodes_from(by_path)
    internals.add_edges_from((edge["source"], edge["target"]) for edge in edges.values() if edge["kind"] == "internal")
    cycles = []
    for component in nx.strongly_connected_components(internals):
        if len(component) > 1 or any(internals.has_edge(node, node) for node in component):
            entry = min(component)
            witness = nx.find_cycle(internals.subgraph(component), source=entry)
            cycles.append({"members": sorted(component), "path": [a for a, _ in witness] + [witness[-1][1]]})
    nodes = [{"id": path, "language": lang, "module": (python_names(path) or [path])[0] if lang == "python" else path,
              "fan_in": internals.in_degree(path), "fan_out": internals.out_degree(path),
              "status": "SUPPORTED" if lang in SUPPORTED else "NOT_SUPPORTED"}
             for path, lang in paths]
    return {"nodes": nodes, "edges": list(edges.values()), "cycles": sorted(cycles, key=lambda cycle: cycle["members"]),
            "limited": limited}


def resolve_js(path, specifier, paths):
    if not specifier.startswith(("./", "../")):
        if specifier.startswith(("/", "#", "~", "@/")) or ":" in specifier and not specifier.startswith("node:"):
            return None, "unresolved", "unsupported alias or URL"
        return specifier, "external", "inferred package specifier"
    base = posixpath.normpath(posixpath.join(posixpath.dirname(path), specifier))
    if base.startswith("../") or base in {".", ".."}:
        return None, "unresolved", "outside snapshot"
    if base in paths:
        return base, "internal", "resolved"
    matches = [item for ext in JS_EXT for item in (base + ext, base + "/index" + ext) if item in paths]
    if len(matches) == 1:
        return matches[0], "internal", "inferred extension or index"
    return None, "unresolved", "ambiguous" if matches else "target absent"


def resolve_python(path, specifier, names, lookup, python_externals):
    relative = len(specifier) - len(specifier.lstrip("."))
    module = specifier.lstrip(".")
    if relative:
        package = list(PurePosixPath(path).parent.parts)
        if package and package[0] == "src":
            package = package[1:]
        if len(package) < relative:
            return [(None, "unresolved", "outside package")]
        package = package[:len(package) - relative + 1]
        module = ".".join([*package, *([module] if module else [])])

    def pick(target):
        matches = lookup.get(target, [])
        if len(matches) == 1:
            return matches[0], "internal", "resolved" if relative else "inferred module root"
        if len(matches) > 1:
            return None, "unresolved", "ambiguous"
        return None

    parent = pick(module)
    results = []
    for name in names:
        child = pick(module + "." + name)
        if child is not None:
            results.append(child)
        elif parent and parent[0] != path:
            results.append(parent)
    if results:
        return results
    if parent and (not names or parent[0] != path):
        return [parent]
    if not relative and module.split(".")[0] in stdlib_module_names:
        return [(module, "external", "standard library")]
    if not relative and module.split(".")[0] in python_externals:
        return [(module, "external", "inferred from pinned package name")]
    return [(None, "unresolved", "module absent or externally installed")]


def internal_graph(graph):
    result = nx.DiGraph()
    result.add_nodes_from(node["id"] for node in graph["nodes"])
    result.add_edges_from((edge["source"], edge["target"]) for edge in graph["edges"] if edge["kind"] == "internal")
    return result


def impact(graph, seeds, limit=120):
    reverse = internal_graph(graph).reverse(copy=False)
    parent = dict.fromkeys(seeds)
    distance = dict.fromkeys(seeds, 0)
    pending = deque(sorted(seeds))
    while pending:
        current = pending.popleft()
        for dependent in sorted(reverse[current]):
            if dependent not in parent:
                parent[dependent] = current
                distance[dependent] = distance[current] + 1
                pending.append(dependent)
    ordered = sorted(parent.keys() - seeds, key=lambda item: (distance[item], item))
    affected = []
    for file in ordered[:limit]:
        path, previous = [file], parent[file]
        while previous is not None and len(path) < 60:
            path.append(previous)
            previous = parent[previous]
        affected.append({"file": file, "distance": distance[file], "path": path,
                         "path_limited": previous is not None})
    return {"interpretation": "Potential static impact. Runtime behavior is unverified.", "changed": sorted(seeds),
            "total": len(ordered), "affected": affected}


def changes(before, after):
    left, right = set(before), set(after)
    return {"added": sorted(right - left), "removed": sorted(left - right),
            "modified": sorted(key for key in left & right if before[key] != after[key])}


def drift(before, after, old_files, new_files, old_symbols, new_symbols):
    def modules(graph):
        return {node["id"]: node["module"] for node in graph["nodes"] if node["status"] == "SUPPORTED"}

    def edges(graph):
        return {(edge["source"], edge["target"] or "", edge["kind"], edge["dependency"]): edge["confidence"]
                for edge in graph["edges"]}

    def coupling(graph):
        return {node["id"]: [node["fan_in"], node["fan_out"]] for node in graph["nodes"]}

    known_cycles = {tuple(cycle["members"]) for cycle in before["cycles"]}
    previous, current = coupling(before), coupling(after)
    file_changes = changes(old_files, new_files)
    module_changes = changes(modules(before), modules(after))
    module_changes["modified"] = sorted(set(module_changes["modified"]) |
        (set(file_changes["modified"]) & modules(before).keys() & modules(after).keys()))
    previous_edges = edges(before)
    cyclic_membership = {path: i for i, cycle in enumerate(after["cycles"]) for path in cycle["members"]}
    cycle_edges = [edge for edge in edges(after) if edge not in previous_edges and edge[2] == "internal"
                   and edge[0] in cyclic_membership and cyclic_membership[edge[0]] == cyclic_membership.get(edge[1])]
    return {"files": file_changes, "symbols": changes(old_symbols, new_symbols), "modules": module_changes,
            "edges": changes(edges(before), edges(after)), "new_cycles": [cycle for cycle in after["cycles"]
                          if tuple(cycle["members"]) not in known_cycles],
            "new_cycle_edges": sorted(cycle_edges),
            "coupling": [{"file": path, "before": previous.get(path), "after": current.get(path)}
                         for path in sorted(previous.keys() | current.keys()) if previous.get(path) != current.get(path)],
            "interpretation": "Observed static drift. No architecture rule was evaluated."}
