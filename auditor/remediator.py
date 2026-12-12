"""Plan local edits and render a redacted unified diff."""

import ast
import difflib
import os
import re
import stat
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile

from .scanner import Finding, _ignored_envs, _python_literals, is_env, read_source

VAULT = "agenthon-2026"
IGNORE_RULES = (".env", ".env.*")
REFERENCE_NAME = re.compile(r"^([A-Za-z_]\w*)\s*=", re.MULTILINE)


def without_secrets(text: str, findings: list[Finding]) -> str:
    values = {finding.raw_value for finding in findings if finding.raw_value}
    if not values:
        return text
    pattern = "|".join(re.escape(value) for value in sorted(values, key=lambda value: (-len(value), value)))
    return re.sub(pattern, "…", text)


@dataclass
class Change:
    path: Path
    before: str | None = field(repr=False)
    after: str | None = field(repr=False)
    mode_before: int | None
    mode_after: int
    redacted_before: str | None = field(default=None, repr=False)

    def apply(self) -> None:
        if self.path.is_symlink():
            raise OSError("Refusing to edit through a symlink")
        current = read_source(self.path) if self.path.exists() else None
        if current != self.before:
            raise OSError("File changed during the audit")
        if self.before == self.after:
            self.path.chmod(self.mode_after)
            return
        temp_path = None
        try:
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as temporary:
                temp_path = Path(temporary.name)
                temporary.write(self.after.encode("utf-8"))
                os.fchmod(temporary.fileno(), self.mode_after)
            os.replace(temp_path, self.path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


def _add_os_import(source: str) -> str:
    tree = ast.parse(source)
    body = tree.body
    first_use = min(
        (node.lineno, node.col_offset) for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
        and node.value.id == "os" and node.attr == "environ"
    )
    if any(
        (node.lineno, node.col_offset) < first_use and isinstance(node, ast.Import)
        and any(alias.name == "os" and alias.asname in (None, "os") for alias in node.names)
        for node in body
    ):
        return source
    prologue = []
    for index, node in enumerate(body):
        docstring = (
            index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )
        future = isinstance(node, ast.ImportFrom) and node.module == "__future__"
        if not (docstring or future):
            break
        prologue.append(node)
    first = body[len(prologue)]
    lines = source.splitlines(keepends=True)
    line = min([first.lineno, *(item.lineno for item in getattr(first, "decorator_list", []))])
    if prologue and prologue[-1].end_lineno == line:
        row = lines[line - 1].encode()
        end = prologue[-1].end_col_offset
        lines[line - 1] = (row[:end] + b"; import os" + row[end:]).decode()
    else:
        newline = "\r\n" if "\r\n" in source else "\n"
        lines.insert(line - 1, "import os" + newline)
    return "".join(lines)


def _append_lines(source: str, lines: list[str]) -> str:
    if not lines:
        return source
    newline = "\r\n" if "\r\n" in source else "\n"
    separator = newline if source and not source.endswith("\n") else ""
    return source + separator + newline.join(lines) + newline


def _edit(root: Path, path: Path, transforms: dict[str, Change]) -> Change:
    key = path.relative_to(root).as_posix()
    if key not in transforms:
        if path.is_symlink():
            raise OSError("Refusing to edit through a symlink")
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
        source = read_source(path) if mode is not None else None
        if mode is not None and source is None:
            raise OSError("Expected a UTF-8 text file")
        transforms[key] = Change(path, source, source, mode, mode if mode is not None else 0o644)
    return transforms[key]


def plan(root: Path, findings: list[Finding]) -> list[Change]:
    root = Path(root).resolve()
    changes: dict[str, Change] = {}
    if not findings:
        return []
    root_ignore = root / ".gitignore"
    ignore_paths = {root_ignore: ".env.op" not in _ignored_envs(root, [".env.op"])}
    for finding in findings:
        if finding.kind != "Unignored dotenv file":
            continue
        directory = (root / finding.file).parent
        while directory != root and not (directory / ".gitignore").exists():
            directory = directory.parent
        ignore_paths[directory / ".gitignore"] = True
    for path, override in sorted(ignore_paths.items()):
        change = _edit(root, path, changes)
        source = change.before or ""
        rules = set(source.splitlines())
        change.after = _append_lines(source, [
            rule for rule in IGNORE_RULES if rule not in rules or override
        ])

    by_file = defaultdict(list)
    for finding in findings:
        path = root / finding.file
        if finding.kind == "World-writable file":
            change = _edit(root, path, changes)
            change.mode_after = 0o755 if change.mode_before & 0o111 else 0o644
        if finding.raw_value and (path.suffix == ".py" or is_env(path)):
            by_file[finding.file].append(finding)

    if by_file:
        references = _edit(root, root / ".env.op", changes)
        existing = references.before or ""
        names = set(REFERENCE_NAME.findall(existing))
        assigned = {}
        new_refs = []
        for filename in sorted(by_file, key=lambda file: (not is_env(Path(file)), file)):
            path = root / filename
            dotenv = is_env(path)
            change = _edit(root, path, changes)
            source = change.before
            if not dotenv:
                try:
                    spans = {(start, end) for _, _, _, start, end in _python_literals(source)}
                except (SyntaxError, ValueError):
                    continue
            updated = display = source
            file_assigned = {}
            file_names = set()
            for finding in sorted(by_file[filename], key=lambda item: item.start, reverse=True):
                start, end = finding.start, finding.end
                if not dotenv and (start, end) not in spans:
                    continue
                identity = (finding.name, finding.raw_value)
                if identity not in assigned and identity not in file_assigned:
                    name = finding.name
                    suffix = 2
                    while name in names or name in file_names:
                        name = f"{finding.name}_{suffix}"
                        suffix += 1
                    file_assigned[identity] = name
                    file_names.add(name)
                if dotenv:
                    if source[end:end + 2] == "\r\n":
                        end += 2
                    elif source[end:end + 1] == "\n":
                        end += 1
                    replacement = ""
                    masked = f"{finding.name}={finding.masked()}" + source[finding.end:end]
                else:
                    name = assigned.get(identity) or file_assigned[identity]
                    replacement = f'os.environ["{name}"]'
                    masked = repr(finding.masked())
                updated = updated[:start] + replacement + updated[end:]
                display = display[:start] + masked + display[end:]
            if updated != source:
                try:
                    change.after = updated if dotenv else _add_os_import(updated)
                except SyntaxError:
                    continue
                change.redacted_before = display
                assigned.update(file_assigned)
                names.update(file_names)
                new_refs.extend(f"{name}=op://{VAULT}/{name}/credential" for name in file_assigned.values())
        if new_refs:
            references.after = _append_lines(existing, new_refs)
            references.mode_after = 0o600

    # Establish ignore rules and references before removing source credentials.
    priority = {".gitignore": 0, ".env.op": 1}
    return [
        change for change in sorted(changes.values(), key=lambda item: (
            priority.get(item.path.name, 2), item.path
        ))
        if change.before != change.after or change.mode_before != change.mode_after
        if change.after is not None or change.mode_before is not None
    ]


def render_diff(root: Path, changes: list[Change], findings: list[Finding]) -> str:
    root = Path(root).resolve()
    diff = []
    for change in changes:
        name = change.path.relative_to(root).as_posix()
        if change.before != change.after:
            before = (change.redacted_before if change.redacted_before is not None else change.before) or ""
            diff.extend(difflib.unified_diff(
                before.splitlines(), (change.after or "").splitlines(),
                "/dev/null" if change.before is None else f"a/{name}", f"b/{name}",
                n=0, lineterm="",
            ))
        if change.mode_before is not None and change.mode_before != change.mode_after:
            diff.append(f"chmod {change.mode_before:04o} → {change.mode_after:04o}  {name}")
    return without_secrets("\n".join(diff), findings)
