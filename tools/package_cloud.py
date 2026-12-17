"""Build the independent, runnable MaaEnd app from the modified project code."""
from pathlib import Path
import argparse
import copy
import datetime
import json
import os
import plistlib
import shutil
import subprocess
import tarfile

from jsonc import loads

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "sources/MaaEnd/assets"
APP = ROOT / "build/MaaEndCloud.app"
RUNTIME = APP / "Contents/MacOS"
PAYLOAD = APP / "Contents/Resources/runtime"
WEB_CONTROLLER = "MacOS-WebCloud"
WINDOW_WEB_CONTROLLER = "MacOS-WebCloud-Window"


def upstream_version():
    return subprocess.check_output(
        ["git", "describe", "--tags", "--exact-match", "HEAD"], cwd=SOURCE.parent, text=True
    ).strip()


def allow_web_controller(value, *, require_existing=False):
    if isinstance(value, dict):
        controllers = value.get("controller")
        if (isinstance(controllers, list) and controllers
                and all(isinstance(name, str) for name in controllers)
                and (not require_existing or WEB_CONTROLLER in controllers)):
            controllers.extend(name for name in (WEB_CONTROLLER, WINDOW_WEB_CONTROLLER) if name not in controllers)
        for child in value.values():
            allow_web_controller(child, require_existing=require_existing)
    elif isinstance(value, list):
        for child in value:
            allow_web_controller(child, require_existing=require_existing)


def copy_assets():
    for source in SOURCE.iterdir():
        if source.name == "interface.json":
            continue
        target = PAYLOAD / source.name
        if source.is_dir():
            if source.name.startswith("resource"):
                target.mkdir(parents=True, exist_ok=True)
                for child in source.iterdir():
                    destination = target / child.name
                    if child.is_dir():
                        # Models are downloaded by the official release build,
                        # rather than stored in this source checkout.
                        if child.name == "model" and not any(child.iterdir()):
                            continue
                        if destination.exists():
                            shutil.rmtree(destination)
                        shutil.copytree(child, destination)
                    else:
                        shutil.copy2(child, destination)
            else:
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
        link = RUNTIME / source.name
        if not link.exists() and not link.is_symlink():
            link.symlink_to(Path("../Resources/runtime") / source.name, target_is_directory=source.is_dir())

    write_web_controller_assets(PAYLOAD)


def write_web_controller_assets(payload, *, require_existing=False):
    for path in (payload / "tasks").rglob("*.json"):
        original = loads(path.read_text())
        value = copy.deepcopy(original)
        allow_web_controller(value, require_existing=require_existing)
        if not require_existing or value != original:
            path.write_text(json.dumps(value, ensure_ascii=False, indent=4) + "\n")
    labels = {
        "zh_cn": (
            ("云终末地（网页版后台模式）", "使用专用 Chrome 在后台运行云游戏，无需显示浏览器窗口。"),
            ("云终末地（网页版窗口模式）", "显示专用 Chrome 窗口，方便登录、验证和手动操作。"),
        ),
        "zh_tw": (
            ("雲終末地（網頁版背景模式）", "使用專用 Chrome 在背景執行雲端遊戲，無需顯示瀏覽器視窗。"),
            ("雲終末地（網頁版視窗模式）", "顯示專用 Chrome 視窗，方便登入、驗證和手動操作。"),
        ),
        "en_us": (
            ("Cloud Endfield (Web background mode)", "Run the cloud game in dedicated Chrome without a visible browser window."),
            ("Cloud Endfield (Web window mode)", "Show the dedicated Chrome window for sign-in, verification, and manual control."),
        ),
        "ja_jp": (
            ("クラウド版エンドフィールド（Web・バックグラウンド）", "専用の Chrome を使い、ブラウザーウィンドウを表示せずにクラウドゲームを実行します。"),
            ("クラウド版エンドフィールド（Web・ウィンドウ）", "ログイン、認証、手動操作のため、専用の Chrome ウィンドウを表示します。"),
        ),
        "ko_kr": (
            ("클라우드 엔드필드 (웹 백그라운드 모드)", "전용 Chrome에서 브라우저 창을 표시하지 않고 클라우드 게임을 실행합니다."),
            ("클라우드 엔드필드 (웹 창 모드)", "로그인, 인증 및 수동 조작을 위해 전용 Chrome 창을 표시합니다."),
        ),
    }
    for language, modes in labels.items():
        path = payload / "locales/interface" / (language + ".json")
        value = loads(path.read_text())
        for controller_name, (label, description) in zip((WEB_CONTROLLER, WINDOW_WEB_CONTROLLER), modes):
            value[f"controller.{controller_name}.label"] = label
            value[f"controller.{controller_name}.description"] = description
        path.write_text(json.dumps(value, ensure_ascii=False, indent=4) + "\n")


def prepare_agent_directory():
    work = APP.with_name("webcloud-agent")
    work.mkdir(exist_ok=True)
    for asset in PAYLOAD.iterdir():
        if asset.name not in {"agent", "maafw", "data", "locales", "tasks", "interface.json"} and not asset.name.startswith("resource"):
            continue
        link = work / asset.name
        if not link.is_symlink():
            link.symlink_to(os.path.relpath(asset, work), target_is_directory=asset.is_dir())
    if (PAYLOAD / "config").is_dir() and not (work / "config").exists():
        shutil.copytree(PAYLOAD / "config", work / "config")

    # Keep the original records and rotated logs together. During a reinstall the
    # external directory is authoritative; archive any incoming legacy copy intact.
    legacy = PAYLOAD / "debug"
    if legacy.is_dir():
        destination = work / "debug"
        if destination.exists():
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            destination = work.parent / "backups" / f"legacy-agent-debug-{stamp}"
            destination.parent.mkdir(exist_ok=True)
        legacy.rename(destination)
    (work / "debug").mkdir(exist_ok=True)
    old_link = RUNTIME / "debug"
    if old_link.is_symlink() and old_link.readlink() == Path("../Resources/runtime/debug"):
        old_link.unlink()


def add_web_controllers(interface):
    controllers = interface["controller"]
    names = {controller["name"] for controller in controllers}
    for name, launcher in ((WEB_CONTROLLER, "prepare_webcloud.py"),
                           (WINDOW_WEB_CONTROLLER, "prepare_webcloud_window.py")):
        if name in names:
            continue
        controllers.append({
            "name": name,
            "label": f"$controller.{name}.label",
            "description": f"$controller.{name}.description",
            "type": "MacOS",
            "attach_resource_path": ["./resource_macos", "./resource_cloud_macos", "./resource_cloud_web"],
            "macos": {
                "screencap": "ScreenCaptureKit", "input": "WebCloud",
                "webcloud_launcher": str(ROOT / "tools" / launcher),
            },
        })


def write_interface():
    interface = loads((SOURCE / "interface.json").read_text())
    interface["name"] = "MaaEndCloud"
    interface["version"] = upstream_version() + "-cloud-dev"
    interface["import"].append("tasks/preset/DailyFullCloudV1.json")
    for controller in interface["controller"]:
        if controller["type"] == "MacOS":
            controller["macos"]["title_regex"] = "Endfield|终末地"
            controller["attach_resource_path"].append("./resource_cloud_macos")
    add_web_controllers(interface)
    allow_web_controller(interface)
    (PAYLOAD / "interface.json").write_text(json.dumps(interface, ensure_ascii=False, indent=4) + "\n")
    return interface


def update_web_controllers():
    info = plistlib.loads((APP / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != "com.maaend.clouddev":
        raise SystemExit("Refusing to update an unrelated app")
    path = PAYLOAD / "interface.json"
    interface = loads(path.read_text())
    if not any(controller["name"] == WEB_CONTROLLER for controller in interface["controller"]):
        raise SystemExit("The app does not have an existing Chrome web controller")
    add_web_controllers(interface)
    allow_web_controller(interface, require_existing=True)
    write_web_controller_assets(PAYLOAD, require_existing=True)
    path.write_text(json.dumps(interface, ensure_ascii=False, indent=4) + "\n")
    subprocess.run(["codesign", "--force", "--sign", "-", str(APP)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(APP)], check=True)
    print(f"Updated web controller choices: {APP}")


def update_components(gui=None, backup_existing=True):
    info = plistlib.loads((APP / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != "com.maaend.clouddev":
        raise SystemExit("Refusing to update an unrelated app")
    if gui is None and (PAYLOAD / "debug").is_dir():
        # Old GUIs start the agents inside the bundle. Upgrade the launcher in
        # the same release that moves its records, including plain --update.
        gui = ROOT / "sources/MXU/src-tauri/target/release/mxu"
    components = [
        (ROOT / "build/go-service", RUNTIME / "agent/go-service"),
        (ROOT / "build/cpp-algo", RUNTIME / "agent/cpp-algo"),
        (ROOT / "build/libMaaMacOSControlUnit.dylib", RUNTIME / "maafw/libMaaMacOSControlUnit.dylib"),
    ]
    for source, _ in components:
        if not source.is_file():
            raise SystemExit(f"Missing compiled component: {source}")
    if gui is not None and not gui.is_file():
        raise SystemExit(f"Missing compiled GUI: {gui}")
    previous = loads((RUNTIME / "interface.json").read_text())["version"]
    version = upstream_version() + "-cloud-dev"
    if backup_existing and (previous != version or gui is not None):
        backup = ROOT / "build/backups" / (previous + "-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        backup.parent.mkdir(parents=True, exist_ok=True)
        archive_path = backup.parent / (backup.name + ".tar.gz")
        with tarfile.open(archive_path, "w:gz") as archive:
            archive.add(APP, arcname=APP.name)
        print(f"Rollback archive: {archive_path}")
    copy_assets()
    interface = write_interface()
    for source, target in components:
        target = target.resolve()
        staged = target.with_name(target.name + ".new")
        shutil.copy2(source, staged)
        subprocess.run(["codesign", "--force", "--sign", "-", str(staged)], check=True)
        staged.replace(target)
        subprocess.run(["codesign", "--verify", "--strict", str(target)], check=True)
    models = ROOT / "build" / ("upstream-" + upstream_version() + "-model")
    if models.exists():
        shutil.copytree(models, PAYLOAD / "resource/model", dirs_exist_ok=True)
    if gui is not None:
        staged_gui = RUNTIME / "MaaEnd.new"
        shutil.copy2(gui, staged_gui)
        subprocess.run(["codesign", "--force", "--sign", "-", str(staged_gui)], check=True)
        staged_gui.replace(RUNTIME / "MaaEnd")
    prepare_agent_directory()
    info["CFBundleShortVersionString"] = upstream_version().removeprefix("v")
    info["CFBundleVersion"] = info["CFBundleShortVersionString"] + ".1"
    (APP / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign", "--force", "--sign", "-", str(APP)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(APP)], check=True)
    (ROOT / "outputs/cloud-app-build.json").write_text(json.dumps({
        "app": str(APP), "version": interface["version"],
        "official_app_modified": False, "web_controller": WEB_CONTROLLER,
        "upstream_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=SOURCE.parent, text=True).strip(),
    }, indent=2) + "\n")
    print(f"Updated: {APP}")


def main():
    parser = argparse.ArgumentParser()
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--update", action="store_true")
    operation.add_argument("--web-controllers-only", action="store_true")
    parser.add_argument("--gui", type=Path)
    args = parser.parse_args()
    if args.web_controllers_only:
        if args.gui:
            parser.error("--web-controllers-only does not replace the GUI")
        update_web_controllers()
        return
    if args.update:
        update_components(args.gui)
        return
    if APP.exists():
        raise SystemExit(f"Refusing to overwrite existing app: {APP}")
    if args.gui is None:
        parser.error("--gui is required to create a web-enabled app")
    shutil.copytree("/Applications/MaaEnd.app", APP, symlinks=True)
    info_path = APP / "Contents/Info.plist"
    info = plistlib.loads(info_path.read_bytes())
    info.update({
        "CFBundleIdentifier": "com.maaend.clouddev",
        "CFBundleName": "MaaEndCloud",
        "CFBundleDisplayName": "MaaEnd 云端开发版",
        "CFBundleShortVersionString": upstream_version().removeprefix("v"),
        "CFBundleVersion": upstream_version().removeprefix("v") + ".1",
        "LSEnvironment": {
            "MAA_MACOS_CLOUD_VIEWPORT": "native-width1280",
            "MAA_MACOS_CLOUD_CONTENT_TOP": "32",
        },
        "NSScreenCaptureUsageDescription": "MaaEnd 读取云终末地游戏画面以识别日常任务界面。",
    })
    info_path.write_bytes(plistlib.dumps(info))
    # macOS treats every directory below Contents/MacOS as nested code.
    # Keep only the GUI executable there; seal the runtime data as resources.
    payload = APP / "Contents/Resources/runtime"
    payload.mkdir()
    for item in list(RUNTIME.iterdir()):
        if item.name == "MaaEnd":
            continue
        destination = payload / item.name
        shutil.move(str(item), str(destination))
        item.symlink_to(Path("../Resources/runtime") / item.name, target_is_directory=destination.is_dir())
    update_components(args.gui, backup_existing=False)


if __name__ == "__main__":
    main()
