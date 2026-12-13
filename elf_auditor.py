#!/usr/bin/env python3
"""Audit a local repository and award its Nice List certificate."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from auditor.demo_fixture import DEMO_ROOT, reset_demo
from auditor.grok_roaster import roast
from auditor.remediator import Change, plan, render_diff, without_secrets
from auditor.scanner import scan

CERTIFICATE = "nice_list_certificate.json"


def score(findings: list) -> int:
    return max(0, 100 - sum(finding.severity for finding in findings))


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_certificate(root: Path, certificate: dict, preserve: bool) -> dict:
    path = root / CERTIFICATE
    if path.is_symlink():
        raise OSError("Certificate path is a symlink")
    previous = path.read_text(encoding="utf-8") if path.exists() else None
    content = json.dumps(certificate, indent=2, ensure_ascii=False) + "\n"
    if preserve and previous:
        try:
            issued = json.loads(previous)
            digest = hashlib.sha256(canonical_json(issued["redacted_findings"]).encode("utf-8")).hexdigest()
            if issued["status"] == "Nice List" and issued["remaining_findings"] == 0 and issued["sha256"] == digest:
                return issued
        except (ValueError, KeyError, TypeError):
            pass
    if previous != content:
        mode = 0o644 if previous is None else path.stat().st_mode & 0o777
        Change(path, previous, content, None, mode).apply()
    return certificate


def audit(root: Path, fix: bool, no_ai: bool, persona: str = "santa") -> dict:
    before = scan(root)
    changes = plan(root, before)
    diff = render_diff(root, changes, before)
    jokes = roast(before, no_ai=no_ai, persona=persona)

    if fix:
        for change in changes:
            change.apply()
    remaining = scan(root) if fix and changes else before
    findings = [
        {key: without_secrets(value, before) if isinstance(value, str) else value
         for key, value in finding.redacted().items()}
        for finding in before
    ]
    certificate = {
        "status": "Nice List" if not remaining else "Naughty List",
        "sha256": hashlib.sha256(canonical_json(findings).encode("utf-8")).hexdigest(),
        "redacted_findings": findings,
        "score_before": score(before),
        "score_after": score(remaining),
        "remaining_findings": len(remaining),
        "secrets_exposed_to_ai": jokes.secrets_exposed,
    }
    issued = write_certificate(root, certificate, preserve=fix and not before)
    return {
        "findings": findings,
        "roasts": [
            {key: without_secrets(value, before) for key, value in joke.items()}
            for joke in jokes.roasts
        ],
        "roast_source": jokes.source,
        "persona": persona,
        "raw_values_blocked": sum(1 for finding in before if getattr(finding, "raw_value", "")),
        "diff": diff,
        "applied": fix,
        "secrets_exposed_to_ai": jokes.secrets_exposed,
        "score_before": certificate["score_before"],
        "score_after": certificate["score_after"],
        "remaining_findings": certificate["remaining_findings"],
        "certificate": issued,
    }


def coal_meter(findings: list, width: int = 20) -> str:
    total = sum(finding["severity"] for finding in findings)
    pct = min(100, round(100 * total / max(1, 5 * len(findings)))) if findings else 0
    filled = round(width * pct / 100)
    return f"[{'█' * filled}{'-' * (width - filled)}] {pct}% COAL"


def dashboard(report: dict) -> None:
    console = Console()
    banner = Text(f"Secrets Exposed to AI: {report['secrets_exposed_to_ai']}\n", style="bold bright_green")
    banner.append(
        f"Redaction wall: blocked {report.get('raw_values_blocked', 0)} raw secret value(s) from leaving "
        "localhost — only file/line/type/6-char prefix sent to Grok",
        style="green",
    )
    console.print(Panel(banner, title="Santa’s Security Elf", border_style="green"))
    console.print(Text("Coal Meter " + coal_meter(report["findings"]), style="bold bright_red"))
    table = Table(title="Naughty List", header_style="bold bright_red")
    for column in ("File", "Line", "Finding", "Coal Severity", "Masked Value"):
        table.add_column(column)
    for finding in report["findings"]:
        severity = finding["severity"]
        table.add_row(
            Text(finding["file"]), str(finding["line"] or "—"), Text(finding["kind"]),
            Text(f"{severity}/5", style="bright_red" if severity >= 4 else "yellow"),
            Text(finding["masked"] or "—"),
        )
    if not report["findings"]:
        table.add_row("No findings", "—", "—", "—", "—")
    console.print(table)

    roast_lines = Text()
    for finding, joke in zip(report["findings"], report["roasts"]):
        if roast_lines:
            roast_lines.append("\n\n")
        location = finding["file"] + (f":{finding['line']}" if finding["line"] else "")
        roast_lines.append(location + "\n", style="bold cyan")
        roast_lines.append(joke["roast"] + "\n")
        roast_lines.append(joke["fix"], style="green")
    console.print(Panel(
        roast_lines or Text("Nothing to roast."),
        title=f"Grok roasts ({report['roast_source']}, persona: {report.get('persona', 'santa')})", border_style="magenta",
    ))

    diff = Text()
    for row in report["diff"].splitlines():
        color = "green" if row.startswith("+") else "red" if row.startswith("-") else "cyan"
        diff.append(row + "\n", style=color)
    mode = "applied" if report["applied"] else "dry run"
    console.print(Panel(diff or Text("No edits planned."), title=f"Remediation diff ({mode})", border_style="cyan"))

    result = report["certificate"]
    certificate = Text()
    certificate.append(f"{result['status']}\n", style="bold")
    certificate.append(f"Naughty → Nice score: {report['score_before']}/100 → {report['score_after']}/100\n")
    certificate.append(f"Remaining findings: {report['remaining_findings']}\n")
    certificate.append(f"SHA-256: {result['sha256']}\n")
    certificate.append(f"Saved to {CERTIFICATE}", style="dim")
    border = "green" if result["status"] == "Nice List" else "yellow"
    console.print(Panel(certificate, title="Nice List certificate", border_style=border))
    if report["remaining_findings"] == 0:
        console.print(Panel(
            Text("★  OFFICIAL NICE LIST SEAL  ★\nVerified by Santa’s Security Elf — 0 findings remain", style="bold bright_green", justify="center"),
            border_style="bright_green",
        ))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("path", nargs="?", type=Path, help="repository directory")
    target.add_argument("--demo", action="store_true", help="reset, audit, and fix the workshop")
    target.add_argument("--reset-demo", action="store_true", help="restore the planted workshop")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fix", action="store_true", help="apply the planned remediation")
    mode.add_argument("--dry-run", action="store_true", help="preview edits (the default)")
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    parser.add_argument("--no-ai", action="store_true", help="use deterministic local roasts")
    parser.add_argument("--persona", default="santa", choices=["santa", "grumpy-santa", "gordon-ramsay", "head-elf"], help="roast voice")
    args = parser.parse_args()
    if args.demo and args.dry_run:
        parser.error("--demo always applies fixes")
    root = DEMO_ROOT if args.demo or args.reset_demo else args.path.resolve()
    if not (args.demo or args.reset_demo or root.is_dir()):
        parser.error("path must be a directory")
    try:
        if args.demo or args.reset_demo:
            reset_demo(root)
        if args.reset_demo:
            if args.json:
                print(json.dumps({"reset": True, "path": "demo_workshop"}))
            else:
                Console().print("[green]Restored the Naughty List workshop.[/green]")
            return 0
        report = audit(root, fix=args.demo or args.fix, no_ai=args.no_ai, persona=args.persona)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        message = "Audit could not finish. Check file access and confirm Git is installed."
        if args.json:
            print(json.dumps({"error": message}))
        else:
            Console(stderr=True).print(Text(message, style="bold red"))
        return 1
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        dashboard(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
