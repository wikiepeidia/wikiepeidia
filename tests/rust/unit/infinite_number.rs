//! Unit tests for `rank_engine::infinite_number` (Roblox / idle-game naming ported from `chuchoagaran`).

use rank_engine::bignum::PetNum;
use rank_engine::infinite_number::{
    comma_u128, floor_xp, format_petnum, format_readable_dec_str, format_readable_i128,
    format_readable_sci, full_name_from_exponent, MAX_NAMED_EXPONENT,
};

#[test]
fn canonical_chuchoagaran_vectors_match_exactly() {
    let vectors: [(&str, i128, &str); 31] = [
        ("1", 3, "1 Thousand"),
        ("1", 6, "1 Million"),
        ("1", 33, "1 Decillion"),
        ("1", 51, "1 Sexdecillion"),
        ("1", 60, "1 Novemdecillion"),
        ("1", 72, "1 Tresvigintillion"),
        ("1", 261, "1 Sexoctogintillion"),
        ("1", 312, "1 Trescentillion"),
        ("1", 321, "1 Sexcentillion"),
        ("1", 903, "1 Trecentillion"),
        ("1", 1803, "1 Sescentillion"),
        ("1", 3003, "1 Millillion"),
        ("1", 3006, "1 Millimillion"),
        ("1", 6003, "1 Dumillillion"),
        ("1", 30003, "1 Decimillillion"),
        ("1", 3005, "100 Millillion"),
        ("1", 3_000_003, "1 Micrillion"),
        ("1", 3_000_006, "1 Micromillion"),
        ("1", 3_000_012, "1 Microtrillion"),
        ("1", 3_003_003, "1 Micromillillion"),
        ("1", 6_000_003, "1 Dumicrillion"),
        ("1", 3_000_000_003, "1 Nanillion"),
        ("1", 3_000_000_000_003, "1 Picillion"),
        ("1", 3_000_000_000_000_003, "1 Femtillion"),
        ("1", 3_000_000_003_000_006, "1 Femtomicromillion"),
        ("1", 3312, "1 Millitrescentillion"),
        ("1", 3903, "1 Millitrecentillion"),
        ("1", 3_000_312, "1 Microtrescentillion"),
        ("1", 306_003, "1 Duocentimillillion"),
        ("1", 600_003, "1 Ducentimillillion"),
        (
            "1",
            2_999_999,
            "100 Novemnonagintanongentimillioctononagintanongentillion",
        ),
    ];
    for (m, e, want) in vectors {
        assert_eq!(format_readable_dec_str(m, e), want, "m={m}, e={e}");
    }
}

#[test]
fn idle_game_spellings_and_never_conway_liaisons() {
    let cases: [(u64, &str); 27] = [
        (51, "Sexdecillion"),
        (60, "Novemdecillion"),
        (69, "Duovigintillion"),
        (72, "Tresvigintillion"),
        (81, "Sexvigintillion"),
        (84, "Septenvigintillion"),
        (102, "Tretrigintillion"),
        (111, "Sextrigintillion"),
        (120, "Novemtrigintillion"),
        (132, "Trequadragintillion"),
        (135, "Quattuorquadragintillion"),
        (201, "Sexsexagintillion"),
        (249, "Duooctogintillion"),
        (264, "Septenoctogintillion"),
        (267, "Octooctogintillion"),
        (282, "Trenonagintillion"),
        (285, "Quattuornonagintillion"),
        (291, "Sexnonagintillion"),
        (294, "Septennonagintillion"),
        (300, "Novemnonagintillion"),
        (303, "Centillion"),
        (312, "Trescentillion"),
        (351, "Sexdecicentillion"),
        (372, "Tresviginticentillion"),
        (402, "Tretrigintacentillion"),
        (903, "Trecentillion"),
        (3000, "Novemnonagintanongentillion"),
    ];
    for (exp, want) in cases {
        assert_eq!(full_name_from_exponent(exp), want, "exp={exp}");
    }
    assert_eq!(
        full_name_from_exponent(3 * (116_000 + 1)),
        "Sexdecicentimillillion"
    );
    assert_eq!(
        full_name_from_exponent(3 * (23_000 + 1)),
        "Tresvigintimillillion"
    );
    assert_eq!(
        full_name_from_exponent(3 * (26_000 + 1)),
        "Sexvigintimillillion"
    );
}

#[test]
fn rounding_rollovers_thresholds_and_ceiling() {
    assert_eq!(format_readable_i128(9950, 0), "10 Thousand");
    assert_eq!(format_readable_i128(99_950, 0), "100 Thousand");
    assert_eq!(format_readable_i128(9_950_000, 1_000_000), "10 Million");
    assert_eq!(format_readable_i128(99_950_000, 1_000_000), "100 Million");
    assert_eq!(
        format_petnum(&PetNum::from_u128(u128::MAX), 1_000_000),
        "340.3 Undecillion"
    );
    assert_eq!(floor_xp(&PetNum::from_u128(u128::MAX)), "340.2 Undecillion");
    assert_eq!(
        format_petnum(&PetNum::from_u128(10_u128.pow(25) - 1), 1_000_000),
        "10 Septillion"
    );
    assert_eq!(format_readable_i128(999_999, 1_000_000), "999,999");
    assert_eq!(format_readable_i128(1_000_000, 1_000_000), "1 Million");
    assert_eq!(
        format_readable_i128(999_949_999, 1_000_000),
        "999.9 Million"
    );
    assert_eq!(format_readable_i128(999_950_000, 1_000_000), "1 Billion");
    assert_eq!(format_readable_i128(-1_500_000, 1_000_000), "-1.5 Million");
    assert_eq!(format_readable_i128(999_949, 0), "999.9 Thousand");
    assert_eq!(format_readable_i128(999_950, 0), "1 Million");

    // Half-up carry across Tier 1 -> Tier 2 and Tier 2 -> Tier 3
    assert_eq!(
        format_readable_dec_str("999.949999999", 3000),
        "999.9 Novemnonagintanongentillion"
    );
    assert_eq!(format_readable_dec_str("999.95", 3000), "1 Millillion");
    assert_eq!(
        format_readable_dec_str("999.949999999", 3_000_000),
        "999.9 Novemnonagintanongentimillinovemnonagintanongentillion"
    );
    assert_eq!(format_readable_dec_str("999.95", 3_000_000), "1 Micrillion");
    assert_eq!(format_readable_dec_str("-999.5", 0), "-1 Thousand");
    assert_eq!(format_readable_dec_str("-0.4", 0), "0");
    assert_eq!(format_readable_sci(f64::NAN, 100), "0");
    assert_eq!(format_readable_sci(f64::INFINITY, 100), "0");

    // Upstream ceiling MAX_NAMED_EXPONENT = 2^53 - 1
    let over = i128::from(MAX_NAMED_EXPONENT) + 1;
    assert!(full_name_from_exponent(MAX_NAMED_EXPONENT).starts_with("Trifemto"));
    assert_eq!(
        full_name_from_exponent(MAX_NAMED_EXPONENT + 1),
        format!("10^{}", comma_u128(over as u128))
    );
    assert_eq!(
        format_readable_dec_str("125", over),
        format!("1.3e{}", comma_u128((over + 2) as u128))
    );
    assert_eq!(
        format_readable_dec_str("-9.9499", over),
        format!("-9.9e{}", comma_u128(over as u128))
    );
    assert_eq!(
        format_readable_dec_str("9.95", over),
        format!("1e{}", comma_u128((over + 1) as u128))
    );
    assert_eq!(
        format_readable_dec_str("999.96", i128::from(MAX_NAMED_EXPONENT) - 1),
        format!(
            "1e{}",
            comma_u128((i128::from(MAX_NAMED_EXPONENT) + 2) as u128)
        )
    );
}
