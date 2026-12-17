# MaaEndCloud

在 Apple Silicon Mac 上通过专用 Chrome for Testing 运行网页版云终末地，用 MXU 选择任务、查看画面和控制运行。支持后台静音、可见窗口登录、排队等待、画面校准、任务结束后退出游戏及手动清退后台。

## 源码组成

本仓库保存定制文件的完整内容。还原脚本按 [upstream.json](upstream.json) 中的提交取回上游代码，将 [overrides](overrides) 中的文件写到对应路径。每次还原都生成独立的 `sources/` 工作目录。

| 上游 | 基线 | 定制内容 |
| --- | --- | --- |
| [MaaEnd](https://github.com/MaaEnd/MaaEnd/tree/00cd200f786f907f2b54276212df2461a7a841ab) | v2.35.0 | 网页识别资源、日常预设、Go 战斗及寻路、C++ 桌面输入与定位，含选取的 v3.4.0 更新 |
| [MaaFramework](https://github.com/MaaXYZ/MaaFramework/tree/5f7c3d4fab3c75f83f75a951f0869da407b17623) | v5.15.0-beta.1 | Mac 截图、按键、指针与网页控制器 |
| [MXU](https://github.com/MistEO/MXU/tree/5e923e83b30a102fb78da35c30ee2e1559aea682) | v2.8.0 | 网页控制器选择、连接、任务状态、截图和关闭游戏菜单 |

原项目许可见 [licenses](licenses)。浏览器资料、登录状态、个人任务设置、库存、日志、构建产物和第三方依赖保存在各自的本机环境中。

## 从源码恢复

在全新的仓库副本中操作。需要 macOS 14 或更高版本、Apple Silicon、Xcode 命令行工具、Git、Python 3.10+、Node.js 22.4+、pnpm 10.28 和 Rust stable。网页控制器需要在 Maa 的启动环境中找到 Node.js。

```sh
python3 tools/restore_sources.py
python3 tools/bootstrap_go.py
```

还原脚本检查三个版本的提交号并初始化所需的 MaaUtils 子模块。已有 `sources/` 时脚本会停止。首次构建需要准备以下依赖。

| 依赖 | 本地位置 |
| --- | --- |
| [MaaEnd v2.35.0 macOS arm64 官方包](https://github.com/MaaEnd/MaaEnd/releases/tag/v2.35.0) | `/Applications/MaaEnd.app`，提供模型、基础运行库和应用骨架 |
| [OpenCV 4.12.0](https://github.com/opencv/opencv/tree/4.12.0) 和 [Boost.Regex 1.82.0](https://github.com/boostorg/regex/tree/boost-1.82.0) 源码 | `dependencies/opencv/` 和 `dependencies/boost-regex/` |
| ONNX Runtime 1.29.0 | 按 [头文件清单](onnxruntime-headers.json) 中的地址和 SHA-256 准备到 `dependencies/onnxruntime/include/onnxruntime/` |
| [Chrome for Testing 156.0.8078.80](https://storage.googleapis.com/chrome-for-testing-public/156.0.8078.80/mac-arm64/chrome-mac-arm64.zip) | 解压到 `dependencies/chrome-for-testing/156.0.8078.80/`，保留 `chrome-mac-arm64/` 目录 |
| [agent-browser 0.39.2](https://www.npmjs.com/package/agent-browser/v/0.39.2) | 将包里的 `bin/agent-browser-darwin-arm64` 放到 `dependencies/agent-browser/agent-browser`，授予执行权限 |

在仓库根目录构建并签名。

```sh
pnpm --dir sources/MXU install --frozen-lockfile
pnpm --dir sources/MXU build
cargo build --manifest-path sources/MXU/src-tauri/Cargo.toml --locked --release --features tauri/custom-protocol
GOTOOLCHAIN=local dependencies/go/bin/go -C sources/MaaEnd/agent/go-service build -trimpath -ldflags '-X main.Version=v2.35.0-cloud-dev' -o "$PWD/build/go-service" .
python3 tools/build.py controller
python3 tools/build.py cpp
python3 tools/package_cloud.py --gui sources/MXU/src-tauri/target/release/mxu
```

首次打包从官方程序复制出 `build/MaaEndCloud.app`。后续更新可在退出定制版后执行 `python3 tools/package_cloud.py --update --gui sources/MXU/src-tauri/target/release/mxu`。启动器路径在打包时写入，移动工作目录后需重新打包。

## 首次连接与日常使用

1. 打开 `build/MaaEndCloud.app`，创建任务标签，载入需要的日常预设。用 `node tools/maa_live.mjs state` 查看 `instances` 下的标签 ID，或从 MXU 的本地配置中查找对应标签的 `id`。
2. 将 [单账号示例](webcloud-accounts.example.json) 复制到 `build/webcloud-accounts.json`，在副本里把 `instance` 改成该标签 ID。
3. 双击 `登录网页版.command` 完成网页登录和验证。日常双击 `启动网页版.command`，选择后台控制器，在 Maa 中勾选并开始任务。
4. 官网明确显示排队时最多等 60 分钟，排到后预留至少 3 分钟加载。并发连接共用一次启动。后台画面异常时会重新校准，按 1280×720 截取游戏画面。
5. 后台任务队列自然结束后会退出云游戏并关闭专用浏览器。中途点击「停止」会保留游戏。手动退出可选菜单「MaaEndCloud → 关闭游戏」或双击 `关闭网页版.command`。

## 维护

修改三个组件时，将改动过的文件按原相对路径同步到对应的 `overrides/<组件名>/`。启动和打包脚本直接维护在 `tools/`。日常预设位于 [DailyFullCloudV1.json](overrides/MaaEnd/assets/tasks/preset/DailyFullCloudV1.json)，个人勾选项由本机 MXU 管理。
