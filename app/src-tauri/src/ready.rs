//! Parser for the backend's ready line: `{"event":"ready","port":N}`.

use serde_json::Value;

/// Returns the port if `line` is the backend ready event, otherwise `None`.
/// Other stdout lines, malformed JSON, a wrong event, or a missing,
/// non-integer or out-of-range (0, >65535) port are all ignored.
pub fn parse_ready_line(line: &str) -> Option<u16> {
    let value: Value = serde_json::from_str(line.trim()).ok()?;
    if value.get("event")?.as_str()? != "ready" {
        return None;
    }
    let port = u16::try_from(value.get("port")?.as_u64()?).ok()?;
    (port != 0).then_some(port)
}

#[cfg(test)]
mod tests {
    use super::parse_ready_line;

    #[test]
    fn valid_line() {
        assert_eq!(
            parse_ready_line(r#"{"event":"ready","port":51234}"#),
            Some(51234)
        );
        assert_eq!(
            parse_ready_line("  {\"event\":\"ready\",\"port\":80}\r\n"),
            Some(80)
        );
    }

    #[test]
    fn junk_lines_are_ignored() {
        assert_eq!(parse_ready_line(""), None);
        assert_eq!(parse_ready_line("INFO: Started server process [123]"), None);
        assert_eq!(parse_ready_line(r#"{"event":"log","port":1234}"#), None);
        assert_eq!(parse_ready_line(r#"["ready", 1234]"#), None);
    }

    #[test]
    fn malformed_json_is_rejected() {
        assert_eq!(parse_ready_line(r#"{"event":"ready","port":12"#), None);
        assert_eq!(parse_ready_line(r#"{event:ready,port:12}"#), None);
    }

    #[test]
    fn missing_or_bad_port_is_rejected() {
        assert_eq!(parse_ready_line(r#"{"event":"ready"}"#), None);
        assert_eq!(parse_ready_line(r#"{"event":"ready","port":"80"}"#), None);
        assert_eq!(parse_ready_line(r#"{"event":"ready","port":0}"#), None);
        assert_eq!(parse_ready_line(r#"{"event":"ready","port":70000}"#), None);
        assert_eq!(parse_ready_line(r#"{"event":"ready","port":-1}"#), None);
        assert_eq!(parse_ready_line(r#"{"event":"ready","port":80.5}"#), None);
    }
}
