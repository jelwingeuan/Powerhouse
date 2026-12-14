//! ph secrets set, list and rm, and ph exception grant, revoke and list. A value crosses only the admin-only local socket (a Unix
//! socket on Mac, a named pipe on Windows) and phd stores it itself: the System keychain on
//! Mac, a DPAPI blob under phd's own account on Windows. Nothing here logs a value.

use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering;

use crate::{RESTART, exceptions, log, os};

const MAX_FIELDS: u8 = 3;
const MAX_FIELD: usize = 64 * 1024;
const MAX_VALUE: usize = 4096;

/// ^[A-Z][A-Z0-9_]{1,63}$, so a name is also a safe env var and file name.
pub fn valid_name(name: &str) -> bool {
    let b = name.as_bytes();
    (2..=64).contains(&b.len())
        && b[0].is_ascii_uppercase()
        && b[1..]
            .iter()
            .all(|c| c.is_ascii_uppercase() || c.is_ascii_digit() || *c == b'_')
}

/// One message: a field count byte, then each field as a u32 big-endian length and its bytes.
pub fn write_msg(w: &mut impl Write, fields: &[&[u8]]) -> io::Result<()> {
    let mut buf = vec![fields.len() as u8];
    for f in fields {
        buf.extend((f.len() as u32).to_be_bytes());
        buf.extend(*f);
    }
    w.write_all(&buf)?;
    w.flush()
}

pub fn read_msg(r: &mut impl Read) -> io::Result<Vec<Vec<u8>>> {
    let bad = |what: &str| io::Error::new(io::ErrorKind::InvalidData, what.to_string());
    let mut count = [0u8];
    r.read_exact(&mut count)?;
    if count[0] > MAX_FIELDS {
        return Err(bad("too many fields"));
    }
    (0..count[0])
        .map(|_| {
            let mut len = [0u8; 4];
            r.read_exact(&mut len)?;
            let len = u32::from_be_bytes(len) as usize;
            if len > MAX_FIELD {
                return Err(bad("field too long"));
            }
            let mut field = vec![0u8; len];
            r.read_exact(&mut field)?;
            Ok(field)
        })
        .collect()
}

/// ph's side: sends one request to phd and returns its reply text, or phd's error.
pub fn request(data: &Path, fields: &[&[u8]]) -> Result<String, String> {
    let mut conn = os::connect(data).map_err(|e| match e.kind() {
        io::ErrorKind::NotFound | io::ErrorKind::ConnectionRefused => {
            "phd is not running (install or start the service first)".to_string()
        }
        io::ErrorKind::PermissionDenied => os::NEEDS_ADMIN.to_string(),
        _ => format!("cannot reach phd: {e}"),
    })?;
    let reply = write_msg(&mut conn, fields)
        .and_then(|()| read_msg(&mut conn))
        .map_err(|e| format!("lost the connection to phd: {e}"))?;
    match reply.as_slice() {
        [status, text] => {
            let text = String::from_utf8_lossy(text).into_owned();
            if status == b"ok" { Ok(text) } else { Err(text) }
        }
        _ => Err("phd sent a malformed reply".into()),
    }
}

/// phd's side: reads one request and writes the reply. `admin` is false when the OS says the
/// peer may not manage secrets (a Mac peer that is not root).
pub fn answer(data: &Path, conn: &mut (impl Read + Write), admin: bool) {
    let reply = match read_msg(conn) {
        Err(e) => Err(format!("bad request: {e}")),
        Ok(_) if !admin => Err(os::NEEDS_ADMIN.to_string()),
        Ok(req) => handle(data, &req),
    };
    let _ = match &reply {
        Ok(text) => write_msg(conn, &[b"ok", text.as_bytes()]),
        Err(e) => write_msg(conn, &[b"error", e.as_bytes()]),
    };
}

fn handle(data: &Path, req: &[Vec<u8>]) -> Result<String, String> {
    let name = |b: &[u8]| {
        std::str::from_utf8(b)
            .ok()
            .filter(|n| valid_name(n))
            .map(str::to_string)
            .ok_or("invalid secret name: use A-Z, 0-9 and _, starting with a letter, 2 to 64 long")
    };
    match req {
        [op] if op == b"list" => Ok(os::secret_names(data)?.join("\n")),
        [op, n, value] if op == b"set" => {
            let n = name(n)?;
            let value = std::str::from_utf8(value)
                .ok()
                .filter(|v| !v.is_empty() && v.len() <= MAX_VALUE && !v.contains('\0'))
                .ok_or("the value must be 1 to 4096 bytes of text")?;
            os::store_secret(data, &n, value)?;
            changed(data, &format!("secret {n} set by ph, restarting the core"));
            Ok(format!("{n} saved, the core restarts with it"))
        }
        [op, n] if op == b"rm" => {
            let n = name(n)?;
            if !os::remove_secret(data, &n)? {
                return Err(format!("no secret {n}"));
            }
            changed(
                data,
                &format!("secret {n} removed by ph, restarting the core"),
            );
            Ok(format!("{n} removed, the core restarts without it"))
        }
        [op] if op == b"exceptions" => Ok(exceptions::list(data)?
            .iter()
            .map(|(n, at)| format!("{n} granted {at}"))
            .collect::<Vec<_>>()
            .join("\n")),
        [op, n] if op == b"grant" => {
            let n = String::from_utf8_lossy(n);
            exceptions::grant(data, &n, &crate::utc_now())?;
            changed(
                data,
                &format!("exception {n} granted by ph, restarting the core"),
            );
            Ok(format!("{n} granted, the core restarts with it"))
        }
        [op, n] if op == b"revoke" => {
            let n = String::from_utf8_lossy(n);
            if !exceptions::revoke(data, &n)? {
                return Err(format!("no exception {n}"));
            }
            changed(
                data,
                &format!("exception {n} revoked by ph, restarting the core"),
            );
            Ok(format!("{n} revoked, the core restarts without it"))
        }
        _ => Err("unknown request".into()),
    }
}

fn changed(data: &Path, msg: &str) {
    let _ = log(data, msg);
    RESTART.store(true, Ordering::SeqCst);
}

/// Every stored secret phd can read, for the core's env. One it can't read is logged by name.
pub fn load_all(data: &Path) -> Vec<(String, String)> {
    let names = os::secret_names(data).unwrap_or_else(|e| {
        let _ = log(data, &format!("cannot list secrets: {e}"));
        Vec::new()
    });
    names
        .into_iter()
        .filter_map(|n| match os::load_secret(data, &n) {
            Ok(value) => Some((n, value)),
            Err(e) => {
                let _ = log(data, &format!("cannot read secret {n}: {e}"));
                None
            }
        })
        .collect()
}

/// The socket's accept loop, on its own thread for phd's lifetime.
pub fn serve(data: PathBuf) {
    if let Err(e) = os::serve_secrets(&data) {
        let _ = log(&data, &format!("secrets socket failed: {e}"));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn names_follow_the_contract() {
        for ok in [
            "SEC_USER_AGENT",
            "FMP_API_KEY",
            "PH_TEST_KEY",
            "A1",
            &"A".repeat(64),
        ] {
            assert!(valid_name(ok), "{ok}");
        }
        let long = "A".repeat(65);
        for bad in [
            "",
            "A",
            "fmp_api_key",
            "1ABC",
            "_ABC",
            "A-B",
            "A B",
            "../X",
            "ÄB",
            &long,
        ] {
            assert!(!valid_name(bad), "{bad}");
        }
    }

    #[test]
    fn messages_round_trip_and_reject_bad_frames() {
        let mut wire = Vec::new();
        write_msg(&mut wire, &[b"set", b"PH_TEST_KEY", b"v a l\n"]).unwrap();
        write_msg(&mut wire, &[b"list"]).unwrap();
        write_msg(&mut wire, &[]).unwrap();
        let mut r = Cursor::new(&wire);
        let set: Vec<Vec<u8>> = vec![b"set".into(), b"PH_TEST_KEY".into(), b"v a l\n".into()];
        assert_eq!(read_msg(&mut r).unwrap(), set);
        assert_eq!(read_msg(&mut r).unwrap(), vec![b"list".to_vec()]);
        assert!(read_msg(&mut r).unwrap().is_empty());
        assert_eq!(
            read_msg(&mut r).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );

        let cut = read_msg(&mut Cursor::new(&wire[..32])).unwrap_err().kind(); // 1 byte short
        assert_eq!(cut, io::ErrorKind::UnexpectedEof);
        let huge = [&[1u8][..], &(MAX_FIELD as u32 + 1).to_be_bytes()].concat();
        let kind = read_msg(&mut Cursor::new(huge)).unwrap_err().kind();
        assert_eq!(kind, io::ErrorKind::InvalidData);
        let kind = read_msg(&mut Cursor::new([MAX_FIELDS + 1]))
            .unwrap_err()
            .kind();
        assert_eq!(kind, io::ErrorKind::InvalidData);
    }
}
