from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import argparse
import os
import subprocess
import plistlib

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "sources/MaaFramework"
CV = ROOT / "dependencies/opencv"
UNIT = FW / "source/MaaMacOSControlUnit"
LIB = Path("/Applications/MaaEnd.app/Contents/MacOS/maafw")
BUILD = ROOT / "build"


def run(args):
    subprocess.run([str(arg) for arg in args], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["probe", "controller", "tests", "dev-app", "cpp"])
    parser.add_argument("--output", type=Path, help="Separate output binary for a cpp candidate")
    parser.add_argument("--jobs", type=int, help="Parallel compile jobs for cpp")
    parser.add_argument("--cpp-source", type=Path, help="Source directory for an isolated cpp candidate")
    args = parser.parse_args()
    if args.target != "cpp" and (args.output is not None or args.jobs is not None or args.cpp_source is not None):
        parser.error("--output, --jobs and --cpp-source are only supported for cpp")
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.target == "cpp":
        cpp_source = (args.cpp_source or ROOT / "sources/MaaEnd/agent/cpp-algo/source").resolve()
        if not (cpp_source / "main.cpp").is_file():
            parser.error("cpp source directory must contain main.cpp")
    generated = BUILD / "include/opencv2"
    generated.mkdir(parents=True, exist_ok=True)
    (generated / "opencv_modules.hpp").write_text(
        "#pragma once\n#define HAVE_OPENCV_CORE\n#define HAVE_OPENCV_IMGPROC\n#define HAVE_OPENCV_IMGCODECS\n"
    )
    includes = [BUILD / "include", ROOT / "dependencies/boost-regex/include", UNIT,
                FW / "source/include", FW / "include", FW / "source/MaaUtils/include",
                CV / "modules/core/include", CV / "modules/imgproc/include", CV / "modules/imgcodecs/include"]
    flags = ["-std=c++20", "-arch", "arm64", "-mmacosx-version-min=14.0", "-O2", "-Wall", "-Wextra",
             "-DBOOST_REGEX_STANDALONE", *[f"-I{path}" for path in includes]]
    link = [f"-L{LIB}", "-lopencv_world4.4.12.0", f"-Wl,-rpath,{LIB}"]
    if args.target == "cpp":
        output = args.output.resolve() if args.output else BUILD / "cpp-algo"
        object_root = output.parent / "cpp-objects" if args.output else BUILD / "cpp-objects"
        output.parent.mkdir(parents=True, exist_ok=True)
        cpp_lib = BUILD / "MaaEndCloud.app/Contents/Resources/runtime/maafw"
        if not cpp_lib.is_dir():
            cpp_lib = LIB
        cpp_flags = [*flags, "-DMAAEND_HAVE_WEBKIT", f"-I{cpp_source}", f"-I{CV / 'include'}",
                     f"-I{ROOT / 'dependencies/onnxruntime/include'}"]
        test_source = cpp_source / "IconRecognition/test"
        sources = sorted(source for source in cpp_source.rglob("*.cpp") if not source.is_relative_to(test_source))
        sources.extend([cpp_source / "Common/MacAppHost.mm", cpp_source / "Common/WebKitWindow.mm"])

        def compile_source(source):
            object_path = object_root / source.relative_to(cpp_source).with_suffix(".o")
            object_path.parent.mkdir(parents=True, exist_ok=True)
            arc_flags = ["-fobjc-arc"] if source.suffix == ".mm" else []
            run(["clang++", *cpp_flags, *arc_flags, "-c", source, "-o", object_path])
            return object_path

        with ThreadPoolExecutor(max_workers=args.jobs or min(8, os.cpu_count() or 4)) as pool:
            objects = list(pool.map(compile_source, sources))
        run(["clang++", *cpp_flags, *objects, f"-L{cpp_lib}", "-lMaaAgentServer", "-lMaaUtils",
             "-lopencv_world4.4.12.0", "-lonnxruntime.1.29.0", "-lz", "-framework", "Cocoa",
             "-framework", "WebKit", "-Wl,-rpath,@executable_path/../maafw", "-o", output])
        print(output)
        return
    if args.target == "dev-app":
        app = BUILD / "MaaEndCloudDev.app"
        binary = app / "Contents/MacOS/CloudDev"
        module = BUILD / "libCloudDevUI.dylib"
        launcher_marker = BUILD / "cloud-dev-launcher-v2"
        binary.parent.mkdir(parents=True, exist_ok=True)
        info = {"CFBundleIdentifier": "local.maaend.clouddev", "CFBundleName": "MaaEndCloudDev",
                "CFBundleExecutable": "CloudDev", "CFBundlePackageType": "APPL",
                "CFBundleShortVersionString": "0.1.0", "CFBundleVersion": "1",
                "CFBundleInfoDictionaryVersion": "6.0", "CFBundleSupportedPlatforms": ["MacOSX"],
                "NSPrincipalClass": "NSApplication", "LSMinimumSystemVersion": "14.0",
                "NSHighResolutionCapable": True,
                "NSScreenCaptureUsageDescription": "用于验证本地 Maa 控制器对云终末地游戏画面的截图与识别。"}
        run(["clang++", *flags, f'-DCLOUD_DEV_ROOT="{ROOT}"', ROOT / "tools/cloud_dev.mm",
             f"-L{BUILD}", "-lMaaMacOSControlUnit", f"-Wl,-rpath,{BUILD}", *link,
             "-dynamiclib", "-framework", "AppKit", "-framework", "ApplicationServices", "-o", module])
        if not launcher_marker.exists() or not binary.exists():
            (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
            run(["clang++", "-std=c++20", "-O2", f'-DCLOUD_DEV_MODULE="{module}"',
                 ROOT / "tools/cloud_dev_launcher.cpp", "-framework", "AppKit", "-o", binary])
            run(["codesign", "--force", "--sign", "-", app])
            launcher_marker.write_text("Launcher and bundle metadata stay fixed during module rebuilds.\n")
        print(app)
        return
    if args.target == "probe":
        run(["clang++", *flags, ROOT / "tools/template_probe.cpp", *link, "-o", BUILD / "template_probe"])
        return
    if args.target == "tests":
        tests = [*(FW / "test/macos").glob("*_test.cpp"), *(FW / "test/macos").glob("*_test.mm")]
        for test in sorted(tests):
            output = BUILD / test.stem
            run(["clang++", *flags, test, *link, "-framework", "ApplicationServices", "-framework", "Foundation", "-o", output])
            run([output])
        return
    objects = []
    for source in sorted([*UNIT.rglob("*.cpp"), *UNIT.rglob("*.mm")]):
        output = BUILD / (str(source.relative_to(UNIT)).replace("/", "_") + ".o")
        run(["clang++", *flags, "-DMAA_CONTROL_UNIT_EXPORTS", '-DMAA_VERSION="v5.15.0-beta.1-cloud-dev"',
             "-c", source, "-o", output])
        objects.append(output)
    frameworks = ["ApplicationServices", "CoreFoundation", "Foundation", "ScreenCaptureKit", "CoreMedia",
                  "CoreVideo", "AppKit", "Carbon"]
    run(["clang++", *flags, "-dynamiclib", *objects, *link, "-lMaaUtils",
         "-Wl,-install_name,@rpath/libMaaMacOSControlUnit.dylib",
         *[arg for framework in frameworks for arg in ["-framework", framework]],
         "-o", BUILD / "libMaaMacOSControlUnit.dylib"])


if __name__ == "__main__":
    main()
