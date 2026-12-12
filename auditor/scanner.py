"""Local detection. Only Finding.redacted() may be used for AI metadata."""

import ast
import os
import re
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

SENSITIVE = re.compile(
    r"(?:^|_)(?:api_?key|access_?key|token|secret|password|passwd|pwd)(?:_|$)",
    re.IGNORECASE,
)
ASSIGNMENT = re.compile(
    r"""(?im)\b(?P<name>[a-z_]\w*)["']?\s*[:=]\s*(?P<quote>["'])(?P<value>[^\r\n]+?)(?P=quote)"""
)
ENV_ASSIGNMENT = re.compile(
    r"""(?m)^[ \t]*(?:export[ \t]+)?(?P<name>[a-zA-Z_][a-zA-Z0-9_]*)[ \t]*=[ \t]*"""
    r"""(?P<value>"(?:[^"\\]|\\[\s\S])*"|'(?:[^'\\]|\\[\s\S])*'|[^\r\n]*)[^\r\n]*"""
)
KEYS = re.compile(
    r"(?<![\w-])(?:xai-|sk_test_|FAKE_AWS_KEY_DEMO|DEMO-FAKE-)[\w-]+"
)
CARDS = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?![ -]?\d)")
SKIP_DIRS = {".git", "venv", ".venv", "node_modules", "__pycache__", ".pytest_cache"}
SKIP_FILES = {".env.op", "nice_list_certificate.json"}


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    kind: str
    severity: int
    name: str = ""
    raw_value: str = field(default="", repr=False)
    start: int = field(default=-1, repr=False)
    end: int = field(default=-1, repr=False)

    def masked(self) -> str:
        if not self.raw_value:
            return ""
        return self.raw_value[:6] + "…" if len(self.raw_value) > 6 else "…"

    def redacted(self) -> dict:
        return {
            "file": self.file, "line": self.line, "kind": self.kind,
            "severity": self.severity, "masked": self.masked(),
        }


def is_env(path: Path) -> bool:
    return path.name == ".env" or (
        path.name.startswith(".env.") and not path.name.endswith((".example", ".sample", ".template"))
    )


def read_source(path: Path) -> str | None:
    data = path.read_bytes()
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _luhn(card: str) -> bool:
    digits = [int(char) for char in card if char.isdecimal()]
    total = sum(digit for digit in digits[::-2])
    total += sum(digit * 2 - (9 if digit > 4 else 0) for digit in digits[-2::-2])
    return digits[0] != 0 and total % 10 == 0


def _kind(value: str, name: str) -> tuple[str, int] | None:
    if value.startswith(("op://", "${", "$(")):
        return None
    card = CARDS.search(value)
    if card and _luhn(card.group()):
        return "Payment card", 5
    key = KEYS.search(value)
    if key:
        if key.group().startswith("xai-"):
            return "xAI API key", 5
        if key.group().startswith("sk_test_"):
            return "Stripe test key", 4
        if key.group().startswith("FAKE_AWS"):
            return "AWS demo key", 5
        return "Demo credential", 4
    if SENSITIVE.search(name):
        if any(word in name.lower() for word in ("pass", "pwd")):
            return "Hardcoded password", 5
        return "Hardcoded credential", 4
    return None


def _python_literals(source: str):
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))

    def offset(line: int, byte_col: int) -> int:
        return offsets[line - 1] + len(lines[line - 1].encode()[:byte_col].decode())

    names = {}
    formatted_parts = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, (ast.Name, ast.Attribute)):
                    names.setdefault(node.value, target.id if isinstance(target, ast.Name) else target.attr)
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
            target = node.target
            if isinstance(target, (ast.Name, ast.Attribute)):
                names[node.value] = target.id if isinstance(target, ast.Name) else target.attr
        elif isinstance(node, ast.keyword) and node.arg:
            names[node.value] = node.arg
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    names[value] = key.value
        elif isinstance(node, ast.JoinedStr):
            formatted_parts.update(node.values)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in formatted_parts:
            yield (
                names.get(node, ""), node.value, node.lineno,
                offset(node.lineno, node.col_offset),
                offset(node.end_lineno, node.end_col_offset),
            )


def _text_literals(source: str, dotenv: bool):
    if dotenv:
        for match in ENV_ASSIGNMENT.finditer(source):
            value = match["value"].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            else:
                value = re.split(r"[ \t]+#", value, maxsplit=1)[0].rstrip()
            yield match["name"], value, source.count("\n", 0, match.start()) + 1, match.start(), match.end()
        return

    assignments = list(ASSIGNMENT.finditer(source))
    for match in assignments:
        yield (
            match["name"], match["value"], source.count("\n", 0, match.start()) + 1,
            match.start("value"), match.end("value"),
        )
    for pattern in (KEYS, CARDS):
        for match in pattern.finditer(source):
            if any(item.start("value") <= match.start() < item.end("value") for item in assignments):
                continue
            yield "", match.group(), source.count("\n", 0, match.start()) + 1, match.start(), match.end()


def _ignored_envs(root: Path, env_files: list[str]) -> set[str]:
    if not env_files:
        return set()
    # An isolated Git directory makes this work for arbitrary folders and nested demos.
    git_env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    with TemporaryDirectory() as temp:
        subprocess.run(
            ["git", "init", "-q", "--template=", temp],
            check=True, capture_output=True, env=git_env,
        )
        checked = subprocess.run(
            ["git", "-c", "core.excludesFile=/dev/null", "--git-dir", str(Path(temp) / ".git"),
             "--work-tree", str(root), "-C", str(root), "check-ignore", "--no-index", "-z", "--stdin"],
            input=b"".join(os.fsencode(name) + b"\0" for name in env_files),
            capture_output=True, env=git_env,
        )
        if checked.returncode not in (0, 1):
            raise OSError("Could not read Git ignore rules")
        return {os.fsdecode(name) for name in checked.stdout.split(b"\0") if name}


def scan(root: Path) -> list[Finding]:
    root = Path(root).resolve()
    findings = []
    env_files = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(set(dirs) - SKIP_DIRS)
        for filename in sorted(set(files) - SKIP_FILES - {".git"}):
            path = Path(directory) / filename
            mode = path.lstat().st_mode
            if not stat.S_ISREG(mode):
                continue
            source = read_source(path)
            if source is None:
                continue
            relative = path.relative_to(root).as_posix()
            dotenv = is_env(path)
            if dotenv:
                env_files.append(relative)
            if mode & stat.S_IWOTH:
                findings.append(Finding(relative, 0, "World-writable file", 3))
            if filename == ".gitignore":
                continue
            try:
                literals = (
                    list(_python_literals(source)) if path.suffix == ".py" and not dotenv
                    else _text_literals(source, dotenv)
                )
            except (SyntaxError, ValueError):
                literals = _text_literals(source, dotenv)
            for name, value, line, start, end in literals:
                if not value.strip():
                    continue
                risk = _kind(value, name)
                if risk is None and dotenv and not value.startswith(("op://", "${", "$(")):
                    risk = ("Dotenv value", 3)
                if risk:
                    kind, severity = risk
                    if not dotenv:
                        name = re.sub(r"\W+", "_", name.upper(), flags=re.ASCII).strip("_")
                    if not name or name[0].isdigit():
                        name = re.sub(r"\W+", "_", kind.upper(), flags=re.ASCII)
                    findings.append(Finding(relative, line, kind, severity, name, value, start, end))
    for filename in set(env_files) - _ignored_envs(root, env_files):
        findings.append(Finding(filename, 0, "Unignored dotenv file", 4))
    return sorted(findings, key=lambda item: (item.file, item.line, item.start, item.kind))
