//! Mac: launchd's SIGTERM sets STOP, and caffeinate keeps the system awake while phd runs.
//! The core stays in phd's process group, so launchd kills it if phd dies, and runs as the
//! hidden _powerhouse user. Secrets live in the System keychain, each item readable by any
//! process running as root and by no other user, so a rebuilt phd (a new ad hoc signature)
//! keeps them; ph reaches phd over <data>/run/phd.sock.

use std::ffi::c_void;
use std::fs::{self, Permissions};
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::fs::{PermissionsExt, chown};
use std::os::unix::net::{UnixListener, UnixStream};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::ptr::null_mut;
use std::sync::atomic::Ordering;
use std::time::Duration;

use core_foundation::array::{CFArray, CFArrayRef};
use core_foundation::base::{CFTypeRef, TCFType};
use core_foundation::string::{CFString, CFStringRef};
use security_framework::base::Error;
use security_framework::item::{ItemClass, ItemSearchOptions, Limit};
use security_framework::os::macos::access::SecAccess;
use security_framework::os::macos::keychain::SecKeychain;

use crate::{STOP, secrets};

const KEYCHAIN: &str = "/Library/Keychains/System.keychain";
const SERVICE: &str = "Powerhouse";
const ITEM_NOT_FOUND: i32 = -25300; // errSecItemNotFound
const ADMIN_GID: u32 = 80; // the admin group on every Mac
pub const NEEDS_ADMIN: &str = "ph secrets needs sudo";
const GENERIC_PASSWORD: u32 = u32::from_be_bytes(*b"genp"); // kSecGenericPasswordItemClass
const SERVICE_ATTR: u32 = u32::from_be_bytes(*b"svce"); // kSecServiceItemAttr
const ACCOUNT_ATTR: u32 = u32::from_be_bytes(*b"acct"); // kSecAccountItemAttr
const USE_ONLY_UID: u32 = 1; // kSecUseOnlyUID: the ACL matches the caller's uid, not its code

#[repr(C)]
struct Attribute {
    tag: u32,
    length: u32,
    data: *const c_void,
}

#[repr(C)]
struct AttributeList {
    count: u32,
    attr: *const Attribute,
}

// The legacy keychain calls security-framework doesn't wrap.
#[link(name = "Security", kind = "framework")]
unsafe extern "C" {
    static kSecACLAuthorizationAny: CFStringRef;
    fn SecAccessCreateWithOwnerAndACL(
        uid: u32,
        gid: u32,
        owner_type: u32,
        acls: CFArrayRef,
        error: *mut *mut c_void,
    ) -> *mut c_void;
    fn SecKeychainItemCreateFromContent(
        class: u32,
        attrs: *const AttributeList,
        length: u32,
        data: *const c_void,
        keychain: CFTypeRef,
        access: CFTypeRef,
        item: *mut CFTypeRef,
    ) -> i32;
    #[cfg(test)]
    fn SecAccessCopyOwnerAndACL(
        access: CFTypeRef,
        uid: *mut u32,
        gid: *mut u32,
        owner_type: *mut u32,
        acls: *mut CFArrayRef,
    ) -> i32;
}

extern "C" fn on_sigterm(_: libc::c_int) {
    STOP.store(true, Ordering::SeqCst);
}

/// Routes SIGTERM to STOP, turns keychain prompts off and starts `caffeinate -s -w <phd pid>`,
/// which exits with phd.
pub fn prepare() -> io::Result<()> {
    let handler = on_sigterm as extern "C" fn(libc::c_int) as libc::sighandler_t;
    unsafe { libc::signal(libc::SIGTERM, handler) };
    // A daemon has nobody to answer a keychain prompt: fail at once instead of waiting.
    let no_prompts = SecKeychain::disable_user_interaction().map(std::mem::forget);
    Command::new("/usr/bin/caffeinate")
        .args(["-s", "-w", &std::process::id().to_string()])
        .spawn()?;
    no_prompts.map_err(io::Error::other)
}

fn is_root() -> bool {
    unsafe { libc::geteuid() == 0 }
}

/// ph install's check: root, as sudo makes it.
pub fn elevated() -> bool {
    is_root()
}

/// As root (the LaunchDaemon), the core runs as _powerhouse; a dev run keeps its own user.
pub fn as_service_user(core: &mut Command) -> io::Result<()> {
    if !is_root() {
        return Ok(());
    }
    let pw = unsafe { libc::getpwnam(c"_powerhouse".as_ptr()) };
    if pw.is_null() {
        return Err(io::Error::other(
            "user _powerhouse is missing, run ci/install.sh",
        ));
    }
    let (uid, gid) = unsafe { ((*pw).pw_uid, (*pw).pw_gid) };
    core.uid(uid).gid(gid);
    Ok(())
}

fn socket(data: &Path) -> PathBuf {
    data.join("run").join("phd.sock")
}

pub fn connect(data: &Path) -> io::Result<UnixStream> {
    UnixStream::connect(socket(data))
}

/// <data>/run is root:admin 0750 and the socket root:admin 0660, so only admins reach it, and
/// phd answers only root (or, in a dev run, its own user).
pub fn serve_secrets(data: &Path) -> io::Result<()> {
    let sock = socket(data);
    let dir = sock.parent().expect("socket path has a parent");
    fs::create_dir_all(dir)?;
    match fs::remove_file(&sock) {
        Err(e) if e.kind() != io::ErrorKind::NotFound => return Err(e),
        _ => {}
    }
    let listener = UnixListener::bind(&sock)?;
    if is_root() {
        for (path, mode) in [(dir, 0o750), (sock.as_path(), 0o660)] {
            chown(path, Some(0), Some(ADMIN_GID))?;
            fs::set_permissions(path, Permissions::from_mode(mode))?;
        }
    }
    let me = unsafe { libc::geteuid() };
    for conn in listener.incoming() {
        let Ok(mut conn) = conn else { continue };
        let _ = conn.set_read_timeout(Some(Duration::from_secs(5)));
        let (mut uid, mut gid) = (u32::MAX, u32::MAX);
        let known = unsafe { libc::getpeereid(conn.as_raw_fd(), &mut uid, &mut gid) } == 0;
        secrets::answer(data, &mut conn, known && (uid == 0 || uid == me));
    }
    Ok(())
}

fn system_keychain() -> Result<SecKeychain, String> {
    SecKeychain::open(KEYCHAIN).map_err(|e| format!("cannot open the System keychain: {e}"))
}

/// Powerhouse's generic passwords in the System keychain, matched without reading a value.
fn items(keychain: &SecKeychain) -> ItemSearchOptions {
    let mut q = ItemSearchOptions::new();
    q.keychains(std::slice::from_ref(keychain))
        .class(ItemClass::generic_password())
        .service(SERVICE);
    q
}

pub fn secret_names(_data: &Path) -> Result<Vec<String>, String> {
    let found = match items(&system_keychain()?)
        .load_attributes(true)
        .limit(Limit::All)
        .search()
    {
        Ok(found) => found,
        Err(e) if e.code() == ITEM_NOT_FOUND => Vec::new(),
        Err(e) => return Err(format!("cannot list the System keychain: {e}")),
    };
    let mut names: Vec<String> = found
        .iter()
        .filter_map(|item| item.simplify_dict()?.remove("acct"))
        .filter(|n| secrets::valid_name(n))
        .collect();
    names.sort();
    names.dedup();
    Ok(names)
}

/// Every item's access: the owner and the one ACL entry match uid 0 and any code, so every
/// right (read, change, delete) belongs to root processes, with no prompt, whatever their
/// signature. Not pinned to phd's ad hoc signature, which changes with each build.
fn root_only() -> Result<SecAccess, String> {
    let any = unsafe { CFString::wrap_under_get_rule(kSecACLAuthorizationAny) };
    let rights = CFArray::from_CFTypes(&[any]);
    let access = unsafe {
        SecAccessCreateWithOwnerAndACL(0, 0, USE_ONLY_UID, rights.as_concrete_TypeRef(), null_mut())
    };
    if access.is_null() {
        return Err("SecAccessCreateWithOwnerAndACL failed".into());
    }
    Ok(unsafe { SecAccess::wrap_under_create_rule(access.cast()) })
}

/// Replaces any old item with one only root can read (see root_only).
pub fn store_secret(data: &Path, name: &str, value: &str) -> Result<(), String> {
    remove_secret(data, name)?;
    let keychain = system_keychain()?;
    let access = root_only()?;
    let attrs = [(SERVICE_ATTR, SERVICE), (ACCOUNT_ATTR, name)].map(|(tag, s)| Attribute {
        tag,
        length: s.len() as u32,
        data: s.as_ptr().cast(),
    });
    let list = AttributeList {
        count: attrs.len() as u32,
        attr: attrs.as_ptr(),
    };
    let status = unsafe {
        SecKeychainItemCreateFromContent(
            GENERIC_PASSWORD,
            &list,
            value.len() as u32,
            value.as_ptr().cast(),
            keychain.as_CFTypeRef(),
            access.as_CFTypeRef(),
            null_mut(),
        )
    };
    if status != 0 {
        let e = Error::from_code(status);
        return Err(format!("cannot save {name} in the System keychain: {e}"));
    }
    Ok(())
}

/// False when there was no such secret.
pub fn remove_secret(_data: &Path, name: &str) -> Result<bool, String> {
    match items(&system_keychain()?).account(name).delete() {
        Ok(()) => Ok(true),
        Err(e) if e.code() == ITEM_NOT_FOUND => Ok(false),
        Err(e) => Err(format!(
            "cannot remove {name} from the System keychain: {e}"
        )),
    }
}

pub fn load_secret(_data: &Path, name: &str) -> Result<String, String> {
    let (value, _) = system_keychain()?
        .find_generic_password(SERVICE, name)
        .map_err(|e| format!("keychain error {}: {e}", e.code()))?;
    String::from_utf8(value.to_vec()).map_err(|_| "the value is not UTF-8".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn secrets_get_an_access_for_root_alone_and_any_code() {
        let access = root_only().unwrap();
        let (mut uid, mut gid, mut owner_type, mut acls) =
            (u32::MAX, u32::MAX, 0, std::ptr::null());
        let status = unsafe {
            SecAccessCopyOwnerAndACL(
                access.as_CFTypeRef(),
                &mut uid,
                &mut gid,
                &mut owner_type,
                &mut acls,
            )
        };
        assert_eq!(status, 0);
        assert_eq!((uid, owner_type), (0, USE_ONLY_UID)); // the uid alone decides
        assert!(!acls.is_null());
        let acls: CFArray<CFString> = unsafe { CFArray::wrap_under_create_rule(acls) };
        let rights: Vec<String> = acls.iter().map(|r| r.to_string()).collect();
        assert_eq!(rights, ["ACLAuthorizationAny"]);
    }
}
