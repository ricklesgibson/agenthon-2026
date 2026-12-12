# Live demo runbook — The Gift Whisperer

Santa's Agenthon. One agent. One job. Track: **The Gift Whisperer**.

Repo: [ricklesgibson/agenthon-2026](https://github.com/ricklesgibson/agenthon-2026)

Replace `<environmentID>` with the id from the `santa-elf` Environment (1Password → Manage environment → Copy environment ID). Setup steps live in `docs/1password-setup.md`. Commands below use `python` (3.9+). If that name is missing on your PATH, `python3` takes the same flags.

---

## 1. One-liner

The Gift Whisperer hears one Christmas wish, finds the best-rated gift within budget in the Fake Store, and buys it — while neither the coding agent nor Grok ever sees a password, card number, or address.

---

## 2. Pre-demo checklist (2 min before)

- [ ] 1Password CLI is 2.41.0 or later (`op --version`).
- [ ] The `santa-elf` Environment is filled. Variable names only in this repo. Values stay in 1Password. See `docs/1password-setup.md`.
- [ ] Environment ID is copied and ready to paste over `<environmentID>`.
- [ ] `pip install -r requirements.txt` finished (`openai`, `requests`).
- [ ] `bash scripts/verify_no_secrets.sh` is clean.
- [ ] You are signed into 1Password, so the first `op run` prompt is one tap.
- [ ] Terminal font is large enough for the room.
- [ ] Offline fallback has been rehearsed once (section 5).
- [ ] Ugly holiday sweater is on.

---

## 3. Two-minute live demo script

Approve the 1Password prompt on the first `op run`. Every later command in the same session can reuse that approval.

### 0:00–0:20 — Hook

Say:

> This is The Gift Whisperer. One agent, one job: hear a single Christmas wish and buy one present inside the budget. Secrets stay in a 1Password Environment. They exist only for this process. Grok shops. Grok never sees a password, a card, or an address.

### 0:20–0:50 — Default wish

Say: "A normal wish, with a budget in the sentence."

```bash
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60"
```

Point at the receipt:

- The gift is a jacket and the total is **≤ $60**.
- `Paid with` shows the **last 4 digits only**.
- `Shipping to` shows the recipient name. The street address stays in 1Password.
- `Why` is one sentence from Grok.

Receipt shape (title and price vary; the price stays inside the budget):

```text
🎁 Ho ho ho! Your present is on its way:
Order ID: 11
Gift: <title>
Total: $39.99
Why: <one-sentence reason from Grok>
Paid with: test card ending 4242
Shipping to: <SHIP_NAME>, at the address saved in 1Password
Status: Test order. No charge, nothing ships.
```

In the public Fake Store catalog the highest-rated jacket at or under $60 is Mens Cotton Jacket at $55.99 (rating 4.7). Grok may pick another in-budget jacket. The total on screen stays ≤ $60 either way.

### 0:50–1:20 — Tight-budget edge case

Say: "Same elf. A budget no laptop can meet. The cap is in the code, so the model cannot talk its way past it."

```bash
op run --environment <environmentID> -- python elf_agent.py "A laptop for my nephew, under $5"
```

Point at the result:

- A short, friendly **no-gift-fits** line. No order receipt.
- The public 20-product catalog has nothing at or under $5 (cheapest item is $7.95) and no laptop.
- Search drops every over-budget candidate before Grok chooses.
- If Grok still asks to buy a drive or a monitor, `buy_present` re-checks the price and refuses. No cart is posted.

### 1:20–1:45 — Security proof

Say: "Take 1Password away and the elf stops. Then the repo scan."

```bash
python elf_agent.py "test"
bash scripts/verify_no_secrets.sh
```

Expect the first command to print this to stderr and exit **2** (names only, no values):

```text
Missing <NAMES>. Run the elf with op run --environment <environmentID>.
```

Expect `scripts/verify_no_secrets.sh` to pass with no matches. Say: "Nothing hardcoded. The scan agrees."

### 1:45–2:00 — Close

Say:

> One agent. One job. The right gift, inside the budget, and the password, the card, and the address stayed in 1Password. That is how this elf saves the Holidays.

### If venue Wi-Fi drops

Switch straight to the offline command. Same wish, bundled catalog, no network:

```bash
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60" --offline
```

Say: "Local catalog, same budget rules. Order ID is OFFLINE."

### Command card

```bash
# Happy path
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60"

# Tight budget (must not order)
op run --environment <environmentID> -- python elf_agent.py "A laptop for my nephew, under $5"

# Wi-Fi down: bundled catalog, no network, no Grok call
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60" --offline

# Store login misbehaving: search and receipt, no checkout
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60" --dry-run

# Proof the elf refuses to run without 1Password (exit 2)
python elf_agent.py "test"

# Repo secret scan
bash scripts/verify_no_secrets.sh
```

---

## 4. Sample wishes

Budget phrases the code understands: `under $60`, `below 20`, `less than $15`, `max $30`, `budget of 25`, `up to $40`. No phrase means the default cap of **$100**. The cap is applied in code: search filters over-budget products, and `buy_present` checks the price again before checkout.

### Wish 1 — cozy jacket

```bash
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60"
```

- **Expect:** a jacket at **≤ $60**, then a normal receipt (`Order ID` from Fake Store, usually 11; status `Test order. No charge, nothing ships.`).
- **Catalog anchor:** Mens Cotton Jacket, $55.99, rating 4.7, is the top-rated in-budget jacket. Rain jacket at $39.99 is also legal. The receipt total must be ≤ $60.

### Wish 2 — something sparkly

```bash
op run --environment <environmentID> -- python elf_agent.py "Something sparkly for my mom, under $20"
```

- **Expect:** jewelery at **≤ $20**.
- **In budget:** White Gold Plated Princess at $9.99 (best-rated of the two) and Pierced Owl earrings at $10.99.
- **Blocked by code:** Solid Gold Petite Micropave at $168 and the John Hardy bracelet at $695. They must not be ordered.

### Wish 3 — student backpack (backup)

```bash
op run --environment <environmentID> -- python elf_agent.py "A backpack for a student, best rated"
```

- **Expect:** no budget phrase, so the **$100 default** applies.
- The only backpack in the catalog is the Fjallraven Foldsack at **$109.95**, which is over that cap.
- The elf must not order it. You get a friendly no-gift-fits line, or an in-budget item only if the search words hit something that is actually ≤ $100. There is no second backpack.
- Say, if you use this one: "No budget in the wish, so the code applies $100. The pack is $109.95, so the guardrail blocks it."

### Tight-budget edge case — laptop under $5

```bash
op run --environment <environmentID> -- python elf_agent.py "A laptop for my nephew, under $5"
```

- **Expect:** friendly no-gift-fits message. No `Order ID`. No charge line. No cart.
- **Why it is airtight:** the cheapest public catalog price is $7.95. Nothing is ≤ $5. Electronics in the shop (drives, SSDs, monitors) are all far above $5, and there is no laptop.
- **Code path:** candidates over $5 never reach the model as buyable options. `buy_present` re-checks the live price and refuses an over-budget product id, so a bad tool call still cannot check out.

Use wish 1 on stage. Use the edge case second. Keep wish 2 in your pocket if a judge asks for another buy. Wish 3 is the default-budget story.

---

## 5. Fallback plan

Both flags still go through `op run`. `--offline` still requires the store, card, and shipping variables so a run with those names missing fails the same way. It does **not** require `XAI_API_KEY`.

### Venue Wi-Fi drops — `--offline`

No network at all. The elf reads the bundled public catalog `tests/fixtures/products.json` (20 Fake Store products) and a rule-based picker. Grok is not called. Checkout is simulated locally.

```bash
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60" --offline
```

- **Expect:** `Order ID: OFFLINE`, a jacket at ≤ $60, last 4 only, ship-to name only.
- The $5 laptop wish offline must still refuse. Same budget code, local catalog.

### Store login or cart POST misbehaves — `--dry-run`

Search, pick, and print a receipt. No `POST /auth/login`. No `POST /carts`.

```bash
op run --environment <environmentID> -- python elf_agent.py "A cozy jacket for my brother, under $60" --dry-run
```

- **Expect:** `Order ID: DRY-RUN` and `Status: Dry run. Nothing ordered.`

### What to say while you switch

> Same wish, same budget guardrails. This path skips the network and still cannot see the card.

---

## 6. Talking points

### What worked

- **Zero hardcoded secrets.** The elf reads `os.environ` only. The repo has no `.env`. Values are never printed, logged, or written to a file.
- **1Password Environments injection.** `op run --environment <environmentID>` hands `XAI_API_KEY`, `FAKESTORE_USERNAME`, `FAKESTORE_PASSWORD`, `CARD_NUMBER`, `CARD_EXPIRY`, `CARD_CVV`, `SHIP_NAME`, and `SHIP_ADDRESS` to that one process. The coding agent writes variable names. It never receives the values.
- **Grok tool-calling.** OpenAI SDK, `base_url` `https://api.x.ai/v1`, model `grok-4.7`. Tools are `search_gifts` and `buy_present`. Tool results that go back to Grok may include only the last 4 digits of the card and `SHIP_NAME`.
- **Deterministic guardrails.** Budget parsing and the price ceiling live in code. Over-budget rows are filtered in `search_gifts`. `buy_present` checks the price again and refuses. The prompt does not get a vote.

### What surprised us

Fill this in before you walk up. Two lines is enough:

- One thing that broke, and how the guardrail caught it:
- One thing Grok did that we did not script:

### How it saves the Holidays

The right gift, the right budget, and zero exposed secrets. One wish in, one in-budget present out, and the card never leaves 1Password.

---

## 7. Submission checklist

Ugly Holiday Sweater Contest plus the Gift Whisperer hand-off.

- [ ] Submission link is this repo: `https://github.com/ricklesgibson/agenthon-2026`
- [ ] Track is named in the submission and on stage: **The Gift Whisperer**
- [ ] Repo is clean: no `.env`, no secret files, no scratch tokens, no local machine paths
- [ ] `bash scripts/verify_no_secrets.sh` passes on the commit you submit
- [ ] Live demo dry-run is done: wish 1 receipt, under-$5 refusal, and one `--offline` run
- [ ] `--dry-run` rehearsed in case Fake Store login fails at the venue
- [ ] Security proof rehearsed: `python elf_agent.py "test"` exits 2 with names only
- [ ] On-stage script is the two-minute version in section 3, with the offline command in reach
- [ ] Ugly Holiday Sweater Contest: wear the sweater to the finale
- [ ] Finalist demo uses this same script and the same fallbacks
- [ ] Any Santa's Gift Ledger or submission step the organizers announce at the venue is done (ledger posting is optional and stays out of the elf's v1 path unless they ask)
