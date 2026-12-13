import hashlib
import json
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from auditor.demo_fixture import reset_demo
from auditor.grok_roaster import LeakError, assert_no_secrets, build_messages, roast
from auditor.remediator import plan, render_diff
from auditor.scanner import Finding, scan
from elf_auditor import CERTIFICATE, audit, canonical_json

CLI = Path(__file__).resolve().parents[1] / "elf_auditor.py"


@pytest.fixture
def workshop(tmp_path):
    root = tmp_path / "workshop"
    reset_demo(root)
    return root


def test_fixture_detection_and_masking(workshop):
    findings = scan(workshop)
    assert len(findings) == 9
    assert {finding.kind for finding in findings} == {
        "xAI API key", "Hardcoded password", "AWS demo key", "Stripe test key",
        "Payment card", "Demo credential", "World-writable file", "Unignored dotenv file",
    }
    for finding in findings:
        assert 1 <= finding.severity <= 5
        assert set(finding.redacted()) == {"file", "line", "kind", "severity", "masked"}
        if finding.raw_value:
            assert finding.raw_value not in repr(finding)
            assert finding.raw_value not in json.dumps(finding.redacted())
            assert finding.masked() == finding.raw_value[:6] + "…"
            assert finding.line > 0
    assert Finding("short.py", 1, "Hardcoded password", 5, raw_value="short").masked() == "…"


def test_guard_rejects_full_values_and_eight_character_substrings():
    raw = "synthetic-N5fR25X-dummy"
    for leak in (raw, raw[5:13]):
        with pytest.raises(LeakError):
            assert_no_secrets(json.dumps({"content": leak}), [raw])
    with pytest.raises(LeakError):
        assert_no_secrets(json.dumps({"content": json.dumps(["fake\nvalue"])}), ["fake\nvalue"])
    assert assert_no_secrets(json.dumps({"content": raw[:6] + "…"}), [raw]) == 0


def test_actual_grok_request_is_one_guarded_redacted_batch(workshop, monkeypatch):
    findings = scan(workshop)
    redacted = [finding.redacted() for finding in findings]
    raw_values = [finding.raw_value for finding in findings if finding.raw_value]
    calls = []

    class FakeOpenAI:
        def __init__(self, **options):
            assert options["base_url"] == "https://api.x.ai/v1"
            assert options["timeout"] == 25
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def create(self, **request):
            calls.append(request)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
                content=json.dumps({"roasts": [{"roast": "Coal.", "fix": "Vault it."}] * len(findings)})
            ))])

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    monkeypatch.setenv("XAI_API_KEY", "xai-DEMO-FAKE-NOT-REAL-A7dV4yQ2")
    result = roast(findings)
    assert len(calls) == 1
    request = calls[0]
    assert request["model"] == "grok-4.7"
    assert request["messages"] == build_messages(redacted)
    assert json.loads(request["messages"][1]["content"]) == redacted
    payload = json.dumps(request)
    assert all(raw not in payload for raw in raw_values)
    assert assert_no_secrets(payload, raw_values) == result.secrets_exposed == 0
    assert result.source == "Grok"

    poisoned = Finding("synthetic-N5fR25X-dummy.py", 1, "Hardcoded credential", 4,
                       "TOKEN", "synthetic-N5fR25X-dummy")
    assert roast([poisoned]).source == "offline"
    assert len(calls) == 1


def test_dry_run_is_redacted_and_leaves_sources_alone(workshop):
    findings = scan(workshop)
    app = workshop / "app.py"
    previous = app.read_bytes()
    diff = render_diff(workshop, plan(workshop, findings), findings)
    assert 'os.environ["API_KEY"]' in diff
    assert "chmod 0777 → 0755" in diff
    assert all(finding.raw_value not in diff for finding in findings if finding.raw_value)
    assert app.read_bytes() == previous
    assert not (workshop / ".env.op").exists()


def test_fixes_and_second_run_are_idempotent(workshop):
    first = audit(workshop, fix=True, no_ai=True)
    assert first["certificate"]["score_before"] < first["certificate"]["score_after"] == 100
    assert first["certificate"]["status"] == "Nice List"
    assert first["certificate"]["sha256"] == hashlib.sha256(
        canonical_json(first["findings"]).encode()
    ).hexdigest()
    assert (workshop / "app.py").read_text().count("import os") == 1
    assert 'os.environ["PASSWORD"]' in (workshop / "config.py").read_text()
    assert 'os.environ["TEST_CARD"]' in (workshop / "payments.py").read_text()
    assert {".env", ".env.*"} <= set((workshop / ".gitignore").read_text().splitlines())
    assert (workshop / ".env").read_text() == ""
    references = (workshop / ".env.op").read_text().splitlines()
    assert "WORKSHOP_TOKEN=op://agenthon-2026/WORKSHOP_TOKEN/credential" in references
    assert "API_KEY=op://agenthon-2026/API_KEY/credential" in references
    assert all("=op://agenthon-2026/" in row for row in references)
    assert stat.S_IMODE((workshop / "sleigh_deploy.sh").stat().st_mode) == 0o755
    assert json.loads((workshop / CERTIFICATE).read_text()) == first["certificate"]
    paths = [path for path in workshop.iterdir() if path.is_file()]
    before = {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in paths}
    second = audit(workshop, fix=True, no_ai=True)
    assert second["findings"] == []
    assert second["diff"] == ""
    assert second["score_before"] == second["score_after"] == 100
    assert second["certificate"] == first["certificate"]
    assert {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in paths} == before


def test_python_import_order_and_nested_dotenv(workshop):
    source = workshop / "future.py"
    source.write_text(
        '"""Keep this docstring."""\nfrom __future__ import annotations\n'
        'import os\npassword = "sample-password-for-testing"\n',
        encoding="utf-8",
    )
    nested = workshop / "nested"
    nested.mkdir()
    (nested / ".gitignore").write_text("!.env.local\n", encoding="utf-8")
    (nested / ".env.local").write_text('CUSTOM="sample\nmultiline\nsecret"\n', encoding="utf-8")
    non_exec = nested / "plain.txt"
    non_exec.write_text("Workshop notes\n", encoding="utf-8")
    non_exec.chmod(0o666)
    report = audit(workshop, fix=True, no_ai=True)
    assert report["certificate"]["remaining_findings"] == 0
    assert source.read_text().splitlines()[:3] == [
        '"""Keep this docstring."""', "from __future__ import annotations", "import os",
    ]
    assert source.read_text().count("import os") == 1
    assert (nested / ".env.local").read_text() == ""
    assert stat.S_IMODE(non_exec.stat().st_mode) == 0o644
    assert "multiline" not in report["diff"]


def test_cli_no_ai_json(workshop):
    result = subprocess.run(
        [sys.executable, str(CLI), str(workshop), "--no-ai", "--json"],
        check=True, text=True, capture_output=True,
    )
    report = json.loads(result.stdout)
    assert report["secrets_exposed_to_ai"] == 0
    assert report["roast_source"] == "offline"
    assert len(report["findings"]) == len(report["roasts"]) == 9
    assert not report["applied"]
    assert (workshop / CERTIFICATE).is_file()
    assert (workshop / ".env").stat().st_size > 0


def test_persona_switches_system_prompt():
    from auditor.grok_roaster import build_messages, system_prompt
    import pytest
    assert "Gordon Ramsay" in build_messages([], "gordon-ramsay")[0]["content"]
    assert "Gordon Ramsay" not in system_prompt("santa")
    with pytest.raises(ValueError):
        system_prompt("grinch")
