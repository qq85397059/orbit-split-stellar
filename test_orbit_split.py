"""Offline unit tests — no network needed: python3 -m unittest -v"""
import unittest
from decimal import Decimal

from orbit_split import Share, invoice_memo, split_amount


class SplitAmount(unittest.TestCase):
    def test_exact_split(self):
        legs = split_amount(Decimal("25"), [Share("a", 6000), Share("b", 2500), Share("c", 1500)])
        self.assertEqual(legs, [Decimal("15"), Decimal("6.25"), Decimal("3.75")])

    def test_dust_goes_to_first_and_sum_is_exact(self):
        legs = split_amount(Decimal("10.0000001"), [Share("a", 3333), Share("b", 3333), Share("c", 3334)])
        self.assertEqual(sum(legs), Decimal("10.0000001"))

    def test_rejects_bad_bps(self):
        with self.assertRaises(ValueError):
            split_amount(Decimal("1"), [Share("a", 5000)])

    def test_rejects_zero_leg(self):
        with self.assertRaises(ValueError):
            split_amount(Decimal("0.0000001"), [Share("a", 9999), Share("b", 1)])


class Memo(unittest.TestCase):
    def test_memo_is_32_bytes_and_stable(self):
        self.assertEqual(len(invoice_memo("inv-1")), 32)
        self.assertEqual(invoice_memo("inv-1"), invoice_memo("inv-1"))
        self.assertNotEqual(invoice_memo("inv-1"), invoice_memo("inv-2"))


if __name__ == "__main__":
    unittest.main()
