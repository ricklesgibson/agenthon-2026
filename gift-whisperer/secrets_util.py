"""Load Agenthon secrets from environment variable *names* only. Never print values."""

from __future__ import annotations

import os
import sys

NEEDED = [
    "XAI_API_KEY",
    "FAKESTORE_USERNAME",
    "FAKESTORE_PASSWORD",
    "CARD_NUMBER",
    "CARD_EXPIRY",
    "CARD_CVV",
    "SHIP_NAME",
    "SHIP_ADDRESS",
]

# Published Fake Store / starter-kit test placeholders for --mock demos only.
# These are the same public sample values from the Agenthon starter doc — not real secrets.
MOCK_SECRETS = {
    "XAI_API_KEY": "mock-xai-key-not-used-in-mock-mode",
    "FAKESTORE_USERNAME": "johnd",
    "FAKESTORE_PASSWORD": "m38rmF$",
    "CARD_NUMBER": "4242 4242 4242 4242",
    "CARD_EXPIRY": "12/34",
    "CARD_CVV": "123",
    "SHIP_NAME": "Kris Kringle",
    "SHIP_ADDRESS": "123 Elf Lane, Testville, CA 99999",
}


def load_secrets(*, mock: bool = False) -> dict[str, str]:
    """Read secrets from the environment 1Password injects. Nothing touches disk."""
    if mock:
        merged = dict(MOCK_SECRETS)
        for name in NEEDED:
            if os.environ.get(name):
                merged[name] = os.environ[name]
        return merged

    missing = [name for name in NEEDED if not os.environ.get(name)]
    if missing:
        sys.exit(
            "Missing "
            + ", ".join(missing)
            + ". Run with: op run --environment <environmentID> -- python gift_whisperer.py \"<wish>\"\n"
            "Or rehearse offline: python gift_whisperer.py --mock \"<wish>\""
        )
    return {name: os.environ[name] for name in NEEDED}


def card_last4(card_number: str) -> str:
    digits = "".join(c for c in card_number if c.isdigit())
    return digits[-4:] if digits else "????"


def count_leaks(text: str, secrets: dict[str, str]) -> int:
    """How many secret values appear in text. Should always be 0.
    Very short values like the CVV are skipped, since they match by accident.
    """
    return sum(
        1
        for name, value in secrets.items()
        if name != "SHIP_NAME" and len(value) >= 5 and value in text
    )
