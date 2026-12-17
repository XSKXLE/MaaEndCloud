use crate::commands::{utils::get_exe_directory, AppConfigState};
use serde::Deserialize;
use std::{collections::HashMap, process::Command};
use tauri::{
    menu::{MenuItem, MenuItemKind},
    AppHandle, Manager,
};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};

const CLOSE_GAME: &str = "close-web-game";

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct MenuText {
    close_game: String,
    close_error: String,
}

struct AutoCloseLauncher(std::path::PathBuf);

pub fn close_after_queue(app: &AppHandle, instance: &str, task_id: i64) {
    let Some(launcher) = app.try_state::<AutoCloseLauncher>() else { return };
    let script = launcher.0.clone();
    let instance = instance.to_owned();
    tauri::async_runtime::spawn_blocking(move || {
        match Command::new("/usr/bin/python3").arg(script)
            .args(["--close-after", &instance, &task_id.to_string()]).output()
        {
            Ok(output) => log::info!("Web game auto-close ({}): {}", output.status,
                String::from_utf8_lossy(&output.stdout).trim()),
            Err(e) => log::error!("Could not start web game auto-close: {e}"),
        }
    });
}

pub fn init(app: &AppHandle, config: &AppConfigState) -> Result<(), Box<dyn std::error::Error>> {
    if config.project_name.lock().unwrap().as_deref() != Some("MaaEndCloud") {
        return Ok(());
    }

    let exe_dir = get_exe_directory()?;
    let launcher = exe_dir
        .ancestors()
        .nth(4)
        .ok_or("MaaEndCloud workspace not found")?
        .join("关闭网页版.command");
    if !launcher.is_file() {
        return Err("MaaEndCloud shutdown launcher not found".into());
    }

    let mut locales: HashMap<String, MenuText> =
        serde_json::from_str(include_str!("../../src/i18n/locales/native-webcloud.json"))?;
    let strings = {
        let settings = config.config.lock().unwrap();
        let language = settings["settings"]["language"]
            .as_str()
            .unwrap_or("system");
        locales
            .remove(language)
            .or_else(|| locales.remove("zh-CN"))
            .ok_or("MaaEndCloud menu translation missing")?
    };
    let menu = app.menu().ok_or("macOS app menu missing")?;
    let Some(MenuItemKind::Submenu(app_menu)) = menu.items()?.into_iter().next() else {
        return Err("macOS application submenu missing".into());
    };
    let item = MenuItem::with_id(app, CLOSE_GAME, &strings.close_game, true, None::<&str>)?;
    app_menu.insert(&item, 1)?;

    app.manage(AutoCloseLauncher(launcher.with_file_name("tools").join("start_webcloud.py")));

    app.on_menu_event(move |app, event| {
        if event.id.as_ref() != CLOSE_GAME || !item.is_enabled().unwrap_or(false) {
            return;
        }
        if let Err(error) = item.set_enabled(false) {
            log::error!("Could not disable the close-game menu item: {error}");
            return;
        }
        let app = app.clone();
        let item = item.clone();
        let launcher = launcher.clone();
        let title = strings.close_game.clone();
        let fallback = strings.close_error.clone();
        log::info!("Closing the web game from the application menu");
        tauri::async_runtime::spawn_blocking(move || {
            let (message, kind) = match Command::new("/bin/zsh").arg(launcher).output() {
                Ok(output) => {
                    log::info!("Web game shutdown command exited with {}", output.status);
                    let stdout = String::from_utf8_lossy(&output.stdout);
                    let kind = if output.status.success() {
                        MessageDialogKind::Info
                    } else {
                        MessageDialogKind::Error
                    };
                    let message = if stdout.trim().is_empty() {
                        fallback
                    } else {
                        stdout.trim().to_owned()
                    };
                    (message, kind)
                }
                Err(error) => {
                    log::error!("Could not run the close-game launcher: {error}");
                    (fallback, MessageDialogKind::Error)
                }
            };
            let mut dialog = app.dialog().message(message).title(title).kind(kind);
            if let Some(window) = app.get_webview_window("main") {
                dialog = dialog.parent(&window);
            }
            dialog.show(move |_| {
                let _ = item.set_enabled(true);
            });
        });
    });

    Ok(())
}
