# Gift Whisperer

**One agent. One job.** Shop a multi-person holiday list under one total budget — and ask before buying anything over **$50**. Secrets stay in 1Password; the agent only ever sees variable *names*.

Isolated under `gift-whisperer/` so it does not touch other agents in this repo.

## Quick start (offline rehearsal — no `op` / xAI required)

```bash
cd gift-whisperer
pip install -r requirements.txt
python gift_whisperer.py --mock --yes \
  "cozy jacket for Sam; sparkly ring for Alex; backpack for Jordan; under \$100"
```

`--mock` uses a deterministic planner + published Fake Store test placeholders.  
`--yes` auto-confirms over-$50 buys (use interactive mode without `--yes` to show the confirm gate live).

## Live demo (1Password Environments)

1. Import the starter `santa-elf` Environment (see `../starter-kit/starter-project.md`).
2. Paste your real `XAI_API_KEY` in 1Password (never in the repo).
3. Run:

```bash
cd gift-whisperer
pip install -r requirements.txt
op run --environment <environmentID> -- python gift_whisperer.py \
  "cozy jacket for Sam; sparkly ring for Alex; under \$100"
```

Optional flags:

| Flag | Meaning |
| --- | --- |
| `--mock` | Offline planner; no xAI |
| `--yes` | Auto-confirm buys over $50 |
| `--budget 120` | Override parsed budget |
| `--live-catalog` | Prefer Fake Store HTTP API (falls back to embedded catalog) |

## Demo script (60–90 seconds)

1. **Wish + budget:** “Sam wants a jacket, Alex something sparkly — whole list under $100.”
2. **Secrets beat:** “Running via `op run`. The agent only knows env *names* — card and address never go to Grok.”
3. **Search / pick:** Show progress lines as it searches under the *remaining* budget per person.
4. **Confirm gate:** If a pick is over $50, the elf pauses for a yes/no (drop `--yes` for this beat).
5. **Order summary:** Masked card (`ending 4242`), ship name only, “Test order. No charge.”
6. **Close:** “One agent kept Santa’s whole list inside budget without ever seeing the card.”

Suggested spoken wish:

> Gift Whisperer, shop a cozy jacket for Sam and something sparkly for Alex — total under one hundred dollars.

## Tests

```bash
cd gift-whisperer
python -m unittest discover -s tests -v
```

## Env var names (values from 1Password only)

`XAI_API_KEY` · `FAKESTORE_USERNAME` · `FAKESTORE_PASSWORD` · `CARD_NUMBER` · `CARD_EXPIRY` · `CARD_CVV` · `SHIP_NAME` · `SHIP_ADDRESS`

## What’s intentionally out of scope

- UI / web app
- Multi-agent orchestration
- New shop APIs (Fake Store + embedded fallback only)
- Rewriting other agents in this monorepo
