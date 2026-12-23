//! The owner's account size and risk per idea in rules.yaml, as Settings changes them, only when
//! the owner saves. As with plans.yaml (plans.rs): the two values are cut in, every other rule and
//! comment stays byte for byte, and the result is read back before it is written.

use std::path::PathBuf;
use tauri::Manager;

use crate::plans::{self, At, Node, BY_HAND};
use crate::{data_dir, js, main_only, object};

const NAME: &str = "rules.yaml";
const KEYS: [&str; 2] = ["account_size", "risk_pct"];
const NOT_RULES: &str = "rules.yaml isn't one name and value a line. Fix it in a text editor first; nothing was changed";

type Pairs = [(At, At)];

fn rules(root: &Option<At>) -> Result<&Pairs, String> {
    match root {
        None => Ok(&[]),
        Some(At { node: Node::Map(pairs), .. }) => Ok(pairs),
        Some(At { node: Node::Text(t, true), .. }) if t.is_empty() => Ok(&[]),
        _ => Err(NOT_RULES.into()),
    }
}

fn others(pairs: &Pairs) -> impl Iterator<Item = &(At, At)> {
    pairs.iter().filter(|(k, _)| !k.text().is_some_and(|k| KEYS.contains(&k)))
}

/// The text with the account size and the percent in it.
fn set(text: &str, values: [f64; 2]) -> Result<String, String> {
    if values.iter().any(|v| !(v.is_finite() && *v > 0.0)) || values[1] > 100.0 {
        return Err("the account size is a number above 0, the risk a percent above 0 and up to 100".into());
    }
    let root = plans::parse(text)?;
    let before = rules(&root)?;
    let (mut cuts, mut added) = (Vec::new(), Vec::new());
    for (key, v) in KEYS.into_iter().zip(values) {
        match root.as_ref().and_then(|r| r.pair(key)) {
            Some((_, at)) if at.price() == Some(v) => {}
            // "risk_pct:" with nothing after it.
            Some((name, at)) if at.from == at.to => {
                let colon = name.to + text[name.to..].find(':').ok_or(BY_HAND)? + 1;
                cuts.push((colon, colon, format!(" {v}")));
            }
            Some((_, at)) if matches!(at.node, Node::Text(..)) => cuts.push((at.from, at.to, v.to_string())),
            Some(_) => return Err(BY_HAND.into()),
            None => added.push(format!("{key}: {v}")),
        }
    }
    cuts.sort_by_key(|c| c.0);
    let mut new = text.to_owned();
    // From the end, so the places before each cut still hold.
    if !added.is_empty() {
        match &root {
            Some(map) if map.flow => {
                let (at, comma) = before.last().map_or((map.from + 1, ""), |(_, v)| (v.to, ", "));
                cuts.push((at, at, format!("{comma}{}", added.join(", "))));
            }
            _ => {
                let nl = plans::newline(text);
                let indent = " ".repeat(if before.is_empty() { 0 } else { plans::column(text, root.as_ref().map_or(0, |r| r.from)) });
                // Before the "..." a file may end with: after it a second one would begin.
                let end = if text.starts_with("...") { 0 } else { text.find("\n...").map_or(text.len(), |i| i + 1) };
                let gap = if text[..end].is_empty() || text[..end].ends_with('\n') { "" } else { nl };
                let lines: String = added.iter().map(|a| format!("{indent}{a}{nl}")).collect();
                cuts.push((end, end, format!("{gap}{lines}")));
            }
        }
    }
    for (from, to, what) in cuts.into_iter().rev() {
        new.replace_range(from..to, &what);
    }
    let now = plans::parse(&new)?;
    let right = rules(&now).is_ok_and(|pairs| others(pairs).eq(others(before)))
        && KEYS.into_iter().zip(values).all(|(k, v)| now.as_ref().and_then(|r| r.field(k)).and_then(At::price) == Some(v));
    if right { Ok(new) } else { Err(BY_HAND.into()) }
}

/// Both values as the file has them, for the sheet to start from.
fn shown(text: &str) -> Result<String, String> {
    let root = plans::parse(text)?;
    rules(&root)?;
    let one = |k: &str| root.as_ref().and_then(|r| r.field(k)).and_then(At::text).map(js);
    Ok(object(&[("account", one(KEYS[0])), ("percent", one(KEYS[1]))]))
}

fn file() -> PathBuf {
    data_dir().join(NAME)
}

/// plans.rs names its own file in its reasons.
fn named(e: String) -> String {
    if e == plans::NOT_A_LIST { NOT_RULES.into() } else { e.replace("plans.yaml", NAME) }
}

#[tauri::command]
pub async fn risk_read(window: tauri::Window) -> Result<String, String> {
    main_only(window.label())?;
    plans::read(&file()).and_then(|text| shown(&text)).map_err(named)
}

/// Writes the owner's account size and risk per idea into rules.yaml.
#[tauri::command]
pub async fn risk_save(window: tauri::Window, account: f64, percent: f64) -> Result<(), String> {
    main_only(window.label())?;
    let kept = window.path().app_data_dir().map_err(|e| e.to_string())?.join("rules");
    let save = move || {
        let old = plans::read(&file())?;
        let new = set(&old, [account, percent])?;
        if new == old { Ok(()) } else { plans::write(&file(), &kept, &old, &new) }
    };
    tauri::async_runtime::spawn_blocking(save).await.map_err(|e| e.to_string())?.map_err(named)
}

#[cfg(test)]
mod tests {
    use super::*;

    const MIXED: &str = "# mine\nearnings_days: 5  # a week\nrisk_pct: 0.5   # small\ndesk:\n  budget: 5000\n  # inside\n  pdt_guard: true\n# tail\n";

    #[test]
    fn the_two_values_go_in_and_everything_else_stays() {
        assert_eq!(set("", [10000.0, 1.0]).unwrap(), "account_size: 10000\nrisk_pct: 1\n");
        assert_eq!(set("# a\n# risk_pct: PERCENT", [10000.0, 0.5]).unwrap(), "# a\n# risk_pct: PERCENT\naccount_size: 10000\nrisk_pct: 0.5\n");
        assert_eq!(set(MIXED, [2500.5, 1.0]).unwrap(), format!("{}account_size: 2500.5\n", MIXED.replace("0.5 ", "1 ")));
        assert_eq!(set("{}\n", [10.0, 1.0]).unwrap(), "{account_size: 10, risk_pct: 1}\n");
        assert_eq!(set("{a: [1, 2], risk_pct: 2}", [10.0, 1.0]).unwrap(), "{a: [1, 2], risk_pct: 1, account_size: 10}");
        assert_eq!(set("risk_pct:\r\naccount_size: null\r\n", [10.0, 1.0]).unwrap(), "risk_pct: 1\r\naccount_size: 10\r\n");
    }

    #[test]
    fn the_same_values_change_not_one_byte() {
        let text = "account_size: 10000.00 # mine\nrisk_pct: 1.0\n";
        assert_eq!(set(text, [10000.0, 1.0]).unwrap(), text);
        assert_eq!(shown(text).unwrap(), r#"{"account":"10000.00","percent":"1.0"}"#);
        assert_eq!(shown("# nothing yet\n").unwrap(), "{}");
    }

    #[test]
    fn a_file_it_cannot_read_or_a_value_that_makes_no_sense_changes_nothing() {
        for text in ["- 1\n", "just words\n", "account_size: [1, 2]\n", "a: 1\nb: [\n", "a: 1\n---\nb: 2\n"] {
            assert!(set(text, [10.0, 1.0]).is_err(), "{text}");
        }
        for values in [[0.0, 1.0], [-1.0, 1.0], [f64::NAN, 1.0], [10.0, 0.0], [10.0, 101.0]] {
            assert!(set("", values).is_err(), "{values:?}");
        }
        assert!(named(set("a: 1\nb: [\n", [10.0, 1.0]).unwrap_err()).starts_with("rules.yaml has a mistake"));
        assert_eq!(named(set("a: 1\n---\nb: 2\n", [10.0, 1.0]).unwrap_err()), NOT_RULES);
    }

    #[test]
    fn a_tab_the_engine_cannot_read_is_named_and_the_others_stay() {
        for text in ["a:\t1\n", "a: 1\t# c\n", "a: 1\t\n", "\t# c\n", "a: b\tc\n", "é: 'x'\t\n", "a: \"x\"\t# c\n", "a: |\t\n  x\n"] {
            assert!(named(set(text, [10.0, 1.0]).unwrap_err()).starts_with("rules.yaml has a tab on line 1,"), "{text:?}");
        }
        for text in ["# a\tb\n", "a: 'x\ty'\n", "a: 1 # x\ty\n", "a: |\n  x\ty\t\n", "a: 'it''s\t' # c\t\n", "a: \"\\\"\t\"\n"] {
            assert_eq!(set(text, [10.0, 1.0]).unwrap(), format!("{text}account_size: 10\nrisk_pct: 1\n"));
        }
    }

    #[test]
    fn a_files_end_mark_stays_its_end() {
        assert_eq!(set("a: 1\n...\n", [10.0, 1.0]).unwrap(), "a: 1\naccount_size: 10\nrisk_pct: 1\n...\n");
    }
}
