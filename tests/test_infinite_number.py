"""Comprehensive unit & outlier tests for .github/scripts/infinite_number.py."""

import sys
import unittest
from decimal import Decimal, localcontext
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import infinite_number as inf


class TestChuchoagaranCanonicalParity(unittest.TestCase):
    def test_canonical_formatter_vectors_match_chuchoagaran(self):
        """Reference examples from the original upstream formatter used by the profile."""
        vectors = [
            (1, 3, "1 Thousand"),
            (1, 6, "1 Million"),
            (1, 33, "1 Decillion"),
            (1, 3003, "1 Millillion"),
            (1, 3006, "1 Millimillion"),
            (1, 6003, "1 Dumillillion"),
            (1, 3005, "100 Millillion"),
        ]
        for mantissa, exp, expected in vectors:
            with self.subTest(mantissa=mantissa, exp=exp):
                self.assertEqual(inf.format_readable_sci(mantissa, exp), expected)

    def test_cap_display_is_999_millillion(self):
        self.assertEqual(inf.CAP_DISPLAY, "999 Millillion")
        self.assertEqual(inf.format_readable(999 * 10**3003), "999 Millillion")
        self.assertEqual(inf.format_readable(Decimal("999e3003")), "999 Millillion")

    def test_tier1_milestones_and_user_examples(self):
        fmt = lambda v: inf.format_readable(v, threshold=1_000_000)
        self.assertEqual(fmt(10**6), "1 Million")
        self.assertEqual(fmt(10**9), "1 Billion")
        self.assertEqual(fmt(10**12), "1 Trillion")
        self.assertEqual(fmt(10**15), "1 Quadrillion")
        self.assertEqual(fmt(10**18), "1 Quintillion")
        self.assertEqual(fmt(999 * 10**21), "999 Sextillion")
        self.assertEqual(fmt(3 * 10**24), "3 Septillion")
        self.assertEqual(fmt(4 * 10**27), "4 Octillion")
        self.assertEqual(fmt(7 * 10**30), "7 Nonillion")
        self.assertEqual(fmt(2 * 10**33), "2 Decillion")
        self.assertEqual(fmt(10**36), "1 Undecillion")
        self.assertEqual(fmt(10**63), "1 Vigintillion")
        self.assertEqual(fmt(600 * 10**303), "600 Centillion")
        self.assertEqual(fmt(Decimal("600e303")), "600 Centillion")
        self.assertEqual(inf.get_full_name_from_exponent(3000), "Novemnonagintanongentillion")


class TestOutliersAndBoundaries(unittest.TestCase):
    def test_huge_python_ints_past_float_and_str_digit_limits(self):
        # 10^308 overflows IEEE-754 float; 10^4300 exceeds Python's default int_max_str_digits.
        # Both must format cleanly without OverflowError or ValueError.
        self.assertEqual(inf.format_readable(600 * 10**303), "600 Centillion")
        self.assertEqual(inf.format_readable(999 * 10**3003), "999 Millillion")
        self.assertEqual(inf.format_readable(10**6003), "1 Dumillillion")
        self.assertEqual(inf.format_readable(10**30003), "1 Decimillillion")
        self.assertEqual(inf.format_readable(5 * 10**15003), "5 Quinmillillion")
        self.assertEqual(inf.format_readable(5 * 10**15000), "5 Quadrimillinovemnonagintanongentillion")

    def test_tier2_ceiling_and_beyond_never_crash(self):
        # Ceiling of Tier 2 (10^2,999,999)
        ceiling = inf.format_readable(Decimal("1e2999999"))
        self.assertTrue(ceiling.startswith("100 "))
        self.assertIn("milli", ceiling.lower())
        self.assertTrue(ceiling.endswith("illion"))
        # Negative Tier 2 ceiling & extreme tiny Decimal (bypassing Emax/Emin)
        self.assertTrue(inf.format_readable(Decimal("-1e2999999")).startswith("-100 "))
        self.assertEqual(inf.format_readable(Decimal("1e-2000000")), "0")
        self.assertEqual(inf.format_readable(Decimal("-0.0")), "0")

        # Past Tier 2 ceiling: clean scientific fallback, zero IndexError
        self.assertEqual(inf.format_readable(Decimal("1e3000003")), "1e3,000,003")
        self.assertEqual(inf.format_readable(Decimal("123e3000003")), "1.2e3,000,005")
        self.assertEqual(inf.format_readable(Decimal("999.96e2999997")), "1e3,000,000")
        self.assertEqual(inf.format_readable_sci(50, 10_000_000), "5e10,000,001")
        self.assertEqual(inf.format_readable_sci(Decimal("1e2999999"), 10), "1e3,000,009")
        self.assertEqual(inf.get_full_name_from_exponent(3_000_003), "10^3,000,003")

    def test_rounding_rollover_never_prints_1000_of_tier(self):
        # 999.99T rounds up to 1 Quadrillion, not "1000 Trillion"
        self.assertEqual(inf.format_readable(999_990_000_000_000), "1 Quadrillion")
        # Rolls cleanly across Centillion -> Uncentillion
        self.assertEqual(inf.format_readable(Decimal("999.96e303")), "1 Uncentillion")
        # Rolls cleanly across Tier 1 -> Tier 2 boundary into Millillion (exact half-up boundary)
        self.assertEqual(inf.format_readable(Decimal("999.949999999e3000")), "999.9 Novemnonagintanongentillion")
        self.assertEqual(inf.format_readable(Decimal("999.95e3000")), "1 Millillion")
        self.assertEqual(inf.format_readable(Decimal("999.96e3000")), "1 Millillion")
        self.assertEqual(inf.format_readable_sci(999.96, 3000), "1 Millillion")
        # Exact half-up boundary right at the Tier 2 ceiling (10^2,999,999)
        self.assertEqual(
            inf.format_readable(Decimal("999.949999999e2999997")),
            "999.9 Noninonagintanongentimillioctononagintanongentillion",
        )
        self.assertEqual(inf.format_readable(Decimal("999.95e2999997")), "1e3,000,000")

    def test_profile_keeps_legacy_spellings(self):
        for exp, name in [(51, "Sexdecillion"), (60, "Novemdecillion"), (3003, "Millillion")]:
            with self.subTest(exp=exp):
                self.assertEqual(inf.format_readable_sci(1, exp), "1 " + name)

    def test_rounding_carry_and_scientific_precision(self):
        self.assertEqual(inf.format_readable_sci(Decimal("-999.5"), 0), "-1 Thousand")
        self.assertEqual(inf.format_readable_sci(125, 3_000_003), "1.3e3,000,005")
        self.assertEqual(inf.format_readable_sci(Decimal("-9.9499"), 3_000_003), "-9.9e3,000,003")
        self.assertEqual(inf.format_readable_sci(Decimal("9.95"), 3_000_003), "1e3,000,004")

    def test_compact_display_is_independent_of_caller_decimal_precision(self):
        with localcontext() as ctx:
            ctx.prec = 2
            for value in (12_345_000_000_000, Decimal("12.345e12")):
                self.assertEqual(inf.format_readable(value), "12.3 Trillion")

    def test_negatives_zero_booleans_sub_threshold_and_non_finite(self):
        self.assertEqual(inf.format_readable(0), "0")
        self.assertEqual(inf.format_readable(Decimal(0)), "0")
        self.assertEqual(inf.format_readable(True), "1")
        self.assertEqual(inf.format_readable(-999 * 10**21), "-999 Sextillion")
        self.assertEqual(inf.format_readable(Decimal("-600e303")), "-600 Centillion")
        self.assertEqual(inf.format_readable(500, threshold=100), "500")
        self.assertEqual(inf.format_readable(500.4, threshold=100), "500")
        self.assertEqual(inf.format_readable(Decimal("500.4"), threshold=100), "500")
        self.assertEqual(inf.format_readable(Decimal("99999"), threshold=1_000_000), "99,999")
        self.assertEqual(inf.format_readable(float("nan")), "0")
        self.assertEqual(inf.format_readable(float("inf")), "0")
        self.assertEqual(inf.format_readable(float("-inf")), "0")
        self.assertEqual(inf.format_readable(Decimal("NaN")), "0")
        self.assertEqual(inf.format_readable(Decimal("Infinity")), "0")
        self.assertEqual(inf.format_readable_sci(float("nan"), 100), "0")
        self.assertEqual(inf.format_readable_sci(Decimal("NaN"), 100), "0")
        self.assertEqual(inf.format_readable_sci(True, 6), "1 Million")
        self.assertEqual(inf.format_readable(1500, threshold=0), "1.5 Thousand")
        self.assertEqual(inf.format_readable_sci(0, 100), "0")
        self.assertEqual(inf.format_readable_sci(42, 0), "42")
        self.assertEqual(inf.format_readable_sci(-5, 21), "-5 Sextillion")
        self.assertEqual(inf.get_full_name_from_exponent(0), "Under a Thousand")
        self.assertEqual(inf.get_milli_prefix(0), "")
        self.assertEqual(inf.get_milli_prefix(15), "quindecimilli")
        self.assertEqual(inf.get_milli_prefix(123), "triviginticentimilli")


if __name__ == "__main__":
    unittest.main()
