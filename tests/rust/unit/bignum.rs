//! Unit tests for `rank_engine::bignum` (`BigUint`, `SciNum`, `PetNum`).

use std::collections::{BTreeSet, HashSet};

use rank_engine::bignum::{PetNum, SciNum};

#[test]
fn petnum_truncation_exact_isqrt_and_transitive_ord() {
    // Scientific truncation matches Python int(Decimal("9.9e0")) == 9 (never rounds up to 10)
    assert_eq!(PetNum::parse_raw("9.9e0"), Some(PetNum::from_u128(9)));
    assert_eq!(PetNum::parse_raw("9.9"), Some(PetNum::from_u128(9)));
    assert_eq!(PetNum::parse_raw("0.999e0"), Some(PetNum::zero()));

    // Exact floor isqrt for 2e15 (must be 44721359, not 44721360) and 367-digit XP
    let n_2e15 = PetNum::from_scinum(SciNum::new(2.0, 15));
    assert_eq!(n_2e15.isqrt(), PetNum::from_u128(44_721_359));
    let giant_367 = format!("5{}", "3".repeat(366));
    let p_giant = PetNum::parse_raw(&giant_367).expect("valid 367-digit int");
    let r = p_giant.isqrt();
    let PetNum::Int(ref rb) = r else {
        panic!("expected exact Int for 367-digit isqrt");
    };
    let PetNum::Int(ref orig) = p_giant else {
        panic!("expected exact Int");
    };
    assert!(&rb.mul(rb) <= orig);
    let r1 = rb.add_u64(1);
    assert!(&r1.mul(&r1) > orig);

    // Strictly transitive Eq/Ord across exact & scientific conversions
    let a = PetNum::from_u128(10_000_000_000_000_000);
    let b = PetNum::from_u128(10_000_000_000_000_001);
    let c = PetNum::from_scinum(a.to_scinum());
    assert_ne!(a, b);
    assert_eq!(a, c);
    assert_ne!(b, c);
    assert!(a < b && c < b);
}

#[test]
fn zero_and_normalization_invariants() {
    assert_eq!(SciNum::ZERO, SciNum::new(0.0, 0));
    assert_eq!(SciNum::ZERO, SciNum::new(-5.0, 10));
    assert_eq!(SciNum::ZERO, SciNum::new(f64::NAN, 10));
    assert_eq!(SciNum::ZERO, SciNum::new(f64::INFINITY, 10));
    assert_eq!(SciNum::ZERO, SciNum::from_log10(-1.0));
    assert_eq!(SciNum::ZERO, SciNum::new(0.5, 0));

    let n = SciNum::new(125.0, 3);
    assert_eq!(n.exp(), 5);
    assert!((n.mantissa() - 1.25).abs() < 1e-12);

    // Subnormal positive floats and extreme exponents must normalize without hanging or NaN
    let sub = SciNum::new(5e-324, 500);
    assert_eq!(sub.exp(), 176);
    assert!((sub.mantissa() - 5.0).abs() < 0.5);
    let sub_tiny = SciNum::new(1e-320, 100);
    assert_eq!(sub_tiny, SciNum::ZERO);
    let huge = SciNum::new(f64::MAX, i128::MAX);
    assert_eq!(huge.exp(), i128::MAX);
    assert!(huge.mantissa().is_finite());

    // PetNum Hash, Display, and FromStr agree with Eq across Int and Sci variants
    let mut set = HashSet::new();
    let p_int: PetNum = "9876543210".parse().expect("valid int petnum");
    let p_sci: PetNum = "1.25e+5000".parse().expect("valid sci petnum");
    assert_eq!(p_int.to_string(), "9876543210");
    assert_eq!(p_sci.to_string(), "1.25e+5000");
    assert!("invalid".parse::<PetNum>().is_err());
    // Extreme negative/positive exponents must never overflow i128 (CodeRabbit regression)
    assert_eq!(
        ".1e-170141183460469231731687303715884105728"
            .parse::<PetNum>()
            .expect("i128::MIN exponent underflows cleanly to zero"),
        PetNum::zero()
    );
    assert_eq!(
        ".1e-170141183460469231731687303715884105727"
            .parse::<PetNum>()
            .expect("i128::MIN+1 exponent underflows cleanly to zero"),
        PetNum::zero()
    );
    assert!("10e+170141183460469231731687303715884105727"
        .parse::<PetNum>()
        .is_err());
    set.insert(p_int.clone());
    set.insert(p_int);
    set.insert(p_sci.clone());
    set.insert(p_sci);
    assert_eq!(set.len(), 2);
}

#[test]
fn arithmetic_ordering_and_isqrt() {
    let a = SciNum::from_u128(1_000_000);
    let b = SciNum::from_u128(2_500_000);
    assert!(a < b);
    assert_eq!((a + b).to_u128_approx(), Some(3_500_000));
    assert_eq!((a * SciNum::from_u128(2)).to_u128_approx(), Some(2_000_000));
    assert_eq!(b.sub_sat(a).to_u128_approx(), Some(1_500_000));
    assert_eq!(a.sub_sat(b), SciNum::ZERO);
    assert_eq!(a.isqrt().to_u128_approx(), Some(1_000));

    // Giant exponents: 10^(10^12)
    let giant = SciNum::from_log10(1e12);
    assert_eq!(giant.exp(), 1_000_000_000_000);
    assert!(giant.to_compact_json_len() < 40);
    let root = giant.isqrt();
    assert_eq!(root.exp(), 500_000_000_000);
    assert_eq!(giant.checked_div_floor(SciNum::ZERO), None);
    let q = giant
        .checked_div_floor(SciNum::from_u128(10))
        .expect("non-zero divisor");
    assert_eq!(q.exp(), 999_999_999_999);
}

#[test]
fn parse_display_and_btree_order_consistency() {
    let parsed: SciNum = "1.25e+5000".parse().expect("valid sci string");
    assert_eq!(parsed.exp(), 5000);
    assert_eq!(parsed.to_string(), "1.25e+5000");

    // Near-10 mantissa must never emit unparseable "10e+E" or roll across 10^(E+1)
    let edge: SciNum = "9.999999999999999e+12275".parse().expect("edge sci");
    assert_eq!(edge.to_string(), "9.999999999999e+12275");
    let reparsed: SciNum = edge.to_string().parse().expect("reparsed edge sci");
    assert_eq!(reparsed.exp(), 12275);

    let big_digits = format!("9{}", "0".repeat(1200));
    let parsed_big: SciNum = big_digits.parse().expect("valid digit string");
    assert_eq!(parsed_big.exp(), 1200);
    assert!((parsed_big.mantissa() - 9.0).abs() < 1e-12);

    for bad in ["", " ", "01", "-5", "1e-5", "0e+5", "abc", "12e+5"] {
        assert!(bad.parse::<SciNum>().is_err(), "expected err for {bad:?}");
    }

    let mut set = BTreeSet::new();
    for v in [
        SciNum::from_log10(1e9),
        SciNum::ZERO,
        SciNum::from_u128(42),
        SciNum::from_log10(1e9),
    ] {
        set.insert(v);
    }
    let ordered: Vec<_> = set.into_iter().collect();
    assert_eq!(ordered.len(), 3);
    assert_eq!(ordered[0], SciNum::ZERO);
    assert!(ordered[0] < ordered[1] && ordered[1] < ordered[2]);
}
