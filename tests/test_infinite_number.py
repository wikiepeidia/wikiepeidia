"""Comprehensive unit & outlier tests for .github/scripts/infinite_number.py."""

import sys
import unittest
from decimal import Decimal
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import infinite_number as inf


class TestChuchoagaranCanonicalParity(unittest.TestCase):
    def test_canonical_formatter_vectors_match_chuchoagaran(self):
        """Every canonical vector from chuchoagaran/chuchoagaran.github.io formatter_vectors.json."""
        vectors = [
            (1, 3, "1 Thousand"),
            (1, 6, "1 Million"),
            (1, 33, "1 Decillion"),
            (1, 51, "1 Sedecillion"),
            (1, 60, "1 Novendecillion"),
            (1, 72, "1 Tresvigintillion"),
            (1, 261, "1 Sexoctogintillion"),
            (1, 312, "1 Trescentillion"),
            (1, 321, "1 Sexcentillion"),
            (1, 903, "1 Trecentillion"),
            (1, 1_803, "1 Sescentillion"),
            (1, 3_003, "1 Millinillion"),
            (1, 3_006, "1 Millimillion"),
            (1, 6_003, "1 Billinillion"),
            (1, 30_003, "1 Decillinillion"),
            (1, 3_005, "100 Millinillion"),
            (1, 3_000_003, "1 Millinillinillion"),
            (1, 3_000_006, "1 Millinillimillion"),
            (1, 3_000_012, "1 Millinillitrillion"),
            (1, 3_003_003, "1 Millimillinillion"),
            (1, 6_000_003, "1 Billinillinillion"),
            (1, 3_000_000_003, "1 Millinillinillinillion"),
            (1, 3_000_000_000_003, "1 Millinillinillinillinillion"),
            (1, 3_000_000_000_000_003, "1 Millinillinillinillinillinillion"),
            (1, 3_000_000_003_000_006, "1 Millinillinillimillinillimillion"),
            (1, 3_312, "1 Millitrescentillion"),
            (1, 3_903, "1 Millitrecentillion"),
            (1, 3_000_312, "1 Millinillitrescentillion"),
            (1, 306_003, "1 Duocentillinillion"),
            (1, 600_003, "1 Ducentillinillion"),
        ]
        for mantissa, exp, expected in vectors:
            with self.subTest(mantissa=mantissa, exp=exp):
                self.assertEqual(inf.format_readable_sci(mantissa, exp), expected)

    def test_cap_display_is_999_millinillion(self):
        self.assertEqual(inf.CAP_DISPLAY, "999 Millinillion")
        self.assertEqual(inf.format_readable(999 * 10**3003), "999 Millinillion")
        self.assertEqual(inf.format_readable(Decimal("999e3003")), "999 Millinillion")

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
        self.assertEqual(inf.get_full_name_from_exponent(3000), "Novenonagintanongentillion")


class TestOutliersAndBoundaries(unittest.TestCase):
    def test_huge_python_ints_past_float_and_str_digit_limits(self):
        # 10^308 overflows IEEE-754 float; 10^4300 exceeds Python's default int_max_str_digits.
        # Both must format cleanly without OverflowError or ValueError.
        self.assertEqual(inf.format_readable(600 * 10**303), "600 Centillion")
        self.assertEqual(inf.format_readable(999 * 10**3003), "999 Millinillion")
        self.assertEqual(inf.format_readable(10**6003), "1 Billinillion")
        self.assertEqual(inf.format_readable(10**30003), "1 Decillinillion")
        self.assertEqual(inf.format_readable(5 * 10**15003), "5 Quintillinillion")
        self.assertEqual(inf.format_readable(5 * 10**15000), "5 Quadrillinovenonagintanongentillion")

    def test_former_tier2_ceiling_and_extended_names(self):
        name = "Novenonagintanongentillioctononagintanongentillion"
        self.assertEqual(inf.format_readable(Decimal("1e2999999")), "100 " + name)
        self.assertEqual(inf.format_readable(Decimal("-1e2999999")), "-100 " + name)
        self.assertEqual(inf.format_readable(Decimal("123e3000003")), "123 Millinillinillion")
        self.assertEqual(inf.format_readable(Decimal("1e-2000000")), "0")
        self.assertEqual(inf.format_readable(Decimal("-0.0")), "0")

    def test_scientific_fallback_above_safe_exponent(self):
        limit = 2**53 - 1
        name = inf.get_full_name_from_exponent(limit)
        self.assertTrue(name.endswith("illion"))
        self.assertEqual(inf.format_readable_sci(1, limit), "10 " + name)
        self.assertEqual(inf.format_readable_sci(10, limit), "1e9,007,199,254,740,992")
        self.assertEqual(inf.format_readable_sci(Decimal("9.999"), limit), "1e9,007,199,254,740,992")
        self.assertEqual(inf.format_readable_sci(-125, limit + 1), "-1.3e9,007,199,254,740,994")
        self.assertEqual(inf.format_readable_sci(Decimal("9.95"), limit + 1), "1e9,007,199,254,740,993")
        self.assertEqual(inf.get_full_name_from_exponent(limit + 1), "10^9,007,199,254,740,992")

    def test_rounding_rollover_never_prints_1000_of_tier(self):
        self.assertEqual(inf.format_readable_sci(Decimal("999.5"), 0), "1 Thousand")
        # 999.99T rounds up to 1 Quadrillion, not "1000 Trillion"
        self.assertEqual(inf.format_readable(999_990_000_000_000), "1 Quadrillion")
        # Rolls cleanly across Centillion -> Uncentillion
        self.assertEqual(inf.format_readable(Decimal("999.96e303")), "1 Uncentillion")
        # Rolls cleanly across Tier 1 -> Tier 2 boundary into Millinillion (exact half-up boundary)
        self.assertEqual(inf.format_readable(Decimal("999.949999999e3000")), "999.9 Novenonagintanongentillion")
        self.assertEqual(inf.format_readable(Decimal("999.95e3000")), "1 Millinillion")
        self.assertEqual(inf.format_readable(Decimal("999.96e3000")), "1 Millinillion")
        self.assertEqual(inf.format_readable_sci(999.96, 3000), "1 Millinillion")
        # Exact half-up boundary at the former Tier 2 ceiling (10^2,999,999)
        self.assertEqual(
            inf.format_readable(Decimal("999.949999999e2999997")),
            "999.9 Novenonagintanongentillioctononagintanongentillion",
        )
        self.assertEqual(inf.format_readable(Decimal("999.95e2999997")), "1 Novenonagintanongentillinovenonagintanongentillion")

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
        self.assertEqual(inf.get_milli_prefix(15), "quindecilli")
        self.assertEqual(inf.get_milli_prefix(123), "tresviginticentilli")


if __name__ == "__main__":
    unittest.main()
