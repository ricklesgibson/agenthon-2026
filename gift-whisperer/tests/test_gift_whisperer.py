"""Unit tests for Gift Whisperer — no live network or real 1Password secrets required."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog import FALLBACK_PRODUCTS, search_gifts  # noqa: E402
from gift_whisperer import (  # noqa: E402
    CONFIRM_THRESHOLD,
    ShopState,
    buy_present,
    parse_budget,
    parse_recipients,
)
from secrets_util import MOCK_SECRETS, card_last4, count_leaks, load_secrets  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_parse_budget_dollar(self) -> None:
        self.assertEqual(parse_budget("gifts for everyone under $120"), 120.0)

    def test_parse_recipients_multi(self) -> None:
        wish = "jacket for Sam; sparkly ring for Alex; under $90"
        people = parse_recipients(wish)
        names = {p["name"] for p in people}
        self.assertIn("Sam", names)
        self.assertIn("Alex", names)


class CatalogTests(unittest.TestCase):
    def test_search_respects_budget(self) -> None:
        hits = search_gifts("jacket", max_price=40, products=FALLBACK_PRODUCTS)
        self.assertTrue(hits)
        self.assertTrue(all(h["price"] <= 40 for h in hits))

    def test_search_ranks_by_rating(self) -> None:
        hits = search_gifts("ssd", max_price=200, products=FALLBACK_PRODUCTS)
        self.assertTrue(hits)
        ratings = [h["rating"] for h in hits]
        self.assertEqual(ratings, sorted(ratings, reverse=True))


class SecretsTests(unittest.TestCase):
    def test_load_secrets_mock(self) -> None:
        secrets = load_secrets(mock=True)
        self.assertEqual(set(secrets), set(MOCK_SECRETS))

    def test_missing_secrets_exits(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit):
                load_secrets(mock=False)

    def test_count_leaks_and_last4(self) -> None:
        secrets = dict(MOCK_SECRETS)
        self.assertEqual(card_last4(secrets["CARD_NUMBER"]), "4242")
        clean = "order ok card ending 4242 ship Kris Kringle"
        self.assertEqual(count_leaks(clean, secrets), 0)
        dirty = f"leaked {secrets['CARD_NUMBER']}"
        self.assertGreaterEqual(count_leaks(dirty, secrets), 1)


class BuyConfirmTests(unittest.TestCase):
    def setUp(self) -> None:
        self.secrets = dict(MOCK_SECRETS)
        self.state = ShopState(
            total_budget=200.0,
            products=list(FALLBACK_PRODUCTS),
            catalog_source="fallback",
            mock=True,
            auto_confirm=False,
        )

    def test_under_threshold_no_confirm(self) -> None:
        # product 17 rain jacket ~39.99
        result = buy_present(17, "Sam", self.secrets, self.state, reason="cozy")
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(self.state.spent, 39.99)

    def test_over_threshold_declined(self) -> None:
        self.state.confirm_fn = lambda _prompt: False
        # product 3 mens cotton jacket 55.99
        result = buy_present(3, "Sam", self.secrets, self.state)
        self.assertFalse(result["ok"])
        self.assertTrue(result.get("declined"))
        self.assertEqual(self.state.spent, 0.0)

    def test_over_threshold_accepted_tracks_budget(self) -> None:
        self.state.confirm_fn = lambda _prompt: True
        result = buy_present(3, "Sam", self.secrets, self.state)
        self.assertTrue(result["ok"])
        self.assertGreater(float(result["total"].lstrip("$")), CONFIRM_THRESHOLD)
        self.assertAlmostEqual(self.state.remaining, 200.0 - 55.99)

    def test_rejects_over_remaining_budget(self) -> None:
        self.state.total_budget = 30.0
        result = buy_present(17, "Sam", self.secrets, self.state)
        self.assertFalse(result["ok"])
        self.assertIn("exceeds remaining budget", result["error"])


class CliSmokeTests(unittest.TestCase):
    def test_mock_cli_multi_person(self) -> None:
        cmd = [
            sys.executable,
            str(ROOT / "gift_whisperer.py"),
            "--mock",
            "--yes",
            "--budget",
            "100",
            "cozy jacket for Sam; sparkly ring for Alex; under $100",
        ]
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        out = proc.stdout
        self.assertIn("Gift Whisperer delivery report", out)
        self.assertIn("Sam", out)
        self.assertIn("Alex", out)
        self.assertIn("test card ending 4242", out)
        self.assertIn("address saved in 1Password", out)
        # Full card / password must not appear in stdout
        self.assertNotIn("4242 4242 4242 4242", out)
        self.assertNotIn("m38rmF$", out)


if __name__ == "__main__":
    unittest.main()
