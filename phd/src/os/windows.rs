//! Windows: the Service entry, a kill-on-close Job Object so the core dies with phd,
//! and PowerSetRequest(SystemRequired) while phd runs.

use std::ffi::OsString;
use std::io;
use std::ptr::null;
use std::sync::OnceLock;
use std::sync::atomic::Ordering;
use std::time::Duration;

use windows_service::service::{
    ServiceControl, ServiceControlAccept, ServiceExitCode, ServiceState, ServiceStatus, ServiceType,
};
use windows_service::service_control_handler::{
    self, ServiceControlHandlerResult, ServiceStatusHandle,
};
use windows_service::{define_windows_service, service_dispatcher};
use windows_sys::Win32::Foundation::INVALID_HANDLE_VALUE;
use windows_sys::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation,
    SetInformationJobObject,
};
use windows_sys::Win32::System::Power::{
    PowerCreateRequest, PowerRequestSystemRequired, PowerSetRequest,
};
use windows_sys::Win32::System::Threading::{
    GetCurrentProcess, POWER_REQUEST_CONTEXT_SIMPLE_STRING, REASON_CONTEXT, REASON_CONTEXT_0,
};

use crate::{STOP, default_data_dir, supervisor};

const NAME: &str = "Powerhouse";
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
