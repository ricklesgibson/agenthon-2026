"""Canonical, deliberately synthetic workshop files."""

from pathlib import Path

DEMO_ROOT = Path(__file__).resolve().parents[1] / "demo_workshop"

FILES = {
    "app.py": '''"""Build a gift manifest using the workshop's test service."""

api_key = "xai-DEMO-FAKE-NOT-REAL-N7qX3vM9cK2p"
''',
    "config.py": '''"""Fake Store test account and sleigh inventory settings."""

username = "johnd"
password = "m38rmF$"
inventory_key = "FAKE_AWS_KEY_DEMO_Q8aR4wH6t"
''',
    "payments.py": '''"""Gift checkout sandbox fixtures."""

stripe_token = "sk_test_DEMO_FAKE_P3uH5sW8dJ6k"
test_card = "4242 4242 4242 4242"
''',
    ".env": '''WORKSHOP_TOKEN=DEMO-FAKE-ENV-Z5rY8nF3q
SLEIGH_API_KEY=xai-DEMO-FAKE-NOT-REAL-C4sP9kL2bT5v
''',
    ".gitignore": "__pycache__/\n",
    "sleigh_deploy.sh": "#!/bin/sh\nprintf '%s\\n' 'Sleigh ready for the test runway.'\n",
    "README.md": "# North Pole Sleigh & Gift Backend\n",
}


def reset_demo(root: Path = DEMO_ROOT) -> None:
    if root.is_symlink():
        raise OSError("Demo directory is a symlink")
    root.mkdir(parents=True, exist_ok=True)
    for generated in (".env.op", "nice_list_certificate.json"):
        (root / generated).unlink(missing_ok=True)
    for name, content in FILES.items():
        path = root / name
        if path.is_symlink():
            path.unlink()
        path.write_text(content, encoding="utf-8")
        path.chmod(0o777 if name == "sleigh_deploy.sh" else 0o644)
