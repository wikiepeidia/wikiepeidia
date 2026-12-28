//! Zero-dependency RFC 8259 JSON parser and serializer.
//!
//! Preserves exact raw number lexemes (`JsonVal::Num(String)`) so arbitrarily large integer
//! values (such as 500-digit `pet.json` XP integers) never lose precision through `f64`, and
//! preserves object key insertion order via `Vec<(String, JsonVal)>`.

use std::error::Error;
use std::fmt::{self, Write as _};

/// Parsed JSON value.
#[derive(Clone, Debug, PartialEq)]
pub enum JsonVal {
    /// JSON `null`.
    Null,
    /// JSON `true` / `false`.
    Bool(bool),
    /// Raw JSON number lexeme (exact digits/exponent, lossless for giant ints).
    Num(String),
    /// Decoded UTF-8 JSON string.
    Str(String),
    /// Ordered JSON array.
    Arr(Vec<Self>),
    /// Insertion-ordered JSON object.
    Obj(Vec<(String, Self)>),
}

/// Error returned when JSON parsing fails.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ParseJsonError {
    pos: usize,
    msg: &'static str,
}

impl fmt::Display for ParseJsonError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "json parse error at byte {}: {}", self.pos, self.msg)
    }
}

impl Error for ParseJsonError {}

impl JsonVal {
    /// Lookup a key in a JSON object.
    #[must_use]
    pub fn get(&self, key: &str) -> Option<&Self> {
        match self {
            Self::Obj(entries) => entries.iter().rev().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    /// Borrow string value if `Self::Str`.
    #[must_use]
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Self::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    /// Extract boolean if `Self::Bool`.
    #[must_use]
    pub const fn as_bool(&self) -> Option<bool> {
        match self {
            Self::Bool(b) => Some(*b),
            _ => None,
        }
    }

    /// Extract raw numeric string if `Self::Num`.
    #[must_use]
    pub fn as_num_str(&self) -> Option<&str> {
        match self {
            Self::Num(s) => Some(s.as_str()),
            _ => None,
        }
    }

    /// Parse numeric value as `f64`.
    #[must_use]
    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Self::Num(s) => s.parse::<f64>().ok().filter(|v| v.is_finite()),
            _ => None,
        }
    }

    /// Parse numeric value as `i64` (accepts integer floats like `12.0` if truncated safely).
    #[must_use]
    pub fn as_i64(&self) -> Option<i64> {
        match self {
            Self::Num(s) => s.parse::<i64>().ok().or_else(|| {
                s.parse::<f64>()
                    .ok()
                    .filter(|v| v.is_finite())
                    .map(|v| v as i64)
            }),
            _ => None,
        }
    }

    /// Parse numeric value or integer string as `u128`.
    #[must_use]
    pub fn as_u128(&self) -> Option<u128> {
        match self {
            Self::Num(s) | Self::Str(s) => s.trim().parse::<u128>().ok(),
            _ => None,
        }
    }

    /// Borrow array slice if `Self::Arr`.
    #[must_use]
    pub fn as_arr(&self) -> Option<&[Self]> {
        match self {
            Self::Arr(v) => Some(v.as_slice()),
            _ => None,
        }
    }

    /// Borrow object entries if `Self::Obj`.
    #[must_use]
    pub fn as_obj(&self) -> Option<&[(String, Self)]> {
        match self {
            Self::Obj(v) => Some(v.as_slice()),
            _ => None,
        }
    }

    /// Whether this value is `JsonVal::Null`.
    #[must_use]
    pub const fn is_null(&self) -> bool {
        matches!(self, Self::Null)
    }
}

struct Parser<'a> {
    src: &'a [u8],
    pos: usize,
    depth: usize,
}

const MAX_JSON_DEPTH: usize = 128;

impl<'a> Parser<'a> {
    const fn new(src: &'a str) -> Self {
        Self {
            src: src.as_bytes(),
            pos: 0,
            depth: 0,
        }
    }

    fn err(&self, msg: &'static str) -> ParseJsonError {
        ParseJsonError { pos: self.pos, msg }
    }

    fn skip_ws(&mut self) {
        while let Some(&b) = self.src.get(self.pos) {
            if matches!(b, b' ' | b'\t' | b'\r' | b'\n') {
                self.pos += 1;
            } else {
                break;
            }
        }
    }

    fn peek(&self) -> Option<u8> {
        self.src.get(self.pos).copied()
    }

    fn parse_value(&mut self) -> Result<JsonVal, ParseJsonError> {
        self.skip_ws();
        let b = self
            .peek()
            .ok_or_else(|| self.err("unexpected end of input"))?;
        match b {
            b'n' => self.expect_literal(b"null").map(|()| JsonVal::Null),
            b't' => self.expect_literal(b"true").map(|()| JsonVal::Bool(true)),
            b'f' => self.expect_literal(b"false").map(|()| JsonVal::Bool(false)),
            b'"' => self.parse_string().map(JsonVal::Str),
            b'[' => self.parse_array(),
            b'{' => self.parse_object(),
            b'-' | b'0'..=b'9' => self.parse_number(),
            _ => Err(self.err("unexpected token")),
        }
    }

    fn expect_literal(&mut self, lit: &[u8]) -> Result<(), ParseJsonError> {
        if self.src.get(self.pos..self.pos + lit.len()) == Some(lit) {
            self.pos += lit.len();
            Ok(())
        } else {
            Err(self.err("invalid literal"))
        }
    }

    fn parse_hex4(&mut self) -> Result<u16, ParseJsonError> {
        let slice = self
            .src
            .get(self.pos..self.pos + 4)
            .ok_or_else(|| self.err("truncated unicode escape"))?;
        if !slice.iter().all(u8::is_ascii_hexdigit) {
            return Err(self.err("invalid hex in unicode escape"));
        }
        let s =
            std::str::from_utf8(slice).map_err(|_| self.err("invalid utf8 in unicode escape"))?;
        let code =
            u16::from_str_radix(s, 16).map_err(|_| self.err("invalid hex in unicode escape"))?;
        self.pos += 4;
        Ok(code)
    }

    fn parse_string(&mut self) -> Result<String, ParseJsonError> {
        if self.peek() != Some(b'"') {
            return Err(self.err("expected string opening quote"));
        }
        self.pos += 1;
        let mut out = String::new();
        let mut chunk_start = self.pos;
        while let Some(&b) = self.src.get(self.pos) {
            if b == b'"' {
                let tail = std::str::from_utf8(&self.src[chunk_start..self.pos])
                    .map_err(|_| self.err("invalid utf8 in string"))?;
                out.push_str(tail);
                self.pos += 1;
                return Ok(out);
            }
            if b == b'\\' {
                let head = std::str::from_utf8(&self.src[chunk_start..self.pos])
                    .map_err(|_| self.err("invalid utf8 in string"))?;
                out.push_str(head);
                self.pos += 1;
                let esc = self.peek().ok_or_else(|| self.err("unterminated escape"))?;
                self.pos += 1;
                match esc {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'/' => out.push('/'),
                    b'b' => out.push('\u{0008}'),
                    b'f' => out.push('\u{000C}'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    b'u' => {
                        let u1 = self.parse_hex4()?;
                        if (0xD800..=0xDBFF).contains(&u1) {
                            if self.src.get(self.pos..self.pos + 2) != Some(b"\\u") {
                                return Err(self.err("unpaired high unicode surrogate"));
                            }
                            self.pos += 2;
                            let u2 = self.parse_hex4()?;
                            if !(0xDC00..=0xDFFF).contains(&u2) {
                                return Err(self.err("invalid low unicode surrogate"));
                            }
                            let cp =
                                0x10000 + ((u32::from(u1 - 0xD800) << 10) | u32::from(u2 - 0xDC00));
                            let ch =
                                char::from_u32(cp).ok_or_else(|| self.err("invalid unicode"))?;
                            out.push(ch);
                        } else if (0xDC00..=0xDFFF).contains(&u1) {
                            return Err(self.err("unexpected trailing unicode surrogate"));
                        } else if let Some(ch) = char::from_u32(u32::from(u1)) {
                            out.push(ch);
                        }
                    }
                    _ => return Err(self.err("unknown escape sequence")),
                }
                chunk_start = self.pos;
            } else if b < 0x20 {
                return Err(self.err("unescaped control character in string"));
            } else {
                self.pos += 1;
            }
        }
        Err(self.err("unterminated string"))
    }

    fn parse_number(&mut self) -> Result<JsonVal, ParseJsonError> {
        let start = self.pos;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        match self.peek() {
            Some(b'0') => self.pos += 1,
            Some(b'1'..=b'9') => {
                self.pos += 1;
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.pos += 1;
                }
            }
            _ => return Err(self.err("invalid number")),
        }
        if self.peek() == Some(b'.') {
            self.pos += 1;
            if !matches!(self.peek(), Some(b'0'..=b'9')) {
                return Err(self.err("expected digit after decimal point"));
            }
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.pos += 1;
            }
        }
        if matches!(self.peek(), Some(b'e' | b'E')) {
            self.pos += 1;
            if matches!(self.peek(), Some(b'+' | b'-')) {
                self.pos += 1;
            }
            if !matches!(self.peek(), Some(b'0'..=b'9')) {
                return Err(self.err("expected exponent digit"));
            }
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.pos += 1;
            }
        }
        let s = std::str::from_utf8(&self.src[start..self.pos])
            .map_err(|_| self.err("invalid number utf8"))?;
        Ok(JsonVal::Num(s.to_owned()))
    }

    fn parse_array(&mut self) -> Result<JsonVal, ParseJsonError> {
        self.depth += 1;
        if self.depth > MAX_JSON_DEPTH {
            return Err(self.err("json nesting too deep"));
        }
        self.pos += 1; // '['
        let mut items = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b']') {
            self.pos += 1;
            self.depth -= 1;
            return Ok(JsonVal::Arr(items));
        }
        loop {
            items.push(self.parse_value()?);
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b']') => {
                    self.pos += 1;
                    self.depth -= 1;
                    return Ok(JsonVal::Arr(items));
                }
                _ => return Err(self.err("expected ',' or ']' in array")),
            }
        }
    }

    fn parse_object(&mut self) -> Result<JsonVal, ParseJsonError> {
        self.depth += 1;
        if self.depth > MAX_JSON_DEPTH {
            return Err(self.err("json nesting too deep"));
        }
        self.pos += 1; // '{'
        let mut entries = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            self.depth -= 1;
            return Ok(JsonVal::Obj(entries));
        }
        loop {
            self.skip_ws();
            let key = self.parse_string()?;
            self.skip_ws();
            if self.peek() != Some(b':') {
                return Err(self.err("expected ':' after object key"));
            }
            self.pos += 1;
            let val = self.parse_value()?;
            entries.push((key, val));
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b'}') => {
                    self.pos += 1;
                    self.depth -= 1;
                    return Ok(JsonVal::Obj(entries));
                }
                _ => return Err(self.err("expected ',' or '}' in object")),
            }
        }
    }
}

/// Parse a JSON document string into [`JsonVal`].
pub fn parse(input: &str) -> Result<JsonVal, ParseJsonError> {
    let mut parser = Parser::new(input);
    let val = parser.parse_value()?;
    parser.skip_ws();
    if parser.pos != parser.src.len() {
        return Err(parser.err("trailing characters after json value"));
    }
    Ok(val)
}

/// Append a JSON-quoted UTF-8 string to `out`.
pub fn write_str(out: &mut String, s: &str) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\u{0008}' => out.push_str("\\b"),
            '\u{000C}' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

/// Format a string as a JSON quoted literal.
#[must_use]
pub fn quote(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    write_str(&mut out, s);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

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
}
