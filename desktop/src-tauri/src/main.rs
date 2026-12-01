// Snowlit desktop app: an OS webview window around the local Snowlit server.
//
// The app is the server: it starts the packaged server (desktop/sidecar, `snowlit.desktop`) on the configured
// port, waits for /api/health, then shows the same UI a browser tab or the extension gets. If a Snowlit server
// already answers on that port (e.g. `snowlit` in a terminal) it is used instead and left running on quit.
// The server reads its own settings (config.py); this file never parses the config or localized text.
//
// The server we start stops when its stdin closes. We hold that pipe, so quitting, a crash or a force-quit all
// end it; on a normal quit we close the pipe and give it a few seconds before killing it.
//
// Updates (tauri-plugin-updater): the page decides when to look (Snowlit's `update_check` setting) and calls
// update_check / update_download / update_install. The app reads GitHub's latest.json, downloads the new build,
// checks its signature against the public key in tauri.conf.json, stops the server and restarts into it.
// Copies that can't replace themselves (a .deb, the Windows portable zip, an app run from its disk image) only
// learn that a new version exists.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use tauri::webview::{DownloadEvent, NewWindowResponse, PageLoadEvent};
use tauri::{AppHandle, Manager, RunEvent, State, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
use tauri_plugin_updater::{Update, UpdaterExt};

const START_TIMEOUT: Duration = Duration::from_secs(90); // first launch after install is slow (OS scans the binary)
const STOP_GRACE: Duration = Duration::from_secs(5);
const RELEASES: &str = "https://github.com/jaein4722/snowlit/releases/latest";

#[derive(Default)]
struct Server {
    child: Mutex<Option<(Child, Option<ChildStdin>)>>, // only a server this app started
    origin: Arc<Mutex<Option<String>>>,                // e.g. "http://127.0.0.1:8765"
}

#[derive(Default)]
struct Updates(Mutex<Option<(Update, Option<Vec<u8>>)>>); // the update found, and its download once done

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Server::default())
        .manage(Updates::default())
        .invoke_handler(tauri::generate_handler![update_check, update_download, update_install])
        .setup(|app| {
            let origin = app.state::<Server>().origin.clone();
            let (loaded_tx, loaded_rx) = mpsc::channel::<()>();
            let loaded_tx = Mutex::new(Some(loaded_tx));
            let nav_origin = origin.clone();
            let handle = app.handle().clone();
            let win = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Snowlit")
                .inner_size(1280.0, 860.0)
                .min_inner_size(720.0, 480.0)
                // Let the page handle dropped PDFs itself (the library's upload drop zone).
                .disable_drag_drop_handler()
                .on_page_load(move |_w, p| {
                    if matches!(p.event(), PageLoadEvent::Finished) {
                        if let Some(tx) = loaded_tx.lock().unwrap().take() {
                            let _ = tx.send(());
                        }
                    }
                })
                // Stay on the splash page or the server; anything else opens in the default browser.
                .on_navigation(move |url| {
                    if is_inside(url, nav_origin.lock().unwrap().as_deref()) {
                        return true;
                    }
                    open_outside(url);
                    false
                })
                // target="_blank" links and window.open() go to the default browser. A blank popup (the ChatGPT
                // sign-in opens one first, then sets its address) is refused, so the page falls back to
                // window.open(url). That second call comes after an awaited request, outside the click; WebKit
                // still lets it through (checked on macOS), and the page also shows a link.
                .on_new_window(|url, _features| {
                    open_outside(&url);
                    NewWindowResponse::Deny
                })
                .on_download(move |_w, event| match event {
                    DownloadEvent::Requested { destination, .. } => {
                        if let Some(dir) = handle.path().download_dir().ok() {
                            let name = destination.file_name().map(|n| n.to_owned()).unwrap_or_else(|| "download".into());
                            *destination = unique_path(&dir, Path::new(&name));
                        }
                        true
                    }
                    DownloadEvent::Finished { path: Some(path), success: true, .. } => {
                        let _ = tauri_plugin_opener::reveal_item_in_dir(path);
                        true
                    }
                    _ => true,
                })
                .build()?;
            fit_to_screen(&win);
            let app = app.handle().clone();
            std::thread::spawn(move || {
                let _ = loaded_rx.recv_timeout(Duration::from_secs(5)); // splash ready for messages
                start(&app, &win);
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the Snowlit app");

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            stop(app);
        }
    });
}

fn start(app: &AppHandle, win: &WebviewWindow) {
    let log_path = app.path().app_log_dir().map(|d| d.join("server.log")).unwrap_or_else(|_| std::env::temp_dir().join("snowlit-server.log"));
    let Some(mut cmd) = server_command(app) else {
        show(win, "desktop.missing", json!({}), "");
        return;
    };
    let _ = fs::create_dir_all(log_path.parent().unwrap_or(Path::new(".")));
    let log = File::create(&log_path).ok();
    let detail = log_path.display().to_string();
    cmd.stdin(Stdio::piped()).stdout(Stdio::piped());
    cmd.stderr(log.as_ref().and_then(|f| f.try_clone().ok()).map(Stdio::from).unwrap_or_else(Stdio::null));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: the server is a console program
    }
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => {
            show(win, "desktop.failed", json!({}), &format!("{e}\n{detail}"));
            return;
        }
    };
    let stdin = child.stdin.take();
    let mut out = BufReader::new(child.stdout.take().expect("piped stdout"));
    let mut first = String::new();
    let _ = out.read_line(&mut first);
    // Keep draining stdout into the log so the server never blocks on a full pipe.
    let mut sink = log.as_ref().and_then(|f| f.try_clone().ok());
    std::thread::spawn(move || {
        let mut buf = [0u8; 4096];
        while let Ok(n) = out.read(&mut buf) {
            if n == 0 {
                break;
            }
            if let Some(f) = sink.as_mut() {
                let _ = f.write_all(&buf[..n]);
            }
        }
    });
    let msg: Value = serde_json::from_str(first.trim()).unwrap_or(Value::Null);
    let event = msg["event"].as_str().unwrap_or("");
    let url = msg["url"].as_str().unwrap_or("").to_string();
    let token = msg["token"].as_str().unwrap_or("").to_string();
    match event {
        "running" => {
            let _ = child.wait(); // the probe exits by itself; the other server stays as it is
            open_ui(app, win, &url, &token);
        }
        "starting" => {
            *app.state::<Server>().child.lock().unwrap() = Some((child, stdin));
            let deadline = Instant::now() + START_TIMEOUT;
            loop {
                if healthy(&url) {
                    open_ui(app, win, &url, &token);
                    return;
                }
                if exited(app) {
                    show(win, "desktop.failed", json!({}), &detail);
                    return;
                }
                if Instant::now() > deadline {
                    show(win, "desktop.timeout", json!({ "seconds": START_TIMEOUT.as_secs() }), &detail);
                    return;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        }
        "busy" => {
            let _ = child.wait();
            show(win, "desktop.busy", json!({ "port": msg["port"] }), msg["config"].as_str().unwrap_or(""));
        }
        "error" if msg["reason"] == "hostNeedsToken" => {
            let _ = child.wait();
            show(win, "desktop.hostNeedsToken", json!({ "host": msg["host"] }), "");
        }
        _ => {
            let _ = child.wait();
            show(win, "desktop.failed", json!({}), &detail);
        }
    }
}

/// The packaged server inside the app, or for development SNOWLIT_DESKTOP_SERVER (an executable) or
/// SNOWLIT_DESKTOP_PYTHON (a Python with snowlit installed, run as `python -m snowlit.desktop`).
fn server_command(app: &AppHandle) -> Option<Command> {
    let mut cmd = if let Some(py) = std::env::var_os("SNOWLIT_DESKTOP_PYTHON") {
        let mut c = Command::new(py);
        c.args(["-m", "snowlit.desktop"]);
        c
    } else {
        let exe = match std::env::var_os("SNOWLIT_DESKTOP_SERVER") {
            Some(p) => PathBuf::from(p),
            None => {
                let name = if cfg!(windows) { "snowlit-server.exe" } else { "snowlit-server" };
                let bundled = app.path().resource_dir().ok()?.join("snowlit-server").join(name);
                // `tauri dev` on macOS doesn't copy bundle.macOS.files: use the sidecar build directly.
                #[cfg(debug_assertions)]
                let bundled = if bundled.is_file() {
                    bundled
                } else {
                    Path::new(env!("CARGO_MANIFEST_DIR")).join("../out/sidecar/snowlit-server").join(name)
                };
                bundled
            }
        };
        if !exe.is_file() {
            return None;
        }
        Command::new(exe)
    };
    if cfg!(not(windows)) {
        cmd.arg("--login-path"); // apps opened from Finder/the Dock get a bare PATH; CLI providers need the user's
    }
    Some(cmd)
}

fn open_ui(app: &AppHandle, win: &WebviewWindow, url: &str, token: &str) {
    let Ok(mut u) = Url::parse(url) else {
        show(win, "desktop.failed", json!({}), url);
        return;
    };
    *app.state::<Server>().origin.lock().unwrap() = Some(u.origin().ascii_serialization());
    if !token.is_empty() {
        u.query_pairs_mut().append_pair("token", token); // the UI stores it and drops it from the address
    }
    let _ = win.navigate(u);
}

fn show(win: &WebviewWindow, key: &str, vars: Value, detail: &str) {
    let _ = win.eval(format!("window.snowlitShow({}, {}, {}, true)", json!(key), vars, json!(detail)));
}

fn is_inside(url: &Url, origin: Option<&str>) -> bool {
    match url.scheme() {
        "tauri" | "about" | "blob" | "data" => true, // splash page (macOS/Linux), in-page objects
        _ if url.host_str() == Some("tauri.localhost") => true, // splash page (Windows)
        _ => origin.is_some_and(|o| url.origin().ascii_serialization() == o),
    }
}

fn open_outside(url: &Url) {
    #[cfg(debug_assertions)]
    eprintln!("snowlit-desktop: open outside {url}");
    if matches!(url.scheme(), "http" | "https" | "mailto") {
        if let Err(e) = tauri_plugin_opener::open_url(url.as_str(), None::<&str>) {
            eprintln!("snowlit-desktop: could not open {url}: {e}");
        }
    }
}

fn unique_path(dir: &Path, name: &Path) -> PathBuf {
    let first = dir.join(name);
    if !first.exists() {
        return first;
    }
    let stem = name.file_stem().and_then(|s| s.to_str()).unwrap_or("download");
    let ext = name.extension().and_then(|s| s.to_str()).map(|e| format!(".{e}")).unwrap_or_default();
    (1..1000).map(|i| dir.join(format!("{stem} ({i}){ext}"))).find(|p| !p.exists()).unwrap_or(first)
}

/// GET /api/health answers 200 {"ok": true} (or 401 when the server wants a token). Plain HTTP/1.0 over a
/// TCP socket: one request every 100 ms while starting, nothing afterwards.
fn healthy(url: &str) -> bool {
    let Ok(u) = Url::parse(url) else { return false };
    let (Some(host), Some(port)) = (u.host_str(), u.port_or_known_default()) else { return false };
    let Some(addr) = (host, port).to_socket_addrs().ok().and_then(|mut a| a.next()) else { return false };
    let Ok(mut s) = TcpStream::connect_timeout(&addr, Duration::from_millis(500)) else { return false };
    let _ = s.set_read_timeout(Some(Duration::from_secs(2)));
    let req = format!("GET /api/health HTTP/1.0\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n");
    if s.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut resp = String::new();
    let _ = s.read_to_string(&mut resp);
    let status = resp.split_whitespace().nth(1).unwrap_or("");
    status == "401" || (status == "200" && resp.contains("\"ok\":true"))
}

/// Keep the window inside the screen's work area: 1280x860 is taller than a 1080p laptop at 150 % scaling
/// (1280x720 points), which would push the bottom of the page, and the update notice, off screen.
fn fit_to_screen(win: &WebviewWindow) {
    let Ok(Some(m)) = win.current_monitor() else { return };
    let area = m.work_area().size.to_logical::<f64>(m.scale_factor());
    let Ok(size) = win.inner_size() else { return };
    let size = size.to_logical::<f64>(m.scale_factor());
    let (w, h) = (size.width.min(area.width * 0.94), size.height.min(area.height * 0.92));
    if (w, h) != (size.width, size.height) {
        let _ = win.set_size(tauri::LogicalSize::new(w, h));
        let _ = win.center();
    }
}

/// Whether this copy can replace itself: not a .deb install (Linux updates only AppImages), not the Windows
/// portable zip (installed copies have the uninstaller next to them), not an app opened from its disk image or
/// from a quarantined download folder (macOS runs those from a read-only place).
fn can_install() -> bool {
    let exe = std::env::current_exe().unwrap_or_default();
    if cfg!(target_os = "linux") {
        return std::env::var_os("APPIMAGE").is_some();
    }
    if cfg!(windows) {
        return exe.parent().is_some_and(|d| d.join("uninstall.exe").is_file());
    }
    let p = exe.to_string_lossy();
    !(p.starts_with("/Volumes/") || p.contains("/AppTranslocation/"))
}

/// {current, available, version, notes, date, can_install, page}. SNOWLIT_UPDATE_URL points at another
/// latest.json (for testing an update); the signature is checked against the same public key either way.
#[tauri::command]
async fn update_check(app: AppHandle, updates: State<'_, Updates>) -> Result<Value, String> {
    let mut builder = app.updater_builder();
    if let Some(url) = std::env::var_os("SNOWLIT_UPDATE_URL") {
        let url = Url::parse(&url.to_string_lossy()).map_err(|e| e.to_string())?;
        builder = builder.endpoints(vec![url]).map_err(|e| e.to_string())?;
    }
    let found = builder.build().map_err(|e| e.to_string())?.check().await.map_err(|e| e.to_string())?;
    let current = app.package_info().version.to_string();
    let reply = match &found {
        Some(u) => json!({ "current": current, "available": true, "version": u.version, "notes": u.body,
                           "date": u.date.map(|d| d.to_string()), "can_install": can_install(), "page": RELEASES }),
        None => json!({ "current": current, "available": false, "page": RELEASES }),
    };
    let mut slot = updates.0.lock().unwrap();
    let same = matches!((&*slot, &found), (Some((a, _)), Some(b)) if a.version == b.version);
    if !same {
        *slot = found.map(|u| (u, None));
    }
    Ok(reply)
}

/// Download the update found by update_check (signature checked when installing). Returns its version.
#[tauri::command]
async fn update_download(updates: State<'_, Updates>) -> Result<String, String> {
    let update = match &*updates.0.lock().unwrap() {
        Some((u, Some(_))) => return Ok(u.version.clone()),
        Some((u, None)) => u.clone(),
        None => return Err("no update".into()),
    };
    let bytes = update.download(|_, _| {}, || {}).await.map_err(|e| e.to_string())?;
    if let Some((u, slot)) = updates.0.lock().unwrap().as_mut() {
        if u.version == update.version {
            *slot = Some(bytes);
        }
    }
    Ok(update.version)
}

/// Stop the server (so its files can be replaced and the new app finds the port free), install, restart.
#[tauri::command]
fn update_install(app: AppHandle, updates: State<'_, Updates>) -> Result<(), String> {
    let Some((update, Some(bytes))) = updates.0.lock().unwrap().take() else {
        return Err("nothing downloaded".into());
    };
    stop(&app);
    update.install(bytes).map_err(|e| e.to_string())?; // Windows: runs the installer and exits here
    app.restart()
}

fn exited(app: &AppHandle) -> bool {
    let state = app.state::<Server>();
    let mut guard = state.child.lock().unwrap();
    match guard.as_mut() {
        Some((child, _)) => !matches!(child.try_wait(), Ok(None)),
        None => true,
    }
}

fn stop(app: &AppHandle) {
    let Some((mut child, stdin)) = app.state::<Server>().child.lock().unwrap().take() else { return };
    drop(stdin); // end of file: the server shuts down cleanly
    let deadline = Instant::now() + STOP_GRACE;
    while Instant::now() < deadline {
        if !matches!(child.try_wait(), Ok(None)) {
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let _ = child.kill();
    let _ = child.wait();
}
