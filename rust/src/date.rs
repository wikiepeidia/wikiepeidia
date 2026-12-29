//! Zero-dependency Gregorian calendar helpers matching Python's `datetime.date` and `time.gmtime`.

use std::fmt;

const MONTHS: [&str; 12] = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

/// Civil Gregorian date (`YYYY-MM-DD`).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash)]
pub struct CivilDate {
    /// Year (e.g. `2026`).
    pub year: i32,
    /// Month (`1..=12`).
    pub month: u8,
    /// Day of month (`1..=31`).
    pub day: u8,
}

impl CivilDate {
    /// Parse an ISO `YYYY-MM-DD` (or leading 10 ASCII bytes of an ISO timestamp).
    #[must_use]
    pub fn parse_iso(raw: &str) -> Option<Self> {
        let bytes = raw.as_bytes().get(..10)?;
        if bytes[4] != b'-' || bytes[7] != b'-' {
            return None;
        }
        if !bytes[0..4].iter().all(u8::is_ascii_digit)
            || !bytes[5..7].iter().all(u8::is_ascii_digit)
            || !bytes[8..10].iter().all(u8::is_ascii_digit)
        {
            return None;
        }
        let year = i32::from(bytes[0] - b'0') * 1000
            + i32::from(bytes[1] - b'0') * 100
            + i32::from(bytes[2] - b'0') * 10
            + i32::from(bytes[3] - b'0');
        let month = (bytes[5] - b'0') * 10 + (bytes[6] - b'0');
        let day = (bytes[8] - b'0') * 10 + (bytes[9] - b'0');
        if !(1..=12).contains(&month) || !(1..=31).contains(&day) {
            return None;
        }
        let d = Self { year, month, day };
        let round = Self::from_days(d.to_days());
        (round == d).then_some(d)
    }

    /// Days since Unix epoch `1970-01-01` (Howard Hinnant's exact civil-to-days algorithm).
    #[must_use]
    pub const fn to_days(self) -> i64 {
        let y = self.year as i64 - if self.month <= 2 { 1 } else { 0 };
        let era = if y >= 0 { y } else { y - 399 } / 400;
        let yoe = y - era * 400;
        let m = self.month as i64;
        let doy = (153 * (m + if m > 2 { -3 } else { 9 }) + 2) / 5 + (self.day as i64) - 1;
        let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
        era * 146_097 + doe - 719_468
    }

    /// Construct from days since Unix epoch `1970-01-01`.
    #[must_use]
    pub const fn from_days(z: i64) -> Self {
        let z = z + 719_468;
        let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
        let doe = z - era * 146_097;
        let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
        let y = yoe + era * 400;
        let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
        let mp = (5 * doy + 2) / 153;
        let d = doy - (153 * mp + 2) / 5 + 1;
        let m = mp + if mp < 10 { 3 } else { -9 };
        let year = y + if m <= 2 { 1 } else { 0 };
        Self {
            year: year as i32,
            month: m as u8,
            day: d as u8,
        }
    }

    /// Add `delta` days.
    #[must_use]
    pub const fn add_days(self, delta: i64) -> Self {
        Self::from_days(self.to_days() + delta)
    }

    /// Difference `self - other` in days.
    #[must_use]
    pub const fn days_since(self, other: Self) -> i64 {
        self.to_days() - other.to_days()
    }

    /// Format like Python `f"{d.day} {d:%b %Y}"` (e.g. `"9 Sep 2018"`).
    #[must_use]
    pub fn format_short_joined(self) -> String {
        let mon = MONTHS
            .get((self.month.saturating_sub(1)) as usize)
            .copied()
            .unwrap_or("Jan");
        format!("{} {} {:04}", self.day, mon, self.year)
    }

    /// Format like Python `f"{d:%d %b %Y}"` (e.g. `"09 Sep 2018"`).
    #[must_use]
    pub fn format_padded_mon(self) -> String {
        let mon = MONTHS
            .get((self.month.saturating_sub(1)) as usize)
            .copied()
            .unwrap_or("Jan");
        format!("{:02} {} {:04}", self.day, mon, self.year)
    }
}

impl fmt::Display for CivilDate {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:04}-{:02}-{:02}", self.year, self.month, self.day)
    }
}

/// Format a UTC Unix timestamp as `"DD/MM/YYYY"` matching `pet/card.py::visit_date`.
#[must_use]
pub fn visit_date(when: f64) -> String {
    if !when.is_finite() || !(946_684_800.0..=253_402_300_799.0).contains(&when) {
        return String::new();
    }
    let days = (when.floor() as i64).div_euclid(86_400);
    let d = CivilDate::from_days(days);
    format!("{:02}/{:02}/{:04}", d.day, d.month, d.year)
}

#[cfg(test)]
mod tests {
    use super::*;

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
}
