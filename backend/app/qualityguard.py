"""Static metrics recorded per file and per supported callable."""
import ast
from collections import Counter
from io import StringIO
from math import log, log2
import re
import token
import tokenize

from tree_sitter_language_pack import get_parser

from .findings import finding

DEFAULTS = {"cyclomatic": 10, "cognitive": 15, "nesting": 4, "function_loc": 50,
            "fan_out": 10, "comment_overlap": 70}
PY_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
PY_FLOW = (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler,
           ast.Match, ast.comprehension)
JS_LANGUAGES = {"javascript", "typescript", "tsx"}
JS_FUNCTIONS = {"function_declaration", "function_expression", "arrow_function",
                "generator_function", "generator_function_declaration", "method_definition"}
JS_FLOW = {"if_statement", "for_statement", "for_in_statement", "while_statement",
           "do_statement", "catch_clause", "switch_case", "ternary_expression"}
MAX_CALLABLES = 500


def complexity(root, children, classify, nested_scope):
    cyclomatic, cognitive, deepest = 1, 0, 0
    stack = [(child, 0) for child in children(root)]
    while stack:
        node, depth = stack.pop()
        if nested_scope(node):
            continue
        decisions, flow = classify(node)
        cyclomatic += decisions
        cognitive += decisions + (depth if flow else 0)
        depth += int(flow)
        deepest = max(deepest, depth)
        stack.extend((child, depth) for child in children(node))
    return cyclomatic, cognitive, deepest


def python_decisions(node):
    if isinstance(node, ast.BoolOp):
        return len(node.values) - 1, False
    if isinstance(node, ast.Match):
        return sum(case.guard is not None or not (
            isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None
        ) for case in node.cases), True
    if isinstance(node, ast.comprehension):
        return 1 + len(node.ifs), True
    return (1, True) if isinstance(node, PY_FLOW) else (0, False)


def js_decisions(node):
    operator = node.child_by_field_name("operator")
    if node.type == "binary_expression" and operator and operator.type in {"&&", "||", "??"}:
        return 1, False
    return (1, True) if node.type in JS_FLOW else (0, False)


def maintainability(source, cyclomatic, loc):
    operators, operands = Counter(), Counter()
    for item in tokenize.generate_tokens(StringIO(source).readline):
        if item.type == token.OP:
            operators[item.string] += 1
        elif item.type in {token.NAME, token.NUMBER, token.STRING}:
            operands[item.string] += 1
    vocabulary = len(operators) + len(operands)
    volume = (operators.total() + operands.total()) * log2(vocabulary) if vocabulary else 0
    if volume <= 0 or loc <= 0:
        return None
    return round(max(0, (171 - 5.2 * log(volume) - 0.23 * cyclomatic - 16.2 * log(loc)) / 171 * 100), 2)


def analyze(path, language, data, index, limits):
    source = data.decode("utf-8-sig")
    lines = source.splitlines()
    metrics = {
        "file": path, "language": language, "loc": sum(bool(line.strip()) for line in lines),
        "functions": [], "maintainability": None, "documentation": None,
        "fan_out": None, "unsupported": [],
    }
    results = []
    limited = False

    def emit(rule, line, end, evidence, description, remedy):
        results.append(finding("quality", rule, path, language, line, end, evidence,
                               description, "May increase maintenance or testing effort.",
                               remedy, severity="low"))

    def callable_metrics(line, end, values):
        nonlocal limited
        if len(metrics["functions"]) >= MAX_CALLABLES:
            limited = True
            return
        counts = dict(zip(("cyclomatic", "cognitive", "nesting"), values))
        counts["function_loc"] = sum(bool(item.strip()) for item in lines[line - 1:end])
        for name, value in counts.items():
            if value > limits[name]:
                emit(name, line, end, f"{value} > {limits[name]}", f"Callable exceeds the {name.replace('_', ' ')} threshold.",
                     "Review the callable and simplify or split responsibilities.")
        metrics["functions"].append(dict(start_line=line, end_line=end, **counts))

    if index.get("imports_status") == "PASSED":
        distinct = {item["name"] for item in index.get("imports", [])}
        metrics["fan_out"] = len(distinct)
        if len(distinct) > limits["fan_out"]:
            emit("fan-out", 1, 1, f"{len(distinct)} import declarations",
                 "High syntactic import fan-out.", "Review dependency boundaries and injectable collaborators.")
    else:
        metrics["unsupported"].append("fan_out")

    if language == "python":
        try:
            root = ast.parse(source)
            nodes = list(ast.walk(root))
            targets = [node for node in nodes if isinstance(node, (*PY_FUNCTIONS, ast.ClassDef))
                       and not node.name.startswith("_")]
            metrics["documentation"] = {"eligible": len(targets),
                                        "documented": sum(ast.get_docstring(node) is not None for node in targets)}
            parents = {child: node for node in nodes for child in ast.iter_child_nodes(node)}
            sorted_loops = {}
            for node in nodes:
                if isinstance(node, PY_FUNCTIONS):
                    callable_metrics(node.lineno, node.end_lineno, complexity(
                        node, ast.iter_child_nodes, python_decisions,
                        lambda child: isinstance(child, (*PY_FUNCTIONS, ast.Lambda, ast.ClassDef)),
                    ))
                if isinstance(node, ast.ExceptHandler) and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    emit("swallowed-exception", node.lineno, node.end_lineno, "Exception handler contains only pass.",
                         "The exception is silently discarded.", "Handle expected exceptions explicitly.")
                if isinstance(node, (ast.For, ast.AsyncFor)) and isinstance(node.iter, ast.Call):
                    call = node.iter
                    if isinstance(call.func, ast.Name) and call.func.id == "sorted":
                        sorted_loops[node] = parents.get(node)
            for node, parent in sorted_loops.items():
                while parent is not None and not isinstance(parent, (*PY_FUNCTIONS, ast.ClassDef)):
                    if parent in sorted_loops:
                        emit("nested-sort", node.lineno, node.lineno, "Nested sorted() iteration",
                             "The inner sort may repeat for each outer iteration.", "Check invariance before moving or caching the sort.")
                        break
                    parent = parents.get(parent)
            for item in tokenize.generate_tokens(StringIO(source).readline):
                row = item.start[0]
                if item.type != token.COMMENT or item.start[1] == 0 and row == 1:
                    continue
                code = lines[row - 1][:item.start[1]].strip()
                if not code and row < len(lines):
                    code = lines[row].strip()
                words = set(re.findall(r"[a-z][a-z0-9]+", item.string.lower()))
                code_words = set(re.findall(r"[a-z][a-z0-9]+", code.lower()))
                if len(words) >= 3 and 100 * len(words & code_words) > limits["comment_overlap"] * len(words):
                    emit("comment-overlap", row, row, f"{len(words & code_words)}/{len(words)} overlapping tokens",
                         "The comment may repeat nearby code.", "Check whether the comment adds intent or constraints.")
            decisions = 1 + sum(python_decisions(node)[0] for node in nodes)
            metrics["maintainability"] = maintainability(source, decisions, metrics["loc"])
            if metrics["maintainability"] is None:
                metrics["unsupported"].append("maintainability: insufficient tokens or LOC")
        except (SyntaxError, tokenize.TokenError, RecursionError, ValueError):
            metrics["unsupported"].extend(["complexity", "maintainability", "documentation", "comment overlap", "performance"])
            return metrics, results, "ERROR"
    elif language in JS_LANGUAGES:
        metrics["unsupported"].extend(["maintainability", "documentation", "comment overlap", "performance"])
        root = get_parser(language).parse(data).root_node
        if root.has_error:
            metrics["unsupported"].append("complexity")
            return metrics, results, "ERROR"
        pending = [root]
        while pending:
            node = pending.pop()
            if node.type in JS_FUNCTIONS:
                callable_metrics(node.start_point.row + 1, max(node.start_point.row + 1,
                                 node.end_point.row + bool(node.end_point.column)),
                                 complexity(node, lambda n: n.named_children, js_decisions,
                                            lambda n: n.type in JS_FUNCTIONS))
            pending.extend(node.named_children)
    else:
        metrics["unsupported"].extend(["complexity", "maintainability", "documentation", "comment overlap", "performance"])
        return metrics, results, "NOT_SUPPORTED"
    if limited:
        metrics["unsupported"].append("callable metrics truncated after 500 callables")
    return metrics, results, "UNVERIFIED" if limited else "PASSED"
