"""Built-in static security rules with evidence that never includes captured values."""
import ast
import re

from .findings import finding

SECRET = re.compile(r"""\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token)\b\s*['"]?\s*[:=]\s*['"]([^'"\r\n]{8,})['"]""", re.I)
TOKEN = re.compile(r"\b(?:ghp_[A-Za-z0-9]{36}|AKIA[A-Z0-9]{16})\b")
PLACEHOLDER = re.compile(r"example|placeholder|change.?me|dummy|your.?|<|\$\{|test.?token|^x+$", re.I)


def analyze(path, language, data):
    source = data.decode("utf-8-sig")
    results = []
    status = "PASSED"

    def emit(rule, line, evidence, description, impact, remedy, severity="medium"):
        results.append(finding("security", rule, path, language, line, line, evidence,
                               description, impact, remedy, severity=severity))

    for number, line in enumerate(source.splitlines(), 1):
        if TOKEN.search(line) or any(not PLACEHOLDER.search(m.group(1)) for m in SECRET.finditer(line)):
            emit("credential-literal", number, "Credential-like value [REDACTED]",
                 "A literal matches a credential pattern.", "A valid credential could grant unauthorized access.",
                 "Verify through the credential owner, rotate if valid, and use a secret store.", "high")
        if language == "dockerfile" and re.match(r"^\s*FROM\s+\S+:latest(?:\s|$)", line, re.I):
            emit("floating-latest", number, "FROM uses the latest tag",
                 "The base image tag can change between builds.", "Build provenance may vary.",
                 "Pin a reviewed image digest.")
    if language == "python":
        try:
            root = ast.parse(source)
            aliases = {}
            for node in ast.walk(root):
                if isinstance(node, ast.Import):
                    aliases.update((item.asname or item.name, item.name) for item in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    aliases.update((item.asname or item.name, f"{node.module}.{item.name}") for item in node.names)
            for node in ast.walk(root):
                if not isinstance(node, ast.Call):
                    continue
                target = node.func
                if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                    name = aliases.get(target.value.id, target.value.id) + "." + target.attr
                elif isinstance(target, ast.Name):
                    name = aliases.get(target.id, "")
                else:
                    continue
                if name in {"pickle.load", "pickle.loads"}:
                    emit("pickle-deserialization", node.lineno, "Call to a pickle deserializer",
                         "Pickle deserialization can invoke code.", "Untrusted serialized input can compromise the process.",
                         "Use a data-only format for untrusted input.", "high")
                if name.startswith("subprocess.") and any(
                    item.arg == "shell" and isinstance(item.value, ast.Constant) and item.value.value is True
                    for item in node.keywords
                ):
                    emit("shell-enabled", node.lineno, "Subprocess call sets shell=True",
                         "The shell interprets the command string.", "Untrusted arguments can change the command.",
                         "Pass a fixed executable and an argument list with the shell disabled.", "high")
        except (SyntaxError, ValueError, RecursionError):
            status = "ERROR"
    return results, status
