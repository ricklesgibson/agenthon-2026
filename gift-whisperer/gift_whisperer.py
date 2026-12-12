#!/usr/bin/env python3
"""Gift Whisperer — multi-person gifts under one budget, confirm before buys over $50.

Isolated Agenthon demo agent. Secrets come from env var *names* only
(1Password Environments via `op run`). Never hardcode, print, or send secret
values to the model.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable

import requests

from catalog import STORE, fetch_products, get_product, search_gifts
from secrets_util import card_last4, count_leaks, load_secrets

CONFIRM_THRESHOLD = 50.0
DEFAULT_BUDGET = 100.0

ELF_RULES = (
    "You are the Gift Whisperer for Santa's workshop. "
    "Shop for EVERY person named in the wish, staying under the TOTAL budget. "
    "Workflow: (1) call set_budget with the total USD budget if the wish states one, "
    "(2) for each recipient call search_gifts with keywords and max_price <= remaining_budget, "
    "(3) call buy_present once per recipient with product_id, recipient, elf_name, and reason, "
    "(4) call finish_shopping when everyone is covered or the budget is too tight. "
    "Prefer well-rated fits. If search returns nothing, try simpler keywords. "
    "You never see or ask for passwords, card numbers, or addresses. "
    "Buys over $50 require human confirmation — the tool handles that; if a buy is declined, pick another gift."
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "set_budget",
            "description": "Set or update the total shopping budget in USD for this whole list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "total_budget": {"type": "number", "description": "Total USD budget for all gifts"},
                },
                "required": ["total_budget"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_gifts",
            "description": "Search the gift catalog. Returns up to 5 matches under max_price, best rated first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "keywords": {
                        "type": "string",
                        "description": "Words like jacket, ring, monitor, backpack, shirt",
                    },
                    "max_price": {"type": "number", "description": "Per-gift max USD (use remaining budget)"},
                },
                "required": ["keywords"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buy_present",
            "description": (
                "Buy one product for one recipient. Payment/shipping stay in 1Password. "
                f"Items over ${CONFIRM_THRESHOLD:.0f} ask the human for OK first."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {"type": "integer"},
                    "recipient": {"type": "string", "description": "Who this gift is for"},
                    "elf_name": {"type": "string", "description": "A fun, made-up elf name for yourself"},
                    "reason": {"type": "string", "description": "One cheerful sentence on why this gift fits"},
                },
                "required": ["product_id", "recipient", "elf_name", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish_shopping",
            "description": "End the shopping run and summarize orders, spend, and remaining budget.",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string", "description": "Short cheerful wrap-up for Santa"},
                },
                "required": ["summary"],
            },
        },
    },
]


@dataclass
class Order:
    recipient: str
    product_id: int
    gift: str
    price: float
    order_id: Any
    elf_name: str
    reason: str


@dataclass
class ShopState:
    total_budget: float = DEFAULT_BUDGET
    spent: float = 0.0
    orders: list[Order] = field(default_factory=list)
    products: list[dict[str, Any]] = field(default_factory=list)
    catalog_source: str = "fallback"
    mock: bool = False
    auto_confirm: bool = False
    confirm_fn: Callable[[str], bool] | None = None

    @property
    def remaining(self) -> float:
        return round(self.total_budget - self.spent, 2)


def parse_budget(wish: str, default: float = DEFAULT_BUDGET) -> float:
    match = re.search(r"\$\s*(\d+(?:\.\d+)?)", wish)
    if match:
        return float(match.group(1))
    match = re.search(r"(?:under|budget(?:\s+of)?|total)\s+(\d+(?:\.\d+)?)", wish, re.I)
    if match:
        return float(match.group(1))
    return default


_STOP_NAMES = frozenset(
    {"a", "an", "the", "my", "our", "something", "under", "budget", "total", "everyone"}
)


def parse_recipients(wish: str) -> list[dict[str, str]]:
    """Best-effort recipient extraction for mock / offline planning."""
    text = re.sub(r"\s+under\s+\$?\d+(?:\.\d+)?.*$", "", wish.strip(), flags=re.I)
    chunks = re.split(r"[;\n]+|\band\b", text, flags=re.I)
    recipients: list[dict[str, str]] = []
    for chunk in chunks:
        chunk = chunk.strip(" .,")
        if not chunk:
            continue
        # "Sam: cozy jacket" / "Sam - cozy jacket"
        m = re.match(
            r"([A-Za-z][A-Za-z\-']+)(?:'s)?\s*[:\-]\s*(.+)$",
            chunk,
            re.I,
        )
        if m and m.group(1).lower() not in _STOP_NAMES:
            recipients.append({"name": m.group(1).title(), "hint": m.group(2).strip()})
            continue
        # "cozy jacket for Sam" / "for Sam a cozy jacket"
        m = re.search(r"\bfor\s+(?:my\s+)?([A-Za-z][A-Za-z\-']+)\b(.*)$", chunk, re.I)
        if m and m.group(1).lower() not in _STOP_NAMES:
            name = m.group(1).title()
            tail = m.group(2).strip(" :,.-")
            # Prefer words before "for Name" as the gift hint when tail is empty.
            head = chunk[: m.start()].strip(" :,.-")
            hint = tail or head or chunk
            hint = re.sub(r"^(?:a|an|some)\s+", "", hint, flags=re.I).strip()
            recipients.append({"name": name, "hint": hint or "gift"})
            continue
    if not recipients:
        recipients.append({"name": "Someone special", "hint": text})
    return recipients


def ask_confirm(prompt: str, *, auto_confirm: bool, confirm_fn: Callable[[str], bool] | None) -> bool:
    if auto_confirm:
        print(f"✅ Auto-confirmed: {prompt}")
        return True
    if confirm_fn is not None:
        return bool(confirm_fn(prompt))
    if not sys.stdin.isatty():
        print(f"⚠️ Needs confirmation but stdin is not a TTY: {prompt}")
        print("   Re-run with --yes to auto-confirm demo buys over $50.")
        return False
    answer = input(f"🛡️  {prompt} [y/N] ").strip().lower()
    return answer in {"y", "yes"}


def buy_present(
    product_id: int,
    recipient: str,
    secrets: dict[str, str],
    state: ShopState,
    *,
    elf_name: str = "Twinkle",
    reason: str = "A thoughtful fit.",
) -> dict[str, Any]:
    """Place one order. Secrets stay here and never reach Grok."""
    try:
        gift = get_product(product_id, state.products)
    except KeyError:
        return {"ok": False, "error": f"Unknown product_id {product_id}"}

    price = float(gift["price"])
    if price > state.remaining + 1e-9:
        return {
            "ok": False,
            "error": f"${price:.2f} exceeds remaining budget ${state.remaining:.2f}",
            "remaining_budget": state.remaining,
        }

    if price > CONFIRM_THRESHOLD:
        ok = ask_confirm(
            f"Buy '{gift['title']}' for {recipient} at ${price:.2f}? (over ${CONFIRM_THRESHOLD:.0f})",
            auto_confirm=state.auto_confirm,
            confirm_fn=state.confirm_fn,
        )
        if not ok:
            return {
                "ok": False,
                "declined": True,
                "error": "Human declined this over-$50 purchase. Pick another gift.",
                "remaining_budget": state.remaining,
            }

    if state.mock or state.catalog_source == "fallback":
        order_id = 1000 + len(state.orders) + 1
        # Still "touch" the payment fields so missing env fails loudly in non-mock live paths.
        assert secrets["CARD_NUMBER"] and secrets["CARD_EXPIRY"] and secrets["CARD_CVV"]
        assert secrets["SHIP_ADDRESS"], "No shipping address found in 1Password"
    else:
        try:
            token = requests.post(
                f"{STORE}/auth/login",
                json={
                    "username": secrets["FAKESTORE_USERNAME"],
                    "password": secrets["FAKESTORE_PASSWORD"],
                },
                timeout=15,
            ).json()["token"]
            cart = requests.post(
                f"{STORE}/carts",
                headers={"Authorization": f"Bearer {token}"},
                json={"userId": 1, "products": [{"id": product_id, "quantity": 1}]},
                timeout=15,
            ).json()
            order_id = cart["id"]
        except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
            return {"ok": False, "error": f"Store checkout failed: {exc.__class__.__name__}"}

        assert secrets["CARD_NUMBER"] and secrets["CARD_EXPIRY"] and secrets["CARD_CVV"]
        assert secrets["SHIP_ADDRESS"], "No shipping address found in 1Password"

    last4 = card_last4(secrets["CARD_NUMBER"])
    state.spent = round(state.spent + price, 2)
    order = Order(
        recipient=recipient,
        product_id=product_id,
        gift=gift["title"],
        price=price,
        order_id=order_id,
        elf_name=elf_name,
        reason=reason,
    )
    state.orders.append(order)
    return {
        "ok": True,
        "order_id": order_id,
        "recipient": recipient,
        "gift": gift["title"],
        "total": f"${price:.2f}",
        "paid_with": f"test card ending {last4}",
        "ship_to": f'{secrets["SHIP_NAME"]}, at the address saved in 1Password',
        "status": "Test order. No charge, nothing ships.",
        "remaining_budget": state.remaining,
        "elf_name": elf_name,
        "reason": reason,
    }


def dispatch_tool(name: str, args: dict[str, Any], secrets: dict[str, str], state: ShopState) -> dict[str, Any]:
    if name == "set_budget":
        state.total_budget = float(args["total_budget"])
        print(f"💰 Total budget set to ${state.total_budget:.2f}")
        return {"total_budget": state.total_budget, "remaining_budget": state.remaining}

    if name == "search_gifts":
        max_price = float(args.get("max_price", state.remaining))
        max_price = min(max_price, state.remaining)
        print(f"🔎 Searching for '{args['keywords']}' under ${max_price:.2f}...")
        hits = search_gifts(args["keywords"], max_price, products=state.products)
        return {"matches": hits, "remaining_budget": state.remaining, "catalog": state.catalog_source}

    if name == "buy_present":
        print(f"🛒 Buying product {args['product_id']} for {args.get('recipient', 'someone')}...")
        return buy_present(
            int(args["product_id"]),
            str(args.get("recipient", "Someone")),
            secrets,
            state,
            elf_name=str(args.get("elf_name", "Twinkle")),
            reason=str(args.get("reason", "A thoughtful fit.")),
        )

    if name == "finish_shopping":
        return {
            "ok": True,
            "summary": args.get("summary", ""),
            "orders": [
                {
                    "recipient": o.recipient,
                    "gift": o.gift,
                    "price": o.price,
                    "order_id": o.order_id,
                }
                for o in state.orders
            ],
            "spent": state.spent,
            "remaining_budget": state.remaining,
            "total_budget": state.total_budget,
        }

    return {"ok": False, "error": f"Unknown tool {name}"}


def print_order_summary(state: ShopState, secrets: dict[str, str], wish: str) -> None:
    last4 = card_last4(secrets["CARD_NUMBER"])
    print("\n🎁 Ho ho ho! Gift Whisperer delivery report:")
    print(f"Wish: {wish}")
    print(f"Budget: ${state.total_budget:.2f} · Spent: ${state.spent:.2f} · Left: ${state.remaining:.2f}")
    if not state.orders:
        print("No gifts purchased.")
        return
    for order in state.orders:
        print(f"  • {order.recipient}: {order.gift} — ${order.price:.2f} (order {order.order_id})")
        print(f"    Why: {order.reason} — elf: {order.elf_name}")
    print(f"Paid with: test card ending {last4}")
    print(f"Shipping to: {secrets['SHIP_NAME']}, at the address saved in 1Password")
    print("Status: Test order. No charge, nothing ships.")
    print(f"Catalog source: {state.catalog_source}")


def run_mock_planner(wish: str, secrets: dict[str, str], state: ShopState) -> None:
    """Deterministic offline planner so the CLI demo works without an xAI key."""
    state.total_budget = parse_budget(wish, state.total_budget)
    recipients = parse_recipients(wish)
    print(f"🧝 Mock planner online · budget ${state.total_budget:.2f} · {len(recipients)} recipient(s)")
    per_cap = state.total_budget / max(len(recipients), 1)

    for person in recipients:
        if state.remaining <= 0:
            print(f"💸 Budget exhausted before {person['name']}.")
            break
        cap = min(per_cap, state.remaining)
        hint = person["hint"] or "gift"
        # Prefer concrete product words from the hint.
        keywords = hint
        hits = search_gifts(keywords, cap, products=state.products)
        if not hits:
            # Broaden: take first meaningful token
            token = re.findall(r"[A-Za-z]{3,}", hint)
            for word in token:
                hits = search_gifts(word, cap, products=state.products)
                if hits:
                    keywords = word
                    break
        if not hits:
            hits = search_gifts("shirt", cap, products=state.products) or search_gifts(
                "", cap, products=state.products
            )
        print(f"🔎 Searching for '{keywords}' under ${cap:.2f} for {person['name']}...")
        if not hits:
            print(f"😕 Nothing under budget for {person['name']}.")
            continue
        pick = hits[0]
        result = buy_present(
            int(pick["id"]),
            person["name"],
            secrets,
            state,
            elf_name="Mockle the Planner",
            reason=f"Best-rated match for {person['name']}'s wish about {keywords}.",
        )
        if not result.get("ok"):
            # Try next hit if declined / too expensive
            bought = False
            for alt in hits[1:]:
                result = buy_present(
                    int(alt["id"]),
                    person["name"],
                    secrets,
                    state,
                    elf_name="Mockle the Planner",
                    reason=f"Alternate pick for {person['name']}.",
                )
                if result.get("ok"):
                    bought = True
                    break
            if not bought:
                print(f"🛡️ Skipped {person['name']}: {result.get('error')}")
                continue
        print(f"✨ Wrapped for {person['name']}: {result['gift']} ({result['total']})")

    print_order_summary(state, secrets, wish)


def run_grok(wish: str, secrets: dict[str, str], state: ShopState) -> None:
    from openai import OpenAI

    state.total_budget = parse_budget(wish, state.total_budget)
    grok = OpenAI(api_key=secrets["XAI_API_KEY"], base_url="https://api.x.ai/v1")
    user_blob = (
        f"Wish list: {wish}\n"
        f"Starting total budget: ${state.total_budget:.2f}. "
        "Cover every person if possible without going over budget."
    )
    messages: list[Any] = [
        {"role": "system", "content": ELF_RULES},
        {"role": "user", "content": user_blob},
    ]

    finished = False
    for _ in range(16):
        reply = grok.chat.completions.create(model="grok-4.7", messages=messages, tools=TOOLS)
        msg = reply.choices[0].message
        if not msg.tool_calls:
            if msg.content:
                print(f"\n🎁 {msg.content}")
            finished = True
            break
        messages.append(msg)
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments or "{}")
            result = dispatch_tool(call.function.name, args, secrets, state)
            if call.function.name == "finish_shopping":
                finished = True
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result),
                }
            )
        if finished:
            break

    # Leak check on anything that went back toward the model / ledger-ish summary
    sent = json.dumps(messages, default=str)
    leaks = count_leaks(sent, secrets)
    if leaks:
        print(f"⚠️ secrets_leaked count={leaks} (should be 0)")
    else:
        print("🔒 secrets_leaked=0 (model never saw card/password/address values)")

    print_order_summary(state, secrets, wish)
    if not finished and not state.orders:
        print("The elf ran out of steps. Try a more specific wish.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Gift Whisperer — multi-person gifts under budget with confirm-over-$50.",
    )
    parser.add_argument("wish", nargs="*", help="The wish / shopping list")
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Offline demo: heuristic planner + published test secrets (no xAI / op required)",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help=f"Auto-confirm purchases over ${CONFIRM_THRESHOLD:.0f} (for non-interactive demos)",
    )
    parser.add_argument(
        "--budget",
        type=float,
        default=None,
        help="Override total budget in USD",
    )
    parser.add_argument(
        "--live-catalog",
        action="store_true",
        help="Prefer Fake Store live API (falls back to embedded catalog on failure)",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    wish = " ".join(args.wish).strip()
    if not wish:
        wish = input("What should the Gift Whisperer shop for? ").strip()
    if not wish:
        sys.exit("Please provide a wish, e.g. 'jacket for Sam and ring for Alex, under $80'")

    mock = bool(args.mock or os.environ.get("GIFT_WHISPERER_MOCK") == "1")
    auto_confirm = bool(args.yes or os.environ.get("GIFT_WHISPERER_AUTO_CONFIRM") == "1")
    secrets = load_secrets(mock=mock)

    use_live = bool(args.live_catalog) and not mock
    products, source = fetch_products(use_live=use_live)
    state = ShopState(
        total_budget=float(args.budget) if args.budget is not None else parse_budget(wish),
        products=products,
        catalog_source=source,
        mock=mock,
        auto_confirm=auto_confirm,
    )

    print("🔐 Secrets loaded from environment (1Password via op run, or --mock)...")
    print(f"📦 Catalog: {source} ({len(products)} products)")

    if mock:
        run_mock_planner(wish, secrets, state)
    else:
        # If the key looks like the mock placeholder, fall back to mock planner.
        if secrets["XAI_API_KEY"].startswith("mock-") or secrets["XAI_API_KEY"] in {
            "paste-your-key-in-1password",
            "xai-",
        }:
            print("ℹ️ XAI_API_KEY looks unavailable — using mock planner.")
            run_mock_planner(wish, secrets, state)
        else:
            try:
                run_grok(wish, secrets, state)
            except Exception as exc:  # noqa: BLE001 — demo path should still finish
                print(f"⚠️ Grok path failed ({exc.__class__.__name__}): falling back to mock planner.")
                # Reset spend for a clean mock pass
                state.spent = 0.0
                state.orders.clear()
                run_mock_planner(wish, secrets, state)


if __name__ == "__main__":
    main()
