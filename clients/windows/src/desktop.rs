//! Opendive desktop launcher (windowless).
//!
//! Starts the bundled Python runtime with the desktop app module, waits for
//! it, and keeps it in a Job Object so the app and its brain stop when this
//! launcher exits. No console window is shown.
#![windows_subsystem = "windows"]

use std::os::windows::io::AsRawHandle;
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{Command, ExitCode, Stdio};

use windows::core::HSTRING;
use windows::Win32::Foundation::{CloseHandle, HANDLE};
use windows::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
    SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
};
use windows::Win32::UI::WindowsAndMessaging::{MessageBoxW, MB_ICONERROR, MB_OK};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;

fn fail(text: &str) -> ExitCode {
    let title = HSTRING::from("Opendive");
    let body = HSTRING::from(text);
    unsafe {
        MessageBoxW(None, &body, &title, MB_OK | MB_ICONERROR);
    }
    ExitCode::from(1)
}

fn main() -> ExitCode {
    let exe: PathBuf = match std::env::current_exe() {
        Ok(p) => p,
        Err(e) => return fail(&format!("Opendive could not find its own location: {e}")),
    };
    let bin = exe.parent().map(|p| p.to_path_buf()).unwrap_or_default();
    let root = bin.parent().map(|p| p.to_path_buf()).unwrap_or_default();
    let python = root.join("brain").join("python").join("python.exe");
    if !python.is_file() {
        return fail(
            "Opendive could not find its bundled runtime (brain\\python\\python.exe).\nReinstall Opendive, or run the portable Opendive-v1.1-x64.exe.",
        );
    }
    let mut cmd = Command::new(&python);
    cmd.args(["-I", "-B", "-m", "opendive.cli", "desktop"])
        .current_dir(&root);
    // Old shortcuts may still pass --background; v2.5 accepted and ignored
    // (the app always launches Island-only, with no tray or hidden residency).
    if std::env::args().any(|a| a == "--background") {
        cmd.arg("--background");
    }
    cmd
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(CREATE_NO_WINDOW);
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => return fail(&format!("Opendive could not start: {e}")),
    };
    unsafe {
        // Kill the app and its brain child when this launcher exits or crashes.
        if let Ok(job) = CreateJobObjectW(None, None) {
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            let _ = SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const _,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            let _ = AssignProcessToJobObject(job, HANDLE(child.as_raw_handle() as *mut _));
            let status = child.wait();
            let _ = CloseHandle(job);
            return ExitCode::from(status.ok().and_then(|s| s.code()).unwrap_or(0) as u8);
        }
    }
    match child.wait() {
        Ok(s) => ExitCode::from(s.code().unwrap_or(0) as u8),
        Err(_) => ExitCode::from(0),
    }
}
