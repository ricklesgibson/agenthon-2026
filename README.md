# Santa’s Security Elf — The Naughty List Auditor

Santa’s workshop has test credentials in source files, an exposed dotenv file, and a deploy script anyone can edit. The Security Elf spots each finding, ranks it by Coal Severity, and lets Grok roast the workshop using only redacted evidence. Run the fixes to move credential lookups to 1Password references and see the workshop earn its Nice List certificate.

## Quickstart

Requires Python 3.10+, Git, and, for live Grok, the 1Password CLI with a service account that can read the `agenthon-2026` vault.

```sh
python3 -m pip install rich openai
```

Create an item named `xai-api-key` with a `credential` field in that vault. Copy `.env.op.example` to `.env.op` if you do not already have one. Once your 1Password CLI is authenticated, run:

```sh
op run --env-file=.env.op -- python3 elf_auditor.py --demo
```

The demo resets the workshop, audits it, applies the fixes, and rescans it. The bundled credentials are synthetic. Run offline or restore the planted files with:

```sh
python3 elf_auditor.py --demo --no-ai
python3 elf_auditor.py --reset-demo
```

Audit your own repository in dry-run mode, then apply changes when ready. Add `--json` for the machine-readable report.

```sh
python3 elf_auditor.py /path/to/repo --no-ai
python3 elf_auditor.py /path/to/repo --fix --no-ai --json
```

The auditor’s generated `.env.op` entries contain only `op://` references. Before fixing real credentials, save their values in the corresponding 1Password items or rotate them into new items. The auditor writes the references and source lookups locally. It automatically rewrites Python string literals and dotenv entries, hardens ignore rules, and removes world-write access. Findings in other source formats stay on the report for manual remediation.

## 1Password and Grok Bot architecture

```text
1Password vault + service account
        |
        | op run reads .env.op and injects credentials
        v
Local auditor <--- scanner <--- workshop files
        |
        +--- local findings ---> remediator ---> source and op:// references
        |
        +--- redacted findings ---> leak guard ---> xAI Grok
        |                 authentication uses the injected xAI key
        |                                           |
        +<---------------- holiday roasts and advice-+
        |
        +--- dashboard and SHA-256 Nice List certificate

Grok Bot supports planning, implementation, and verification.
xAI Grok supplies the live roasts. The offline run uses local roasts.
```

The request guard checks the full request body against all detected values and their eight-character substrings before sending. The counter measures secrets in the AI payload. The certificate records the before and after scores, remaining findings, and SHA-256 of the redacted findings. To reproduce the hash, serialize `redacted_findings` with Python’s `json.dumps` using `sort_keys=True`, `ensure_ascii=False`, and `separators=(",", ":")`, then hash the UTF-8 bytes.

## Judge rubric

| Category | What to look for |
| --- | --- |
| 1Password + Grok Bot | `op run` injects credentials from the vault. Grok Bot supports the build workflow, and xAI Grok receives guarded redacted findings for its roasts. |
| Technical execution | Modular Python CLI, fail-closed request guard, redacted dry-run diff, idempotent fixes, and offline pytest coverage. |
| Creativity | Santa’s Naughty List, five levels of Coal Severity, holiday roasts, and a Nice List certificate. |
| Usefulness | Audit an arbitrary local repository for hardcoded credentials, unignored dotenv files, and world-writable files. |
| Wow factor | One command shows the before-and-after score, a live zero-exposure counter, and the verifiable audit digest. |

## Tests

```sh
python3 -m pip install pytest
python3 -m pytest -q
```
