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
        """All canonical vectors from chuchoagaran/chuchoagaran.github.io formatter_vectors.json."""
        vectors = [
            (1, 3, "1 Thousand"),
            (1, 6, "1 Million"),
            (1, 33, "1 Decillion"),
            (1, 51, "1 Sexdecillion"),
            (1, 60, "1 Novemdecillion"),
            (1, 72, "1 Tresvigintillion"),
            (1, 261, "1 Sexoctogintillion"),
            (1, 312, "1 Trescentillion"),
            (1, 321, "1 Sexcentillion"),
            (1, 903, "1 Trecentillion"),
            (1, 1803, "1 Sescentillion"),
            (1, 3003, "1 Millillion"),
            (1, 3006, "1 Millimillion"),
            (1, 6003, "1 Dumillillion"),
            (1, 30003, "1 Decimillillion"),
            (1, 3005, "100 Millillion"),
            (1, 3000003, "1 Micrillion"),
            (1, 3000006, "1 Micromillion"),
            (1, 3000012, "1 Microtrillion"),
            (1, 3003003, "1 Micromillillion"),
            (1, 6000003, "1 Dumicrillion"),
            (1, 3000000003, "1 Nanillion"),
            (1, 3000000000003, "1 Picillion"),
            (1, 3000000000000003, "1 Femtillion"),
            (1, 3000000003000006, "1 Femtomicromillion"),
            (1, 3312, "1 Millitrescentillion"),
            (1, 3903, "1 Millitrecentillion"),
            (1, 3000312, "1 Microtrescentillion"),
            (1, 306003, "1 Duocentimillillion"),
            (1, 600003, "1 Ducentimillillion"),
            (1, 2999999, "100 Novemnonagintanongentimillioctononagintanongentillion"),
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
        # Liaison edge cases documented in upstream AGENTS.md
        self.assertEqual(inf.get_full_name_from_exponent(69), "Duovigintillion")
        self.assertEqual(inf.get_full_name_from_exponent(135), "Quattuorquadragintillion")
        self.assertEqual(inf.get_full_name_from_exponent(249), "Duooctogintillion")
        self.assertEqual(inf.get_full_name_from_exponent(267), "Octooctogintillion")
        self.assertEqual(inf.get_full_name_from_exponent(282), "Trenonagintillion")
        self.assertEqual(inf.get_full_name_from_exponent(285), "Quattuornonagintillion")
        self.assertEqual(inf.get_full_name_from_exponent(264), "Septenoctogintillion")
        self.assertEqual(inf.get_full_name_from_exponent(81), "Sexvigintillion")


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

    def test_higher_tiers_and_safe_int_ceiling_never_crash(self):
        # Former Tier 2 ceiling (10^2,999,999) and Tier 3+ Roblox/Bowers-Munafo names
        self.assertEqual(
            inf.format_readable(Decimal("1e2999999")),
            "100 Novemnonagintanongentimillioctononagintanongentillion",
        )
        self.assertEqual(inf.format_readable(Decimal("-1e2999999")), "-100 Novemnonagintanongentimillioctononagintanongentillion")
        self.assertEqual(inf.format_readable(Decimal("1e-2000000")), "0")
        self.assertEqual(inf.format_readable(Decimal("-0.0")), "0")
        self.assertEqual(inf.format_readable(Decimal("1e3000000")), "1 Novemnonagintanongentimillinovemnonagintanongentillion")
        self.assertEqual(inf.format_readable(Decimal("1e3000003")), "1 Micrillion")
        self.assertEqual(inf.format_readable(Decimal("123e3000003")), "123 Micrillion")
        self.assertEqual(inf.format_readable(Decimal("999.96e3000000")), "1 Micrillion")
        self.assertEqual(inf.format_readable_sci(50, 3_000_000_003), "50 Nanillion")
        self.assertEqual(inf.format_readable_sci(1, 3_000_000_000_003), "1 Picillion")
        self.assertEqual(inf.format_readable_sci(1, 3_000_000_000_000_003), "1 Femtillion")

        # Exact upstream ceiling (JS MAX_SAFE_INTEGER = 2^53 - 1) and clean scientific fallback past it
        max_exp = inf.MAX_NAMED_EXPONENT
        self.assertTrue(inf.get_full_name_from_exponent(max_exp).startswith("Trifemto"))
        self.assertEqual(inf.get_full_name_from_exponent(max_exp + 1), f"10^{max_exp + 1:,}")
        self.assertEqual(inf.format_readable_sci(1, max_exp + 1), f"1e{max_exp + 1:,}")
        self.assertEqual(inf.format_readable_sci(123, max_exp + 1), f"1.2e{max_exp + 3:,}")
        self.assertEqual(inf.format_readable_sci(Decimal("999.96"), max_exp - 1), f"1e{max_exp + 2:,}")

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
        # Exact half-up boundary right at the Tier 2 -> Tier 3 (Micrillion) boundary (10^3,000,000 -> 10^3,000,003)
        self.assertEqual(
            inf.format_readable(Decimal("999.949999999e3000000")),
            "999.9 Novemnonagintanongentimillinovemnonagintanongentillion",
        )
        self.assertEqual(inf.format_readable(Decimal("999.95e3000000")), "1 Micrillion")

    def test_profile_keeps_roblox_idle_game_spellings(self):
        for exp, name in [
            (51, "Sexdecillion"),
            (60, "Novemdecillion"),
            (3003, "Millillion"),
            (3_000_003, "Micrillion"),
            (3_000_000_003, "Nanillion"),
            (3_000_000_000_003, "Picillion"),
            (3_000_000_000_000_003, "Femtillion"),
        ]:
            with self.subTest(exp=exp):
                self.assertEqual(inf.format_readable_sci(1, exp), "1 " + name)

    def test_rounding_carry_and_scientific_precision(self):
        over = inf.MAX_NAMED_EXPONENT + 1
        self.assertEqual(inf.format_readable_sci(Decimal("-999.5"), 0), "-1 Thousand")
        self.assertEqual(inf.format_readable_sci(125, over), f"1.3e{over + 2:,}")
        self.assertEqual(inf.format_readable_sci(Decimal("-9.9499"), over), f"-9.9e{over:,}")
        self.assertEqual(inf.format_readable_sci(Decimal("9.95"), over), f"1e{over + 1:,}")

    def test_compact_display_is_independent_of_caller_decimal_precision(self):
        with localcontext() as ctx:
            ctx.prec = 2
            for value in (12_345_000_000_000, Decimal("12.345e12")):
                self.assertEqual(inf.format_readable(value), "12.3 Trillion")

    def test_negatives_zero_booleans_sub_threshold_and_non_finite(self):
        self.assertEqual(inf.format_readable(0), "0")
        self.assertEqual(inf.format_readable(Decimal(0)), "0")
        self.assertEqual(inf.format_readable(-0.4), "0")
        self.assertEqual(inf.format_readable(Decimal("-0.4")), "0")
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
        self.assertEqual(inf.get_tier1_name(0), "")
        self.assertEqual(inf.get_tier_multiplier(0), "")
        self.assertEqual(inf.get_tier_multiplier(1), "")
        self.assertEqual(inf.get_tier_multiplier(2), "du")
        self.assertEqual(inf.get_tier_multiplier(15), "quindeci")
        self.assertEqual(inf.get_tier_multiplier(123), "tresviginticenti")


if __name__ == "__main__":
    unittest.main()
