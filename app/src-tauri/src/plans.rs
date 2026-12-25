//! The owner's plans.yaml, as the Write a plan sheet changes it: one plan added, edited or
//! removed, only when the owner saves. A YAML parser finds where things are and the text is cut
//! there, so every other plan and every comment on a line of its own stays byte for byte; the
//! result is parsed again before it is written, and anything unexpected changes nothing. (A YAML
//! library that writes the file back would drop the comments; cutting lines without a parser
//! can't tell a broken file from a good one.)
//!
//! Removing a plan takes its own lines, a comment on them too. The text before each change is
//! kept in the app's own data folder.

use saphyr_parser::{Event, Parser, ScalarStyle};
use std::fs;
use std::io::{ErrorKind, Write};
use std::path::{Path, PathBuf};
use tauri::Manager;

use crate::{data_dir, js, main_only, object};

const NAME: &str = "plans.yaml";
pub(crate) const NOT_A_LIST: &str = "plans.yaml isn't a list of plans. Fix it in a text editor first; nothing was changed";
pub(crate) const BY_HAND: &str = "plans.yaml is laid out in a way this sheet can't change safely. Edit it in a text editor; nothing was changed";

/// Where a value stands in the text: `from..to`. Two are equal when they say the same.
#[derive(Debug)]
pub(crate) struct At {
    pub(crate) from: usize,
    pub(crate) to: usize,
    pub(crate) flow: bool,
    pub(crate) node: Node,
}

#[derive(Debug, PartialEq)]
pub(crate) enum Node {
    /// Its text, and whether it was plain (null is only null without quotes).
    Text(String, bool),
    List(Vec<At>),
    Map(Vec<(At, At)>),
}

impl PartialEq for At {
    fn eq(&self, other: &At) -> bool {
        self.node == other.node
    }
}

impl At {
    /// A scalar's text; None for null, a list or a map.
    pub(crate) fn text(&self) -> Option<&str> {
        match &self.node {
            Node::Text(t, true) if matches!(t.as_str(), "" | "~" | "null" | "Null" | "NULL") => None,
            Node::Text(t, _) => Some(t.trim()),
            _ => None,
        }
    }
    pub(crate) fn price(&self) -> Option<f64> {
        self.text()?.parse().ok()
    }
    /// A plan's field and its name; of two with one name the last counts, as in the core.
    pub(crate) fn pair(&self, key: &str) -> Option<&(At, At)> {
        let Node::Map(pairs) = &self.node else { return None };
        pairs.iter().rev().find(|(k, _)| k.text() == Some(key))
    }
    pub(crate) fn field(&self, key: &str) -> Option<&At> {
        self.pair(key).map(|(_, v)| v)
    }
    fn id(&self) -> Option<&str> {
        self.field("id")?.text()
    }
}

/// The file as one value; None when it holds only comments, or nothing.
pub(crate) fn parse(text: &str) -> Result<Option<At>, String> {
    // The parser counts characters; the cuts are in bytes.
    let bytes: Vec<usize> = text.char_indices().map(|(i, _)| i).chain([text.len()]).collect();
    let byte = |i: usize| bytes.get(i).copied().unwrap_or(text.len());
    let (mut events, mut documents, mut quoted) = (Vec::new(), 0, Vec::new());
    for e in Parser::new_from_str(text) {
        let (event, span) = e.map_err(|e| {
            format!("plans.yaml has a mistake on line {}: {}. Fix it in a text editor first; nothing was changed", e.marker().line(), e.info())
        })?;
        match event {
            Event::DocumentStart(_) => documents += 1,
            Event::Alias(_) => return Err(BY_HAND.into()), // changing the plan it repeats would change two
            Event::StreamStart | Event::StreamEnd | Event::DocumentEnd | Event::Nothing => {}
            event => {
                let (from, to) = (byte(span.start.index()), byte(span.end.index()));
                if let Event::Scalar(_, style, ..) = &event {
                    quoted.extend(literal(text, *style, from, to));
                }
                events.push((event, from, to));
            }
        }
    }
    if let Some(line) = tabbed(text, &quoted) {
        return Err(format!("plans.yaml has a tab on line {line}, where only spaces can be read. Fix it in a text editor first; nothing was changed"));
    }
    if documents > 1 {
        return Err(NOT_A_LIST.into());
    }
    Ok(build(text, &mut events.into_iter()))
}

/// The part of a scalar that may hold a tab: what is between its quotes, or a | or > block's
/// lines. The parser's own end can lie past the closing quote, in the comment after it.
fn literal(text: &str, style: ScalarStyle, from: usize, to: usize) -> Option<std::ops::Range<usize>> {
    let quote = match style {
        ScalarStyle::Plain => return None,
        ScalarStyle::SingleQuoted => '\'',
        ScalarStyle::DoubleQuoted => '"',
        ScalarStyle::Literal | ScalarStyle::Folded => return Some(from + text[from..to].find('\n')?..to),
    };
    let open = from + text[from..].find(quote)?;
    let mut rest = text[open + 1..].char_indices().peekable();
    while let Some((i, c)) = rest.next() {
        if c == '\\' && quote == '"' || c == quote && quote == '\'' && rest.peek().is_some_and(|n| n.1 == quote) {
            rest.next();
        } else if c == quote {
            return Some(open..open + 1 + i);
        }
    }
    None
}

/// The first line with a tab outside quotes and comments: this parser takes it, the engine's doesn't.
fn tabbed(text: &str, quoted: &[std::ops::Range<usize>]) -> Option<usize> {
    let free = |i: usize| !quoted.iter().any(|q| q.contains(&i));
    let mut at = 0;
    for (n, line) in text.split_inclusive('\n').enumerate() {
        let comment = line.match_indices('#').map(|(i, _)| i).find(|&i| free(at + i) && (i == 0 || line[..i].ends_with([' ', '\t', '\u{feff}'])));
        if line[..comment.unwrap_or(line.len())].match_indices('\t').any(|(i, _)| free(at + i)) {
            return Some(n + 1);
        }
        at += line.len();
    }
    None
}

/// The next value; None at the end of the list or map it is asked for.
fn build<'a>(text: &str, events: &mut impl Iterator<Item = (Event<'a>, usize, usize)>) -> Option<At> {
    let (event, from, mut to) = events.next()?;
    let flow = text[from..to].ends_with(['[', '{']);
    let node = match event {
        Event::Scalar(t, style, ..) => {
            to = match style {
                // The parser's own end can take in the comment after the quote.
                ScalarStyle::SingleQuoted | ScalarStyle::DoubleQuoted => literal(text, style, from, to).map_or(to, |q| q.end + 1),
                _ => from + text[from..to].trim_end().len(),
            };
            // A last line with no newline after it says the same as one with it.
            return Some(At { from, to, flow: false, node: Node::Text(t.trim_end_matches('\n').into(), style == ScalarStyle::Plain) });
        }
        Event::SequenceStart(..) => Node::List(std::iter::from_fn(|| build(text, events)).collect()),
        Event::MappingStart(..) => Node::Map(std::iter::from_fn(|| Some((build(text, events)?, build(text, events)?))).collect()),
        _ => return None,
    };
    to = match &node {
        Node::List(items) => items.last().map_or(to, |x| x.to),
        Node::Map(pairs) => pairs.last().map_or(to, |(_, v)| v.to),
        _ => to,
    };
    if flow {
        to = close(text, to);
    }
    Some(At { from, to, flow, node })
}

/// Past the bracket that closes a [ or { whose last part ends at `i`: between them are only
/// spaces, commas and comments.
fn close(text: &str, mut i: usize) -> usize {
    while let Some(c) = text[i..].chars().next() {
        match c {
            ']' | '}' => return i + 1,
            '#' => i = line_end(text, i),
            c => i += c.len_utf8(),
        }
    }
    i
}

/// Where the line `i` is on ends, before its line break.
fn line_end(text: &str, i: usize) -> usize {
    text[i..].find('\n').map_or(text.len(), |n| i + text[i..i + n].trim_end_matches('\r').len())
}

pub(crate) fn newline(text: &str) -> &'static str {
    if text.contains("\r\n") { "\r\n" } else { "\n" }
}

fn plans(root: &Option<At>) -> Result<&[At], String> {
    match root {
        None => Ok(&[]),
        Some(At { node: Node::List(items), .. }) => Ok(items),
        Some(At { node: Node::Text(t, true), .. }) if t.is_empty() => Ok(&[]),
        _ => Err(NOT_A_LIST.into()),
    }
}

/// The first plan with this id: of two, the core counts the first.
fn find(items: &[At], id: &str) -> Result<usize, String> {
    items.iter().position(|p| p.id() == Some(id)).ok_or_else(|| format!("{id} isn't in plans.yaml any more"))
}

/// One field as the owner typed it.
enum Value {
    Nothing,
    Price(f64),
    Zone(f64, f64),
    Word(String),
    Day(String),
}

impl Value {
    fn written(&self) -> String {
        match self {
            Value::Nothing => "null".into(),
            Value::Price(v) => v.to_string(),
            Value::Zone(lo, hi) => format!("[{lo}, {hi}]"),
            Value::Word(w) => word(w),
            Value::Day(d) => d.clone(),
        }
    }
    /// Whether the file says this already.
    fn is(&self, at: &At) -> bool {
        match (self, &at.node) {
            (Value::Nothing, Node::Text(..)) => at.text().is_none(),
            (Value::Price(v), Node::Text(..)) => at.price() == Some(*v),
            (Value::Price(v), Node::List(l)) => !l.is_empty() && l.iter().all(|x| x.price() == Some(*v)),
            (Value::Zone(lo, hi), Node::List(l)) if l.len() == 2 => {
                let (a, b) = (l[0].price(), l[1].price());
                (a, b) == (Some(*lo), Some(*hi)) || (a, b) == (Some(*hi), Some(*lo))
            }
            (Value::Word(w) | Value::Day(w), Node::Text(..)) => at.text() == Some(w.as_str()),
            _ => false,
        }
    }
}

/// A word as YAML: plain when it can only be read as text, else quoted (the ticker ON is no switch).
fn word(s: &str) -> String {
    let plain = s.starts_with(|c: char| c.is_ascii_alphabetic())
        && s.chars().all(|c| c.is_ascii_alphanumeric() || ".-".contains(c))
        && !["y", "n", "yes", "no", "on", "off", "true", "false", "null"].contains(&s.to_ascii_lowercase().as_str());
    if plain {
        return s.into();
    }
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' | '\\' => out.extend(['\\', c]),
            '\n' => out.push_str("\\n"),
            // Not allowed in YAML as they are, or read as a line break.
            c if c < ' ' || ('\u{7f}'..='\u{a0}').contains(&c) || "\u{2028}\u{2029}\u{feff}".contains(c) => {
                out.push_str(&format!("\\u{:04x}", c as u32))
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

/// A plan as the sheet hands it over; every level the owner's.
struct Plan {
    side: &'static str,
    fields: [(&'static str, Value); 7],
}

impl Plan {
    fn new(symbol: &str, entry: &[f64], stop: f64, target: Option<f64>, why: Option<String>, expiry: Option<String>, setup: Option<String>) -> Result<Plan, String> {
        let symbol = symbol.trim().to_ascii_uppercase();
        let ticker = symbol.len() <= 15
            && symbol.starts_with(|c: char| c.is_ascii_alphanumeric())
            && symbol.chars().all(|c| c.is_ascii_alphanumeric() || ".-".contains(c));
        if !ticker {
            return Err(format!("{symbol} isn't a ticker"));
        }
        let (lo, hi) = match entry {
            [one] => (*one, *one),
            [a, b] => (a.min(*b), a.max(*b)),
            _ => return Err("an entry is one price, or a low and a high".into()),
        };
        if [lo, hi, stop, target.unwrap_or(1.0)].iter().any(|v| !(v.is_finite() && *v > 0.0)) {
            return Err("every price is a number above 0".into());
        }
        let side = if stop < lo {
            "LONG"
        } else if stop > hi {
            "SHORT"
        } else {
            return Err("the stop is inside the entry zone".into());
        };
        if target.is_some_and(|t| if side == "LONG" { t <= hi } else { t >= lo }) {
            return Err("the target is on the stop's side of the entry".into());
        }
        let day = |d: &str| d.len() == 10 && d.bytes().enumerate().all(|(i, b)| if i == 4 || i == 7 { b == b'-' } else { b.is_ascii_digit() });
        if expiry.as_deref().is_some_and(|d| !day(d)) {
            return Err("the last day is a date like YYYY-MM-DD".into());
        }
        let words = |w: Option<String>| w.map(|w| w.trim().to_owned()).filter(|w| !w.is_empty());
        let (why, setup) = (words(why), words(setup));
        if setup.as_deref().is_some_and(|s| s.chars().count() > 40) {
            return Err("a setup is a short name, at most 40 characters".into());
        }
        Ok(Plan {
            side,
            fields: [
                ("symbol", Value::Word(symbol)),
                ("entry", if lo == hi { Value::Price(lo) } else { Value::Zone(lo, hi) }),
                ("stop", Value::Price(stop)),
                ("target", target.map_or(Value::Nothing, Value::Price)),
                ("expiry_day", expiry.map_or(Value::Nothing, Value::Day)),
                ("thesis", why.map_or(Value::Nothing, Value::Word)),
                ("setup", setup.map_or(Value::Nothing, Value::Word)),
            ],
        })
    }
    /// Whether the plan in the file says all of this.
    fn is(&self, at: &At) -> bool {
        self.fields.iter().all(|(k, v)| at.field(k).map_or(matches!(v, Value::Nothing), |a| v.is(a)))
            && at.field("side").and_then(At::text).is_none_or(|s| s.eq_ignore_ascii_case(self.side))
    }
}

/// `new` only when it reads back as the plans of `old` with `edit` made to them.
fn verified(new: String, right: impl Fn(&[At]) -> bool) -> Result<String, String> {
    match parse(&new) {
        Ok(root) if plans(&root).is_ok_and(right) => Ok(new),
        _ => Err(BY_HAND.into()),
    }
}

/// The plan as one line at the end of the list.
fn add(text: &str, id: &str, plan: &Plan) -> Result<String, String> {
    let root = parse(text)?;
    let before = plans(&root)?;
    let set = plan.fields.iter().filter(|(_, v)| !matches!(v, Value::Nothing));
    let line = format!("{{id: {id}, {}}}", set.map(|(k, v)| format!("{k}: {}", v.written())).collect::<Vec<_>>().join(", "));
    let new = match &root {
        Some(list) if list.flow => {
            let (at, comma) = before.last().map_or((list.from + 1, ""), |x| (x.to, ", "));
            format!("{}{comma}{line}{}", &text[..at], &text[at..])
        }
        _ => {
            let nl = newline(text);
            let indent = if before.is_empty() { 0 } else { column(text, root.as_ref().map_or(0, |r| r.from)) };
            let gap = if text.is_empty() || text.ends_with('\n') { "" } else { nl };
            format!("{text}{gap}{}- {line}{nl}", " ".repeat(indent))
        }
    };
    verified(new, |now| now.len() == before.len() + 1 && now[..before.len()] == *before && now.last().is_some_and(|p| p.id() == Some(id) && plan.is(p)))
}

/// How many characters stand before `i` on its line.
pub(crate) fn column(text: &str, i: usize) -> usize {
    text[text[..i].rfind('\n').map_or(0, |n| n + 1)..i].trim_start_matches('\u{feff}').chars().count()
}

/// The plan with its new values cut in; what didn't change, and the fields the sheet doesn't
/// have (trigger, invalidation…), stay as they were written. An emptied field becomes null.
fn change(text: &str, id: &str, plan: &Plan) -> Result<String, String> {
    let root = parse(text)?;
    let before = plans(&root)?;
    let i = find(before, id)?;
    let old = &before[i];
    let mut cuts: Vec<(usize, usize, String)> = Vec::new();
    let mut added = Vec::new();
    let side = Value::Word(plan.side.into());
    let turned = old.field("side").and_then(At::text).is_some_and(|s| !s.eq_ignore_ascii_case(plan.side));
    let fields = plan.fields.iter().map(|(k, v)| (*k, v)).chain(turned.then_some(("side", &side)));
    for (key, value) in fields {
        match (old.pair(key), value) {
            (Some((_, at)), _) if value.is(at) => {}
            // Two prices for two: each on its own, so a comment between them stays.
            (Some((_, At { node: Node::List(l), .. })), Value::Zone(lo, hi)) if l.len() == 2 => {
                cuts.extend([(&l[0], lo), (&l[1], hi)].map(|(at, v)| (at.from, at.to, v.to_string())));
            }
            (Some((_, at)), _) if matches!(at.node, Node::List(_)) && text[at.from..at.to].contains('#') => return Err(BY_HAND.into()),
            // "target:" with nothing after it.
            (Some((name, at)), _) if at.from == at.to => {
                let colon = name.to + text[name.to..].find(':').ok_or(BY_HAND)? + 1;
                cuts.push((colon, colon, format!(" {}", value.written())));
            }
            (Some((_, at)), _) => cuts.push((at.from, at.to, value.written())),
            (None, Value::Nothing) => {}
            (None, _) => added.push(format!("{key}: {}", value.written())),
        }
    }
    // New fields go after the stop, which every plan has: beside it, or on lines of their own.
    let (key, stop) = old.pair("stop").ok_or(BY_HAND)?;
    let (at, lead) = if old.flow {
        (stop.to, ", ".to_owned())
    } else {
        (line_end(text, stop.to), format!("{}{}", newline(text), " ".repeat(column(text, key.from))))
    };
    cuts.extend(added.into_iter().map(|a| (at, at, format!("{lead}{a}"))));
    cuts.sort_by_key(|c| c.0);
    let (mut new, mut done) = (String::new(), 0);
    for (from, to, what) in cuts {
        new += &text[done..from];
        new += &what;
        done = to;
    }
    new += &text[done..];
    let ours = |k: &At| k.text().is_some_and(|k| k == "side" || plan.fields.iter().any(|(f, _)| *f == k));
    let same = |now: &At| match (&now.node, &old.node) {
        (Node::Map(now), Node::Map(old)) => now.iter().filter(|(k, _)| !ours(k)).eq(old.iter().filter(|(k, _)| !ours(k))),
        _ => false,
    };
    verified(new, |now| {
        now.len() == before.len() && (0..now.len()).all(|j| if j == i { plan.is(&now[j]) && same(&now[j]) } else { now[j] == before[j] })
    })
}

/// The plan's lines taken out. The lines around it, comments too, stay.
fn remove(text: &str, id: &str) -> Result<String, String> {
    let root = parse(text)?;
    let before = plans(&root)?;
    let i = find(before, id)?;
    let (Some(list), at) = (&root, &before[i]) else { return Err(BY_HAND.into()) };
    let (from, to) = if list.flow {
        match (before.get(i + 1), i) {
            (Some(next), _) => (at.from, next.from),
            (None, 0) => (at.from, at.to),
            (None, _) => (before[i - 1].to, at.to),
        }
    } else {
        // From the line of its dash, which stands in the list's own column, to its last line.
        let column = column(text, list.from);
        let dash = text[..at.from].rfind(&format!("\n{}-", " ".repeat(column))).map_or(list.from - column, |n| n + 1);
        (dash, text[at.to..].find('\n').map_or(text.len(), |n| at.to + n + 1))
    };
    let new = format!("{}{}", &text[..from], &text[to..]);
    verified(new, |now| now.iter().eq(before.iter().enumerate().filter(|(j, _)| *j != i).map(|(_, p)| p)))
}

/// P-1, P-2…: one past the highest in the file and in the kept texts, so a removed plan's id,
/// which the journal remembers, never names another plan.
fn next_id<'a>(texts: impl Iterator<Item = &'a str>) -> String {
    let highest = texts
        .filter_map(|t| parse(t).ok())
        .flat_map(|root| {
            let ids = plans(&root).unwrap_or_default().iter();
            ids.filter_map(|p| p.id()?.strip_prefix("P-")?.parse::<u64>().ok()).max()
        })
        .max();
    format!("P-{}", highest.unwrap_or(0) + 1)
}

pub(crate) fn read(path: &Path) -> Result<String, String> {
    match fs::symlink_metadata(path) {
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(String::new()),
        Ok(m) if !m.is_file() => return Err("plans.yaml is a link or a folder, not a plain file. Nothing was changed".into()),
        _ => {}
    }
    let bytes = fs::read(path).map_err(refused)?;
    String::from_utf8(bytes).map_err(|_| "plans.yaml isn't UTF-8 text. Save it as UTF-8 in a text editor first; nothing was changed".into())
}

fn refused(e: std::io::Error) -> String {
    match e.kind() {
        ErrorKind::PermissionDenied => {
            let how = if cfg!(windows) {
                r#""C:\Program Files\Powerhouse\ph.exe" install in a terminal opened as administrator"#
            } else {
                "sudo /Applications/Powerhouse.app/Contents/MacOS/ph install in Terminal"
            };
            format!("this user may not change plans.yaml yet. Press Update service… on Today if it shows, or run {how} once: either hands the file to you. Then save again")
        }
        ErrorKind::NotFound => "Powerhouse's background service isn't set up on this computer yet".into(),
        _ => format!("plans.yaml: {e}"),
    }
}

/// Written into the same file, since only root can add one to its folder. The new text goes over
/// the old before the length is set, so the file is never empty on the way.
pub(crate) fn write(path: &Path, kept: &Path, old: &str, new: &str) -> Result<(), String> {
    let mut f = fs::OpenOptions::new().write(true).create(true).truncate(false).open(path).map_err(refused)?;
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_millis();
    let name = path.file_stem().unwrap_or_default().display();
    let copy = kept.join(format!("{name}-{now}.yaml")); // a few KB each, never deleted
    fs::create_dir_all(kept)
        .and_then(|()| fs::write(&copy, old))
        .map_err(|e| format!("the text before the change couldn't be kept, so nothing was changed: {e}"))?;
    f.write_all(new.as_bytes())
        .and_then(|()| f.set_len(new.len() as u64))
        .and_then(|()| f.sync_all())
        .map_err(|e| format!("plans.yaml wasn't written whole: {e}. The text before is in {}", copy.display()))
}

/// Adds (no id), changes (both) or removes (no plan) one plan; its id.
fn save(path: &Path, kept: &Path, id: Option<&str>, plan: Option<&Plan>) -> Result<String, String> {
    let old = read(path)?;
    let (id, new) = match (id, plan) {
        (Some(id), Some(plan)) => (id.to_owned(), change(&old, id, plan)?),
        (Some(id), None) => (id.to_owned(), remove(&old, id)?),
        (None, Some(plan)) => {
            let texts: Vec<String> = fs::read_dir(kept).into_iter().flatten().flatten().filter_map(|f| fs::read_to_string(f.path()).ok()).collect();
            let id = next_id(texts.iter().map(String::as_str).chain([old.as_str()]));
            let new = add(&old, &id, plan)?;
            (id, new)
        }
        (None, None) => return Err("no plan named".into()),
    };
    if new != old {
        write(path, kept, &old, &new)?;
    }
    Ok(id)
}

/// A plan's fields as the file has them, for the sheet to start from.
fn shown(text: &str, id: &str) -> Result<String, String> {
    let root = parse(text)?;
    let before = plans(&root)?;
    let plan = &before[find(before, id)?];
    let one = |at: &At| if matches!(at.node, Node::Text(..)) { Ok(at.text().map(js)) } else { Err(BY_HAND.to_string()) };
    let field = |k: &str| plan.field(k).map_or(Ok(None), one);
    let entry = match plan.field("entry") {
        Some(At { node: Node::List(l), .. }) => l.iter().map(one).collect::<Result<Vec<_>, _>>()?.into_iter().flatten().collect::<Vec<_>>().join(","),
        _ => field("entry")?.unwrap_or_default(),
    };
    Ok(object(&[
        ("symbol", field("symbol")?),
        ("entry", Some(format!("[{entry}]"))),
        ("stop", field("stop")?),
        ("target", field("target")?),
        ("why", field("thesis")?),
        ("expiry", field("expiry_day")?),
        ("setup", field("setup")?),
    ]))
}

fn file() -> PathBuf {
    data_dir().join(NAME)
}

async fn saved(window: tauri::Window, id: Option<String>, plan: Option<Plan>) -> Result<String, String> {
    main_only(window.label())?;
    let kept = window.path().app_data_dir().map_err(|e| e.to_string())?.join("plans");
    tauri::async_runtime::spawn_blocking(move || save(&file(), &kept, id.as_deref(), plan.as_ref()))
        .await
        .map_err(|e| e.to_string())?
}

/// One plan's fields as the owner wrote them, as JSON.
#[tauri::command]
pub async fn plan_read(window: tauri::Window, id: String) -> Result<String, String> {
    main_only(window.label())?;
    shown(&read(&file())?, &id)
}

/// Writes the owner's plan into plans.yaml: a new one without an id, else over the one named. Its id.
#[tauri::command]
#[allow(clippy::too_many_arguments)] // one per field of the sheet
pub async fn plan_save(
    window: tauri::Window,
    id: Option<String>,
    symbol: String,
    entry: Vec<f64>,
    stop: f64,
    target: Option<f64>,
    why: Option<String>,
    expiry: Option<String>,
    setup: Option<String>,
) -> Result<String, String> {
    let plan = Plan::new(&symbol, &entry, stop, target, why, expiry, setup)?;
    saved(window, id, Some(plan)).await
}

/// Takes one plan out of plans.yaml; the journal keeps its history.
#[tauri::command]
pub async fn plan_remove(window: tauri::Window, id: String) -> Result<String, String> {
    saved(window, Some(id), None).await
}

#[cfg(test)]
mod tests {
    use super::*;

    /// NVDA, 140.5 to 141.2, stop 137.8, target 146: the numbers are the tests' own.
    fn long() -> Plan {
        Plan::new("nvda", &[141.2, 140.5], 137.8, Some(146.0), Some("base \"breaks\"\nüber 日本 🙂".into()), Some("2026-12-31".into()), None).unwrap()
    }
    fn short(target: Option<f64>) -> Plan {
        Plan::new("ON", &[50.0], 55.0, target, None, None, None).unwrap()
    }

    const HEADER: &str = "# Your plans.\n# - {id: P-9, symbol: TICKER}\n";
    const MIXED: &str = "# mine\n- {id: P-1, symbol: NVDA, entry: [140.50, 141.20], stop: 137.80}  # tight\n\n# the swing one\n- id: P-2   # slow\n  symbol: AAPL\n  side: long\n  entry:\n    - 200  # low\n    - 201  # high\n  stop: 190  # under the shelf\n  trigger: {setup: level, level: 201}\n  thesis: |\n    - not a plan: # nor a comment\n    zweite Zeile, naïve\n# after\n- {id: P-0142, symbol: MSFT, entry: 400,\n   stop: 410, # short\n   target: 380}\n# tail\n";

    fn lines_kept(old: &str, new: &str, changed: &[&str]) {
        let mut new = new.lines();
        for l in old.lines().filter(|l| !changed.iter().any(|c| l.contains(c))) {
            assert!(new.any(|n| n == l), "{l} is gone or moved");
        }
    }

    #[test]
    fn a_new_plan_is_one_line_at_the_end_and_nothing_else_moves() {
        let line = "- {id: P-143, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8, target: 146, expiry_day: 2026-12-31, thesis: \"base \\\"breaks\\\"\\nüber 日本 🙂\"}\n";
        assert_eq!(add(MIXED, "P-143", &long()), Ok(format!("{MIXED}{line}")));
        // Only comments, nothing at all, no last newline, an indented list, Windows line ends.
        assert_eq!(add(HEADER, "P-1", &short(None)), Ok(format!("{HEADER}- {{id: P-1, symbol: \"ON\", entry: 50, stop: 55}}\n")));
        assert_eq!(add("", "P-1", &short(None)).unwrap(), "- {id: P-1, symbol: \"ON\", entry: 50, stop: 55}\n");
        assert_eq!(add("---\n  - {id: P-1}", "P-2", &short(None)).unwrap(), "---\n  - {id: P-1}\n  - {id: P-2, symbol: \"ON\", entry: 50, stop: 55}\n");
        assert_eq!(add("\u{feff}- {id: P-1}\r\n", "P-2", &short(None)).unwrap(), "\u{feff}- {id: P-1}\r\n- {id: P-2, symbol: \"ON\", entry: 50, stop: 55}\r\n");
        // A list in brackets stays one.
        assert_eq!(add("[]\n", "P-1", &short(None)).unwrap(), "[{id: P-1, symbol: \"ON\", entry: 50, stop: 55}]\n");
        assert_eq!(add("[{id: P-1}, # a\n]\n", "P-2", &short(None)).unwrap(), "[{id: P-1}, {id: P-2, symbol: \"ON\", entry: 50, stop: 55}, # a\n]\n");
    }

    #[test]
    fn an_edit_cuts_in_only_what_changed() {
        // The same levels: not one byte, so 140.50 stays 140.50.
        let same = Plan::new("NVDA", &[140.5, 141.2], 137.8, None, None, None, None).unwrap();
        assert_eq!(change(MIXED, "P-1", &same).unwrap(), MIXED);
        let new = change(MIXED, "P-1", &long()).unwrap();
        lines_kept(MIXED, &new, &["P-1,"]);
        assert!(new.contains("- {id: P-1, symbol: NVDA, entry: [140.50, 141.20], stop: 137.80, target: 146, expiry_day: 2026-12-31, thesis: \"base \\\"breaks\\\"\\nüber 日本 🙂\"}  # tight\n"), "{new}");

        // Block style: each comment, the trigger and the quoted lookalikes stay.
        let up = Plan::new("AAPL", &[200.5, 201.0], 191.0, Some(230.0), Some("- not a plan: # nor a comment\nzweite Zeile, naïve".into()), None, None).unwrap();
        let new = change(MIXED, "P-2", &up).unwrap();
        assert_eq!(new, MIXED.replace("- 200  #", "- 200.5  #").replace("stop: 190  # under the shelf\n", "stop: 191  # under the shelf\n  target: 230\n"));

        // The stop crosses the entry: side turns with it. An emptied field is null, in its place.
        let down = Plan::new("AAPL", &[200.0], 210.0, None, None, None, None).unwrap();
        assert!(change(MIXED, "P-2", &down).unwrap_err().contains("text editor")); // it would lose "# low"
        let new = change(&MIXED.replace("  # low", "").replace("  # high", ""), "P-2", &down).unwrap();
        assert!(new.contains("  side: SHORT\n  entry:\n    200\n  stop: 210  # under the shelf\n  trigger: {setup: level, level: 201}\n  thesis: null\n# after\n"), "{new}");
        let new = change(MIXED, "P-0142", &Plan::new("MSFT", &[400.0], 410.0, None, None, None, None).unwrap()).unwrap();
        assert_eq!(new, MIXED.replace("target: 380}", "target: null}"));
        assert_eq!(change("- {id: P-1, symbol: ON, target: , entry: 50, stop: 55,}", "P-1", &short(Some(40.0))).unwrap(), "- {id: P-1, symbol: ON, target: 40 , entry: 50, stop: 55,}");
        assert_eq!(change(MIXED, "P-7", &up), Err("P-7 isn't in plans.yaml any more".into()));
    }

    #[test]
    fn removing_takes_the_plans_own_lines_only() {
        let without = |a: &str, b: &str| {
            let (from, to) = (MIXED.find(a).unwrap(), MIXED.find(b).unwrap());
            format!("{}{}", &MIXED[..from], &MIXED[to..])
        };
        assert_eq!(remove(MIXED, "P-1").unwrap(), without("- {id: P-1,", "\n# the swing"));
        assert_eq!(remove(MIXED, "P-2").unwrap(), without("- id: P-2", "# after"));
        assert_eq!(remove(MIXED, "P-0142").unwrap(), without("- {id: P-0142", "# tail"));
        assert_eq!(remove("- {id: P-1}", "P-1").unwrap(), "");
        for (id, left) in [("a", "[{id: b}, {id: c}]"), ("b", "[{id: a}, {id: c}]"), ("c", "[{id: a}, {id: b}]")] {
            assert_eq!(remove("[{id: a}, {id: b}, {id: c}]", id).unwrap(), left);
        }
    }

    #[test]
    fn a_file_that_is_not_a_good_list_is_left_alone() {
        for (text, why) in [
            ("- {id: P-1, stop: 3\n- {id: P-2}\n", "a mistake on line 2"), // half-saved
            ("- id: P-1\n   stop: 3\n", "a mistake on line 2"),
            ("- id: P-1\n  thesis: \"open\n", "a mistake on line"),
            ("plans:\n  - {id: P-1}\n", "isn't a list"),
            ("just words\n", "isn't a list"),
            ("- {id: P-1}\n---\n- {id: P-2}\n", "isn't a list"),
            ("- {id: P-1}\n...\n", "text editor"), // a line after the end mark would be a second list
        ] {
            let e = add(text, "P-3", &long()).unwrap_err();
            assert!(e.contains(why), "{text:?}: {e}");
            assert!(e.contains("nothing was changed"), "{e}");
        }
        // One plan repeated by another.
        assert!(change("- &a {id: P-1, stop: 3}\n- *a\n", "P-1", &long()).is_err());
        assert!(change("- {id: P-1, entry: 50}\n", "P-1", &long()).unwrap_err().contains("text editor")); // no stop to stand beside
    }

    #[test]
    fn the_sheets_levels_are_checked_again() {
        let plan = |entry: &[f64], stop, target| Plan::new("X", entry, stop, target, None, None, None).map(|p| p.side);
        assert_eq!(plan(&[10.0, 11.0], 9.0, Some(12.0)), Ok("LONG"));
        assert_eq!(plan(&[11.0, 10.0], 12.0, Some(9.0)), Ok("SHORT"));
        assert!(plan(&[10.0, 11.0], 10.5, None).unwrap_err().contains("inside"));
        assert!(plan(&[10.0], 10.0, None).is_err());
        assert!(plan(&[10.0, 11.0], 9.0, Some(10.5)).unwrap_err().contains("stop's side"));
        assert!(plan(&[10.0], 12.0, Some(13.0)).is_err());
        for bad in [f64::NAN, f64::INFINITY, 0.0, -1.0] {
            assert!(plan(&[bad], 9.0, None).is_err());
        }
        assert!(plan(&[], 9.0, None).is_err());
        for bad in ["", "A B", "../x", "-A", "ABCDEFGHIJKLMNOP", "A\nB"] {
            assert!(Plan::new(bad, &[10.0], 9.0, None, None, None, None).is_err(), "{bad}");
        }
        assert!(Plan::new("X", &[10.0], 9.0, None, None, Some("31/12/2026".into()), None).is_err());
    }

    #[test]
    fn the_sheet_starts_from_the_files_own_words() {
        assert_eq!(shown(MIXED, "P-1").unwrap(), r#"{"symbol":"NVDA","entry":["140.50","141.20"],"stop":"137.80"}"#);
        assert_eq!(
            shown(MIXED, "P-2").unwrap(),
            r##"{"symbol":"AAPL","entry":["200","201"],"stop":"190","why":"- not a plan: # nor a comment\u000azweite Zeile, naïve"}"##
        );
        assert_eq!(shown("- {id: P-1, symbol: X, entry: 5, stop: 4, target: ~, expiry_day: 2026-12-31}", "P-1").unwrap(), r#"{"symbol":"X","entry":["5"],"stop":"4","expiry":"2026-12-31"}"#);
        assert!(shown(MIXED, "P-9").is_err());
    }

    #[test]
    fn a_setup_is_written_read_back_changed_and_cleared() {
        let plan = |setup: &str| Plan::new("NVDA", &[140.5, 141.2], 137.8, None, None, None, Some(setup.into()));
        let line = |setup: &str| format!("- {{id: P-1, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8{setup}}}\n");
        let back = |text: &str| match parse(text).unwrap().unwrap().node {
            Node::List(l) => l[0].field("setup").and_then(At::text).map(str::to_owned),
            _ => None,
        };
        assert_eq!(add("", "P-1", &plan(" breakout ").unwrap()).unwrap(), line(", setup: breakout"));
        assert_eq!(add("", "P-1", &plan("  ").unwrap()).unwrap(), line("")); // empty is no setup
        for (name, yaml) in [
            ("VCP: 2nd \"base\" # tight, it's {a}", r#""VCP: 2nd \"base\" # tight, it's {a}""#),
            ("two\nlines", r#""two\nlines""#),
            ("突破 прорыв 🙂", r#""突破 прорыв 🙂""#),
            ("no", r#""no""#), // else a switch to the core
            ("123", r#""123""#),
        ] {
            let new = add("", "P-1", &plan(name).unwrap()).unwrap();
            assert_eq!(new, line(&format!(", setup: {yaml}")));
            assert_eq!(back(&new).as_deref(), Some(name));
        }
        // Counted in letters, not bytes.
        assert!(plan(&"突".repeat(40)).is_ok());
        assert!(plan(&"a".repeat(41)).err().unwrap().contains("at most 40"));

        // Typed by hand: the sheet shows it, another field's edit leaves it, and it changes or clears alone.
        let hand = "- id: P-1\n  symbol: NVDA\n  setup: 'first pullback'  # mine\n  entry: [140.50, 141.20]\n  stop: 137.80\n  skill: VCP screen\n  trigger: {setup: level, level: 141}\n";
        assert!(shown(hand, "P-1").unwrap().contains(r#""setup":"first pullback""#));
        assert_eq!(change(hand, "P-1", &plan("first pullback").unwrap()).unwrap(), hand);
        let up = Plan::new("NVDA", &[140.5, 141.2], 138.0, None, None, None, Some("first pullback".into())).unwrap();
        assert_eq!(change(hand, "P-1", &up).unwrap(), hand.replace("137.80", "138"));
        assert_eq!(change(hand, "P-1", &plan("gap").unwrap()).unwrap(), hand.replace("'first pullback'", "gap"));
        assert_eq!(change(hand, "P-1", &plan("").unwrap()).unwrap(), hand.replace("'first pullback'", "null"));
        let flow = "- {id: P-1, symbol: NVDA, entry: [140.5, 141.2], stop: 137.8, setup: \"a \\\" # b\" # mine\n  }\n";
        assert_eq!(change(flow, "P-1", &plan("gap").unwrap()).unwrap(), flow.replace(r#""a \" # b""#, "gap"));
    }

    #[test]
    fn saving_keeps_the_text_before_and_never_reuses_an_id() {
        let dir = std::env::temp_dir().join(format!("ph-plans-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let (path, kept) = (dir.join(NAME), dir.join("app/plans"));
        assert!(save(&path, &kept, None, Some(&long())).unwrap_err().contains("isn't set up"));
        fs::create_dir_all(&dir).unwrap();
        fs::write(&path, HEADER).unwrap();
        let copies = || {
            let mut all: Vec<_> = fs::read_dir(&kept).map(|d| d.map(|f| f.unwrap().path()).collect()).unwrap_or_default();
            all.sort();
            all.iter().map(|p| fs::read_to_string(p).unwrap()).collect::<Vec<_>>()
        };
        assert_eq!(save(&path, &kept, None, Some(&long())), Ok("P-1".into()));
        let first = fs::read_to_string(&path).unwrap();
        assert!(first.starts_with(HEADER) && first.ends_with("}\n"));
        assert_eq!(copies(), [HEADER]);
        assert_eq!(save(&path, &kept, Some("P-1"), Some(&long())), Ok("P-1".into()));
        assert_eq!(copies().len(), 1); // nothing changed, nothing written
        std::thread::sleep(std::time::Duration::from_millis(2));
        assert_eq!(save(&path, &kept, Some("P-1"), None), Ok("P-1".into()));
        assert_eq!(fs::read_to_string(&path).unwrap(), HEADER); // shorter: no old tail left
        assert_eq!(copies(), [HEADER, &first]);
        assert_eq!(save(&path, &kept, None, Some(&short(None))), Ok("P-2".into()));

        let good = fs::read_to_string(&path).unwrap();
        fs::write(&path, format!("{good}- {{id: P-3\n")).unwrap();
        let (broken, n) = (fs::read_to_string(&path).unwrap(), copies().len());
        assert!(save(&path, &kept, None, Some(&long())).is_err());
        assert_eq!((fs::read_to_string(&path).unwrap(), copies().len()), (broken, n));
        fs::write(&path, b"- {id: \xff}\n").unwrap();
        assert!(save(&path, &kept, None, Some(&long())).unwrap_err().contains("UTF-8"));
        fs::remove_dir_all(&dir).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn a_link_is_refused_and_a_file_that_is_not_the_owners_says_what_to_do() {
        use std::os::unix::fs::{PermissionsExt, symlink};
        let dir = std::env::temp_dir().join(format!("ph-plans-link-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let (path, kept, other) = (dir.join(NAME), dir.join("kept"), dir.join("other"));
        fs::write(&other, HEADER).unwrap();
        symlink(&other, &path).unwrap();
        assert!(save(&path, &kept, None, Some(&long())).unwrap_err().contains("a link"));
        assert_eq!(fs::read_to_string(&other).unwrap(), HEADER);
        fs::remove_file(&path).unwrap();
        fs::write(&path, HEADER).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o444)).unwrap();
        let e = save(&path, &kept, None, Some(&long())).unwrap_err();
        assert!(e.contains("may not change plans.yaml") && e.contains("ph install"), "{e}");
        assert!(!kept.exists()); // nothing to keep: nothing was changed
        fs::remove_dir_all(&dir).unwrap();
    }
}
