//! Opendive portable launcher (single file, windowless).
//!
//! The release build appends a zip of the app folder (bin, brain, assets) to
//! this executable, followed by a 16-byte footer: the zip length (u64 LE) and
//! the magic `ODPORT1\0`. On first run the zip is extracted to
//! `%LOCALAPPDATA%\Opendive\portable\<tag>`; later runs reuse that folder.
//! Then the bundled Python starts the desktop app, kept in a Job Object so it
//! stops when this launcher exits. No console window is shown.
#![windows_subsystem = "windows"]

use std::fs::{self, File};
use std::io::{Cursor, Read, Seek, SeekFrom, Write};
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
const MAGIC: &[u8; 8] = b"ODPORT1\0";

fn fail(text: &str) -> ExitCode {
    let title = HSTRING::from("Opendive");
    let body = HSTRING::from(text);
    unsafe {
        MessageBoxW(None, &body, &title, MB_OK | MB_ICONERROR);
    }
    ExitCode::from(1)
}

fn payload() -> Result<(Vec<u8>, String), String> {
    let exe = std::env::current_exe().map_err(|e| format!("cannot find this program: {e}"))?;
    let mut file = File::open(&exe).map_err(|e| format!("cannot open this program: {e}"))?;
    let len = file.metadata().map_err(|e| e.to_string())?.len();
    if len < 16 {
        return Err("this file has no embedded app payload".into());
    }
    file.seek(SeekFrom::End(-16)).map_err(|e| e.to_string())?;
    let mut footer = [0u8; 16];
    file.read_exact(&mut footer).map_err(|e| e.to_string())?;
    if &footer[8..16] != MAGIC {
        return Err("this file has no embedded app payload".into());
    }
    let zip_len = u64::from_le_bytes(footer[0..8].try_into().unwrap());
    if zip_len == 0 || zip_len + 16 > len {
        return Err("the embedded app payload is damaged".into());
    }
    file.seek(SeekFrom::Start(len - 16 - zip_len)).map_err(|e| e.to_string())?;
    let mut data = vec![0u8; zip_len as usize];
    file.read_exact(&mut data).map_err(|e| e.to_string())?;
    let mut tag = 0u64;
    for b in &data[..data.len().min(8)] {
        tag = tag.wrapping_mul(131).wrapping_add(*b as u64);
    }
    let tag = format!("{zip_len:x}-{tag:x}");
    Ok((data, tag))
}

fn extract(data: &[u8], dest: &PathBuf) -> Result<(), String> {
    let reader = Cursor::new(data);
    let mut archive = zip::ZipArchive::new(reader).map_err(|e| format!("bad payload: {e}"))?;
    fs::create_dir_all(dest).map_err(|e| e.to_string())?;
    for i in 0..archive.len() {
        let mut entry = archive.by_index(i).map_err(|e| e.to_string())?;
        let rel = entry.enclosed_name().ok_or_else(|| "unsafe path in payload".to_string())?.to_path_buf();
        let out = dest.join(rel);
        if entry.is_dir() {
            fs::create_dir_all(&out).map_err(|e| e.to_string())?;
            continue;
        }
        if let Some(parent) = out.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        let mut f = File::create(&out).map_err(|e| e.to_string())?;
        std::io::copy(&mut entry, &mut f).map_err(|e| e.to_string())?;
        let _ = f.flush();
    }
    Ok(())
}

fn main() -> ExitCode {
    let (data, tag) = match payload() {
        Ok(v) => v,
        Err(e) => return fail(&format!("Opendive portable could not start: {e}")),
    };
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir);
    let target = base.join("Opendive").join("portable").join(&tag);
    let marker = target.join(".ready");
    if !marker.is_file() {
        if let Err(e) = extract(&data, &target) {
            return fail(&format!("Opendive could not unpack its files into {}:\n{e}", target.display()));
        }
        let _ = fs::write(&marker, b"ok");
    }
    let python = target.join("brain").join("python").join("python.exe");
    if !python.is_file() {
        return fail("Opendive portable is missing its runtime after unpacking. Run the file again.");
    }
    let mut cmd = Command::new(&python);
    cmd.args(["-I", "-B", "-m", "opendive.cli", "desktop"])
        .current_dir(&target);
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
