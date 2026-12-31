//! Desktop shell: one window, and the Python core service as a child process.
//!
//! The shell starts the core on a random localhost port with a fresh token,
//! hands {port, token} to the UI through `core_info`. The core watches our pid:
//! when we are gone, crashed or closed, it stops what it started and exits.

use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::{Arc, Condvar, Mutex};
use std::time::Duration;

use serde::Serialize;
use tauri::Manager;

#[derive(Clone, Serialize)]
struct CoreInfo {
    port: u16,
    token: String,
}

#[derive(Default)]
struct CoreSlot {
    info: Option<Result<CoreInfo, String>>,
}

type Shared = Arc<(Mutex<CoreSlot>, Condvar)>;

struct CoreState {
    slot: Shared,
}

/// The core's folder and its Python: beside the program when packed (tools/pack.py), else the repository's.
fn core_dir() -> (PathBuf, PathBuf, bool) {
    if let Some(dir) = std::env::current_exe().ok().and_then(|p| p.parent().map(|d| d.join("core"))) {
        let python = dir.join("python").join("python.exe");
        if python.exists() {
            return (dir, python, true);
        }
    }
    let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..").join("core");
    let python = dir.join(".venv").join("Scripts").join("python.exe");
    (dir, python, false)
}

/// Everything the program keeps is in `data` beside the core: the folder of the program can be copied as it is.
fn data_dir() -> PathBuf {
    let (core, _, _) = core_dir();
    core.parent().map(|d| d.join("data")).unwrap_or_else(|| core.join("data"))
}

fn new_token() -> String {
    let mut buf = [0u8; 24];
    getrandom::fill(&mut buf).expect("os random");
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

fn report(slot: &Shared, info: Result<CoreInfo, String>) {
    let (lock, cv) = &**slot;
    lock.lock().unwrap().info = Some(info);
    cv.notify_all();
}

fn start_core(slot: Shared) -> Result<(), String> {
    let (dir, python, _) = core_dir();
    if !python.exists() {
        return Err(format!("core python not found: {}", python.display()));
    }
    let data = data_dir();
    std::fs::create_dir_all(&data).map_err(|e| format!("cannot write to {}: {e}", data.display()))?;
    let token = new_token();
    let mut cmd = Command::new(&python);
    cmd.current_dir(&dir)
        .args(["-m", "forgehub_core", "--port", "0", "--token", &token])
        .arg("--parent-pid")
        .arg(std::process::id().to_string())
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit());
    cmd.arg("--data-dir").arg(data);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let mut child = cmd.spawn().map_err(|e| format!("cannot start core: {e}"))?;
    let stdout = child.stdout.take().unwrap();
    std::thread::spawn(move || {
        let mut reported = false;
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            if reported {
                continue; // keep draining so the core never blocks on a full pipe
            }
            if let Some(port) = line.strip_prefix("FORGEHUB_READY port=") {
                let info = port
                    .trim()
                    .parse::<u16>()
                    .map(|port| CoreInfo { port, token: token.clone() })
                    .map_err(|e| format!("bad ready line: {e}"));
                report(&slot, info);
                reported = true;
            }
        }
        if !reported {
            report(&slot, Err("core exited before it was ready".into()));
        }
    });
    Ok(())
}

#[tauri::command]
fn core_info(state: tauri::State<'_, CoreState>) -> Result<CoreInfo, String> {
    let (lock, cv) = &*state.slot;
    let guard = lock.lock().unwrap();
    let (guard, _) = cv
        .wait_timeout_while(guard, Duration::from_secs(30), |s| s.info.is_none())
        .unwrap();
    guard
        .info
        .clone()
        .unwrap_or_else(|| Err("core did not start within 30 s".into()))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // What the window remembers (layout, texts being written) belongs to the program's folder too.
    if core_dir().2 {
        // SAFETY: nothing else runs yet, no other thread reads the environment.
        unsafe { std::env::set_var("WEBVIEW2_USER_DATA_FOLDER", data_dir().join("window")); }
    }
    let app = tauri::Builder::default()
        // Must be the first plugin: a second launch just focuses the open window.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            // A screen with less room than the usual window size gets it over the whole screen.
            if let Some(w) = app.get_webview_window("main") {
                if let Ok(Some(m)) = w.primary_monitor() {
                    let room = m.size().to_logical::<f64>(m.scale_factor());
                    if room.width < 1640.0 || room.height < 1040.0 {
                        let _ = w.maximize();
                    }
                }
            }
            let slot: Shared = Arc::new((Mutex::new(CoreSlot::default()), Condvar::new()));
            if let Err(e) = start_core(slot.clone()) {
                report(&slot, Err(e));
            }
            app.manage(CoreState { slot });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![core_info])
        .build(tauri::generate_context!())
        .expect("error while building tauri application");

    app.run(|_, _| {});
}
