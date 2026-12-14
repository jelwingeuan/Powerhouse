//! Windows: the Service entry, a kill-on-close Job Object so the core dies with phd,
//! and PowerSetRequest(SystemRequired) while phd runs. Secrets are DPAPI blobs under phd's
//! own account (NT SERVICE\Powerhouse), never machine scope; ph reaches phd over a named pipe
//! that only Administrators and SYSTEM may open.

use std::ffi::{OsStr, OsString};
use std::fs::{self, File, OpenOptions};
use std::io;
use std::iter::once;
use std::os::windows::ffi::OsStrExt;
use std::os::windows::fs::OpenOptionsExt;
use std::os::windows::io::{AsRawHandle, FromRawHandle};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::ptr::{null, null_mut};
use std::sync::OnceLock;
use std::sync::atomic::Ordering;
use std::thread::sleep;
use std::time::Duration;

use windows_service::service::{
    ServiceAccess, ServiceControl, ServiceControlAccept, ServiceExitCode, ServiceState,
    ServiceStatus, ServiceType,
};
use windows_service::service_control_handler::{
    self, ServiceControlHandlerResult, ServiceStatusHandle,
};
use windows_service::service_manager::{ServiceManager, ServiceManagerAccess};
use windows_service::{define_windows_service, service_dispatcher};
use windows_sys::Win32::Foundation::{
    CloseHandle, ERROR_ALREADY_EXISTS, ERROR_PIPE_BUSY, ERROR_PIPE_CONNECTED, GetLastError,
    INVALID_HANDLE_VALUE, LocalFree,
};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1,
};
use windows_sys::Win32::Security::Cryptography::{
    CRYPT_INTEGER_BLOB, CRYPTPROTECT_UI_FORBIDDEN, CryptProtectData, CryptUnprotectData,
};
use windows_sys::Win32::Security::{
    GetTokenInformation, SECURITY_ATTRIBUTES, TOKEN_ELEVATION, TOKEN_QUERY, TOKEN_USER,
    TokenElevation, TokenUser,
};
use windows_sys::Win32::Storage::FileSystem::{
    CreateDirectoryW, FILE_FLAG_FIRST_PIPE_INSTANCE, FlushFileBuffers, PIPE_ACCESS_DUPLEX,
    SECURITY_IDENTIFICATION,
};
use windows_sys::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation,
    SetInformationJobObject,
};
use windows_sys::Win32::System::Pipes::{
    ConnectNamedPipe, CreateNamedPipeW, DisconnectNamedPipe, GetNamedPipeServerProcessId,
    PIPE_READMODE_BYTE, PIPE_REJECT_REMOTE_CLIENTS, PIPE_TYPE_BYTE, PIPE_WAIT,
};
use windows_sys::Win32::System::Power::{
    PowerCreateRequest, PowerRequestSystemRequired, PowerSetRequest,
};
use windows_sys::Win32::System::Threading::{
    GetCurrentProcess, OpenProcessToken, POWER_REQUEST_CONTEXT_SIMPLE_STRING, REASON_CONTEXT,
    REASON_CONTEXT_0,
};

use crate::{STOP, default_data_dir, secrets, supervisor};

const NAME: &str = "Powerhouse";
const PIPE: &str = r"\\.\pipe\powerhouse-phd";
/// Administrators and SYSTEM only, so only an elevated ph can open the pipe.
const PIPE_SDDL: &str = "D:P(A;;GA;;;BA)(A;;GA;;;SY)";
pub const NEEDS_ADMIN: &str = "ph secrets needs a terminal opened with Run as administrator";
/// Set once register() returns, so the Stop handler can report StopPending.
static STATUS: OnceLock<ServiceStatusHandle> = OnceLock::new();

/// Puts phd in the Job Object (children inherit it) and holds the power request.
pub fn prepare() -> io::Result<()> {
    let job = contain_children();
    keep_awake().and(job)
}

/// Windows kills everything left in the job when phd exits and its handle closes.
fn contain_children() -> io::Result<()> {
    let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    let ok = unsafe {
        let job = CreateJobObjectW(null(), null());
        !job.is_null()
            && SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                (&raw const limits).cast(),
                size_of_val(&limits) as u32,
            ) != 0
            && AssignProcessToJobObject(job, GetCurrentProcess()) != 0
    };
    if ok {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

/// The request lasts until phd exits.
fn keep_awake() -> io::Result<()> {
    let mut reason: Vec<u16> = "Powerhouse collectors\0".encode_utf16().collect();
    let context = REASON_CONTEXT {
        Version: 0, // POWER_REQUEST_CONTEXT_VERSION
        Flags: POWER_REQUEST_CONTEXT_SIMPLE_STRING,
        Reason: REASON_CONTEXT_0 {
            SimpleReasonString: reason.as_mut_ptr(),
        },
    };
    let ok = unsafe {
        let request = PowerCreateRequest(&context);
        request != INVALID_HANDLE_VALUE && PowerSetRequest(request, PowerRequestSystemRequired) != 0
    };
    if ok {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

define_windows_service!(ffi_service_main, service_main);

/// `phd service`: hands this thread to the SCM, which calls service_main.
pub fn service() -> windows_service::Result<()> {
    service_dispatcher::start(NAME, ffi_service_main)
}

fn status(current_state: ServiceState, controls_accepted: ServiceControlAccept) -> ServiceStatus {
    ServiceStatus {
        service_type: ServiceType::OWN_PROCESS,
        current_state,
        controls_accepted,
        exit_code: ServiceExitCode::NO_ERROR,
        checkpoint: 0,
        wait_hint: Duration::ZERO,
        process_id: None,
    }
}

fn service_main(_args: Vec<OsString>) {
    let handler = |control: ServiceControl| match control {
        ServiceControl::Stop | ServiceControl::Shutdown => {
            STOP.store(true, Ordering::SeqCst);
            // Without StopPending, Stop-Service errors when the stop takes over 2 s.
            // The hint covers the core's 10 s grace.
            if let Some(handle) = STATUS.get() {
                let _ = handle.set_service_status(ServiceStatus {
                    checkpoint: 1,
                    wait_hint: Duration::from_secs(15),
                    ..status(ServiceState::StopPending, ServiceControlAccept::empty())
                });
            }
            ServiceControlHandlerResult::NoError
        }
        ServiceControl::Interrogate => ServiceControlHandlerResult::NoError,
        _ => ServiceControlHandlerResult::NotImplemented,
    };
    let Ok(handle) = service_control_handler::register(NAME, handler) else {
        return;
    };
    let _ = STATUS.set(handle);
    let accept = ServiceControlAccept::STOP | ServiceControlAccept::SHUTDOWN;
    let _ = handle.set_service_status(status(ServiceState::Running, accept));
    supervisor::run(&default_data_dir());
    let _ = handle.set_service_status(status(ServiceState::Stopped, ServiceControlAccept::empty()));
}

/// The service already runs as NT SERVICE\Powerhouse, and the core inherits it.
pub fn as_service_user(_core: &mut Command) -> io::Result<()> {
    Ok(())
}

fn wide(s: impl AsRef<OsStr>) -> Vec<u16> {
    s.as_ref().encode_wide().chain(once(0)).collect()
}

/// Runs `f` with security attributes built from SDDL, then frees the descriptor.
fn with_sddl<T>(
    sddl: &str,
    f: impl FnOnce(&SECURITY_ATTRIBUTES) -> io::Result<T>,
) -> io::Result<T> {
    let sddl = wide(sddl);
    let mut sd = null_mut();
    let ok = unsafe {
        ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            SDDL_REVISION_1,
            &mut sd,
            null_mut(),
        )
    };
    if ok == 0 {
        return Err(io::Error::last_os_error());
    }
    let sa = SECURITY_ATTRIBUTES {
        nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
        lpSecurityDescriptor: sd,
        bInheritHandle: 0,
    };
    let out = f(&sa);
    unsafe { LocalFree(sd) };
    out
}

pub fn connect(_data: &Path) -> io::Result<File> {
    for _ in 0..50 {
        // Identification only: the pipe's server can't act as this (elevated) client.
        match OpenOptions::new()
            .read(true)
            .write(true)
            .security_qos_flags(SECURITY_IDENTIFICATION)
            .open(PIPE)
        {
            Err(e) if e.raw_os_error() == Some(ERROR_PIPE_BUSY as i32) => {
                sleep(Duration::from_millis(100))
            }
            Err(e) => return Err(e),
            Ok(pipe) if served_by_phd(&pipe)? => return Ok(pipe),
            Ok(_) => {
                return Err(io::Error::other(
                    "the pipe is not served by the Powerhouse service, nothing sent",
                ));
            }
        }
    }
    Err(io::Error::other("phd is busy with another ph, try again"))
}

/// Any user may create the pipe's name while phd is down (the delayed start, a restart), so
/// ph talks only to the process the SCM runs as the Powerhouse service.
fn served_by_phd(pipe: &File) -> io::Result<bool> {
    let mut pid = 0;
    if unsafe { GetNamedPipeServerProcessId(pipe.as_raw_handle(), &mut pid) } == 0 {
        return Err(io::Error::last_os_error());
    }
    let service = ServiceManager::local_computer(None::<&str>, ServiceManagerAccess::CONNECT)
        .and_then(|m| m.open_service(NAME, ServiceAccess::QUERY_STATUS))
        .and_then(|s| s.query_status())
        .map_err(io::Error::other)?;
    Ok(service.process_id == Some(pid))
}

/// One pipe instance, created first (a squatter makes this fail, and ph then refuses the
/// squatter's pipe) and reused for every client, so the name is never free while phd runs.
pub fn serve_secrets(data: &Path) -> io::Result<()> {
    let name = wide(PIPE);
    let handle = with_sddl(PIPE_SDDL, |sa| {
        let h = unsafe {
            CreateNamedPipeW(
                name.as_ptr(),
                PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
                PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
                1,
                4096,
                4096,
                0,
                sa,
            )
        };
        if h == INVALID_HANDLE_VALUE {
            Err(io::Error::last_os_error())
        } else {
            Ok(h)
        }
    })?;
    let pipe = unsafe { File::from_raw_handle(handle) };
    loop {
        let connected = unsafe { ConnectNamedPipe(handle, null_mut()) } != 0
            || unsafe { GetLastError() } == ERROR_PIPE_CONNECTED;
        if connected {
            secrets::answer(data, &mut &pipe, true);
            unsafe { FlushFileBuffers(handle) };
        } else {
            sleep(Duration::from_millis(100));
        }
        unsafe { DisconnectNamedPipe(handle) };
    }
}

/// The SID of the account phd runs as: the service SID under the SCM.
fn own_sid() -> io::Result<String> {
    let mut token = null_mut();
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return Err(io::Error::last_os_error());
    }
    let mut buf = [0usize; 64]; // TOKEN_USER and its SID, pointer-aligned
    let mut len = 0;
    let ok = unsafe {
        GetTokenInformation(
            token,
            TokenUser,
            buf.as_mut_ptr().cast(),
            size_of_val(&buf) as u32,
            &mut len,
        )
    };
    let err = io::Error::last_os_error();
    unsafe { CloseHandle(token) };
    if ok == 0 {
        return Err(err);
    }
    let user = unsafe { &*buf.as_ptr().cast::<TOKEN_USER>() };
    let mut text = null_mut();
    if unsafe { ConvertSidToStringSidW(user.User.Sid, &mut text) } == 0 {
        return Err(io::Error::last_os_error());
    }
    let sid = unsafe {
        let n = (0..).take_while(|&i| *text.add(i) != 0).count();
        String::from_utf16_lossy(std::slice::from_raw_parts(text, n))
    };
    unsafe { LocalFree(text.cast()) };
    Ok(sid)
}

/// ph install's check: an elevated token, as Run as administrator gives.
pub fn elevated() -> bool {
    let mut token = null_mut();
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return false;
    }
    let mut elevation = TOKEN_ELEVATION::default();
    let mut len = 0;
    let ok = unsafe {
        GetTokenInformation(
            token,
            TokenElevation,
            (&raw mut elevation).cast(),
            size_of::<TOKEN_ELEVATION>() as u32,
            &mut len,
        )
    };
    unsafe { CloseHandle(token) };
    ok != 0 && elevation.TokenIsElevated != 0
}

/// <data>\secrets with a protected DACL of phd's own account and Administrators; the blobs
/// inherit it.
fn secrets_dir(data: &Path) -> io::Result<PathBuf> {
    let dir = data.join("secrets");
    let sddl = format!("D:P(A;OICI;FA;;;BA)(A;OICI;FA;;;{})", own_sid()?);
    let path = wide(&dir);
    let made = with_sddl(&sddl, |sa| {
        if unsafe { CreateDirectoryW(path.as_ptr(), sa) } != 0 {
            Ok(())
        } else {
            Err(io::Error::last_os_error())
        }
    });
    match made {
        Err(e) if e.raw_os_error() != Some(ERROR_ALREADY_EXISTS as i32) => Err(e),
        _ => Ok(dir),
    }
}

/// CryptProtectData or CryptUnprotectData in phd's own user context, no prompts.
fn dpapi(input: &[u8], protect: bool) -> io::Result<Vec<u8>> {
    let blob = CRYPT_INTEGER_BLOB {
        cbData: input.len() as u32,
        pbData: input.as_ptr().cast_mut(),
    };
    let mut out = CRYPT_INTEGER_BLOB::default();
    let ok = unsafe {
        if protect {
            CryptProtectData(
                &blob,
                null(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut out,
            )
        } else {
            CryptUnprotectData(
                &blob,
                null_mut(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut out,
            )
        }
    };
    if ok == 0 {
        return Err(io::Error::last_os_error());
    }
    let bytes = unsafe { std::slice::from_raw_parts(out.pbData, out.cbData as usize) }.to_vec();
    unsafe { LocalFree(out.pbData.cast()) };
    Ok(bytes)
}

fn blob(data: &Path, name: &str) -> PathBuf {
    data.join("secrets").join(format!("{name}.bin"))
}

pub fn secret_names(data: &Path) -> Result<Vec<String>, String> {
    let entries = match fs::read_dir(data.join("secrets")) {
        Ok(entries) => entries,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(format!("cannot list the secrets folder: {e}")),
    };
    let mut names: Vec<String> = entries
        .filter_map(|e| {
            let file = e.ok()?.file_name().into_string().ok()?;
            let name = file.strip_suffix(".bin")?;
            secrets::valid_name(name).then(|| name.to_string())
        })
        .collect();
    names.sort();
    Ok(names)
}

pub fn store_secret(data: &Path, name: &str, value: &str) -> Result<(), String> {
    let dir = secrets_dir(data).map_err(|e| format!("cannot create the secrets folder: {e}"))?;
    let sealed =
        dpapi(value.as_bytes(), true).map_err(|e| format!("cannot encrypt {name}: {e}"))?;
    let tmp = dir.join(format!("{name}.tmp"));
    fs::write(&tmp, sealed)
        .and_then(|()| fs::rename(&tmp, blob(data, name)))
        .map_err(|e| format!("cannot write {name}.bin: {e}"))
}

/// False when there was no such secret.
pub fn remove_secret(data: &Path, name: &str) -> Result<bool, String> {
    match fs::remove_file(blob(data, name)) {
        Ok(()) => Ok(true),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(format!("cannot remove {name}.bin: {e}")),
    }
}

pub fn load_secret(data: &Path, name: &str) -> Result<String, String> {
    let sealed = fs::read(blob(data, name)).map_err(|e| format!("cannot read {name}.bin: {e}"))?;
    let value = dpapi(&sealed, false).map_err(|e| format!("cannot decrypt {name}: {e}"))?;
    String::from_utf8(value).map_err(|_| "the value is not UTF-8".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dpapi_round_trip_through_the_secrets_folder() {
        let data = std::env::temp_dir().join(format!("phd-dpapi-test-{}", std::process::id()));
        fs::create_dir_all(&data).unwrap();
        let value = "ph-test-value with spaces";
        store_secret(&data, "PH_TEST_KEY", value).unwrap();

        let sealed = fs::read(blob(&data, "PH_TEST_KEY")).unwrap();
        assert!(!sealed.windows(value.len()).any(|w| w == value.as_bytes()));
        assert_eq!(secret_names(&data).unwrap(), ["PH_TEST_KEY"]);
        assert_eq!(load_secret(&data, "PH_TEST_KEY").unwrap(), value);

        assert!(remove_secret(&data, "PH_TEST_KEY").unwrap());
        assert!(!remove_secret(&data, "PH_TEST_KEY").unwrap());
        assert!(secret_names(&data).unwrap().is_empty());
        fs::remove_dir_all(&data).unwrap();
    }
}
