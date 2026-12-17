//! 系统通知命令
//!
//! 供前端 focus 的 `toast` / `notification` 渠道调用。
//! WebView2 下 Web Notification API 的权限恒为 `denied` 且无权限弹窗，
//! 因此桌面端通知统一经由本命令走 `notify-rust` 直接调用系统能力。

use notify_rust::Notification;

#[cfg(target_os = "macos")]
fn prepare_notification_application() -> Result<(), String> {
    // Read the packaged app identity; repackaged clients do not necessarily use
    // the identifier compiled into tauri.conf.json. Never look up an app name:
    // mac-notification-sys's default lookup opens the system app chooser.
    static APPLICATION: std::sync::OnceLock<Result<(), String>> = std::sync::OnceLock::new();
    APPLICATION
        .get_or_init(|| {
            let executable = std::env::current_exe().map_err(|e| e.to_string())?;
            let contents = executable
                .parent()
                .and_then(std::path::Path::parent)
                .ok_or("Cannot locate application bundle")?;
            let output = std::process::Command::new("/usr/libexec/PlistBuddy")
                .args(["-c", "Print :CFBundleIdentifier"])
                .arg(contents.join("Info.plist"))
                .output()
                .map_err(|e| format!("Cannot read notification application identity: {e}"))?;
            if !output.status.success() {
                return Err("Cannot read notification application bundle identifier".into());
            }
            let identifier = String::from_utf8(output.stdout).map_err(|e| e.to_string())?;
            let identifier = identifier.trim();
            if identifier.is_empty() {
                return Err("Notification application bundle identifier is empty".into());
            }
            notify_rust::set_application(identifier).map_err(|e| e.to_string())?;
            log::debug!("[MXU_NOTIFY] Notification application initialized: {identifier}");
            Ok(())
        })
        .clone()
}

/// 发送系统通知
///
/// 注意：标题与正文可能包含任务数据，出于日志敏感信息与日志伪造（换行注入）考虑，
/// 不将其写入持久化日志，仅记录发送结果。
#[tauri::command]
pub fn send_system_notification(title: String, body: String) -> Result<(), String> {
    #[cfg(target_os = "macos")]
    prepare_notification_application().map_err(|e| {
        log::error!("[MXU_NOTIFY] Notification application initialization failed: {e}");
        e
    })?;

    Notification::new()
        .summary(&title)
        .body(&body)
        .show()
        .map(|_| {
            log::debug!("[MXU_NOTIFY] Notification sent successfully");
        })
        .map_err(|e| {
            log::error!("[MXU_NOTIFY] Failed to send notification: {}", e);
            e.to_string()
        })
}
