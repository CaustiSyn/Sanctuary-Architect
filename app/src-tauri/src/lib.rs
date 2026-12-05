use std::sync::atomic::{AtomicUsize, Ordering};
use tauri::{WebviewUrl, WebviewWindowBuilder};

static NEXT_WINDOW: AtomicUsize = AtomicUsize::new(1);

/// "Open in new window" from a guide or build link: a second app window on that chapter.
/// `target` is the app URL fragment (#guide=<id>&page=<chapter>[&sec=<section>]); the new
/// window reads it as window.SB_INIT. Async because creating a window from a synchronous
/// command deadlocks on Windows.
#[tauri::command]
async fn open_window(app: tauri::AppHandle, target: String) -> Result<(), String> {
    if target.len() > 1024 || !(target.is_empty() || target.starts_with("#guide=")) {
        return Err("not an app link".into());
    }
    let n = NEXT_WINDOW.fetch_add(1, Ordering::Relaxed);
    let init = format!(
        "window.SB_INIT = {};",
        serde_json::to_string(&target).map_err(|e| e.to_string())?
    );
    WebviewWindowBuilder::new(&app, format!("win-{n}"), WebviewUrl::App("index.html".into()))
        .title("Sanctuary Architect")
        .inner_size(1280.0, 860.0)
        .min_inner_size(380.0, 600.0)
        .initialization_script(&init)
        .build()
        .map_err(|e| e.to_string())?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![open_window])
        .run(tauri::generate_context!())
        .expect("error while running Sanctuary Architect");
}
