//! Unit tests for `rank_engine::date` and `rank_engine::json`.

use rank_engine::date::{visit_date, CivilDate};
use rank_engine::json::{parse, quote, JsonVal};

#[test]
fn leap_years_epoch_and_formatting() {
    let epoch = CivilDate::parse_iso("1970-01-01").expect("epoch");
    assert_eq!(epoch.to_days(), 0);
    assert_eq!(CivilDate::from_days(0), epoch);

    let leap = CivilDate::parse_iso("2024-02-29").expect("leap day");
    assert_eq!(
        leap.add_days(1),
        CivilDate::parse_iso("2024-03-01").expect("mar 1")
    );
    assert!(CivilDate::parse_iso("2023-02-29").is_none());

    let joined = CivilDate::parse_iso("2018-09-09T00:00:00Z").expect("joined");
    assert_eq!(joined.format_short_joined(), "9 Sep 2018");
    assert_eq!(joined.format_padded_mon(), "09 Sep 2018");

    assert_eq!(visit_date(1_798_200_000.0), "25/12/2026");
    assert_eq!(visit_date(100.0), "");
    assert_eq!(visit_date(f64::NAN), "");

    // Reject signed/non-ASCII inputs cleanly without UTF-8 slicing panics
    for bad in [
        "+123-01-01",
        "-001-01-01",
        "🎉🎉🎉🎉-01-01",
        "2024-é-01",
        "2024-01-0",
    ] {
        assert!(CivilDate::parse_iso(bad).is_none(), "should reject {bad:?}");
    }
}

#[test]
fn parses_nested_unicode_and_giant_numbers_losslessly() {
    let big = format!("1{}", "0".repeat(400));
    let raw = format!(
        r#"{{"login":"octo\u2605","emoji":"\ud83d\ude80","xp":{big},"arr":[null,true,false,-3.5]}}"#
    );
    let val = parse(&raw).expect("valid json");
    assert_eq!(val.get("login").and_then(JsonVal::as_str), Some("octo★"));
    assert_eq!(val.get("emoji").and_then(JsonVal::as_str), Some("🚀"));
    assert_eq!(
        val.get("xp").and_then(JsonVal::as_num_str),
        Some(big.as_str())
    );
    let arr = val.get("arr").and_then(JsonVal::as_arr).expect("array");
    assert_eq!(arr.len(), 4);
    assert!(arr[0].is_null());
    assert_eq!(arr[1].as_bool(), Some(true));
    assert_eq!(arr[2].as_bool(), Some(false));
    assert_eq!(arr[3].as_f64(), Some(-3.5));
}

#[test]
fn rejects_invalid_json_and_roundtrips_quotes() {
    for bad in [
        "",
        "{",
        "[1,]",
        "{\"a\":1} trailing",
        "\"unterminated",
        "01",
        "\"\\u+123\"",
        "\"\\u-123\"",
        "\"\\ud800\"",
        "\"\\ud800\\u0041\"",
        "\"\\udc00\"",
    ] {
        assert!(parse(bad).is_err(), "expected error for {bad:?}");
    }
    let s = "line1\n\"quoted\" \\ <svg> 日本語";
    let q = quote(s);
    assert_eq!(parse(&q).expect("valid").as_str(), Some(s));
}
