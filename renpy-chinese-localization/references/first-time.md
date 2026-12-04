# 准备工程和工具

以下示例从任务工作目录运行，将 `<技能目录>` 换成实际的技能路径。每个游戏先设置自己的 `RENPY_WORK_DIR`。例如 Bash 中用 `export RENPY_WORK_DIR=".vnwork/Tavern-of-Spear-0.40.1"`，PowerShell 中用 `$env:RENPY_WORK_DIR = ".vnwork/Tavern-of-Spear-0.40.1"`。下文的 `$RENPY_WORK_DIR` 是 Bash 写法，PowerShell 示例替换为 `$env:RENPY_WORK_DIR`。SDK 和反编译工具放在该工作区的 `renpy-tools/`。已有工具可用 `--tools-dir` 指定现有位置。

## 发现和复用已有环境

- 只探测当前步骤需要的工具。优先检查用户或项目指定的路径、环境变量、当前游戏工作区的 `renpy-tools/` 和 `PATH`。Windows 可用 `Get-Command node,pnpm,bun,python,py,uv -ErrorAction SilentlyContinue`，其他平台可用 `command -v`。找到后要运行版本命令确认可用。
- 有 Node.js 22+ 就直接复用，包括 pnpm 管理且已安装的 Node.js。只有 Bun 时先试跑本次需要的子命令，兼容时再用 `bun "<技能目录>/scripts/renpy.mjs" …`。pnpm 用来定位或调用现有 Node.js。
- SDK 优先用它自带的兼容 Python。需要外部 Python 时，检查 `python`、Windows 的 `py` 和 `uv` 已有解释器。可用 `uv python find --offline --no-python-downloads "<版本约束>"`，缓存受限时可加 `--cache-dir "$RENPY_WORK_DIR/uv-cache"`，或用 `uv python dir` 找到已有解释器并直接验证。把验证后的路径传给 `--python`。Windows 商店别名也要验证。

## 获取工具

- **已有翻译文件，且只做文本处理**：用 Node.js 运行技能脚本。
- **生成模板、检查或编译**：使用与游戏匹配的 [Ren’Py SDK](https://www.renpy.org/latest.html)。已有 SDK 时通过 `--sdk <目录>` 或 `RENPY_SDK` 指定。
- **只有 `.rpyc`**：另选兼容的 [unrpyc](https://github.com/CensoredUsername/unrpyc)。可用 `--unrpyc <目录或 unrpyc.py>` 或 `UNRPYC` 指定。脚本默认使用 SDK 自带的 Python，兼容性需要时可通过 `--python <解释器路径>` 覆盖。

仅检查所选产物需要的工具。缺少工具时先说明受阻的步骤和所需版本；在已授权范围内可以用 `setup` 下载并解包指定版本。有源码时省略 `--with-unrpyc`。版本号以目标游戏为准。

```sh
node "<技能目录>/scripts/renpy.mjs" setup --sdk-version 8.5.3 --with-unrpyc
```

`--with-unrpyc` 为 Ren’Py 8+ 选用 `2.0.4`，为较早的 SDK 选用 `1.3.2`。也可单独运行 `setup --unrpyc-version <版本>`。`setup` 用系统 `tar` 解包。离线可用 `--sdk-archive` 或 `--unrpyc-archive` 指定手头的压缩包。多个版本共存时，在运行命令上加 `--sdk-version` 或 `--unrpyc-version`。

GitHub 下载失败时，主动查找同版本的可信国内镜像，核对项目、版本和归档，能获取发布方校验值时比对哈希。给 `setup` 传 `--unrpyc-mirror` 后，工具会优先尝试 GitHub，下载失败则切到所配置的 HTTPS 镜像归档。可以用 `--unrpyc-sha256` 验证所下载归档的已知 SHA-256。若手头已有同版本压缩包，用 `--unrpyc-archive` 直接安装。各来源均不可用时报告受阻步骤。

```sh
node "<技能目录>/scripts/renpy.mjs" setup --unrpyc-version 2.0.4 --unrpyc-mirror "<可信国内镜像的归档 URL>"
```

## 疑似加密或保护时的只读评估

1. 核对目标版本、容器头、公开的加载脚本和已有解包成果。区分正常归档或压缩、工具版本不匹配、自定义封装，以及有证据的加密或访问保护。文件扩展名或一次工具报错不足以判断加密。
2. 记录受影响的脚本或素材、能读的内容、判断依据与未知项。给出难度和预计投入。区分已有工具或成果能覆盖的部分、需要专门适配的部分和尚无法估时的部分。说明对翻译覆盖、补丁加载、打包或验证的影响。
3. 让用户选择是否继续深入、只做已可读部分，或暂停。确认前暂停分析或处理保护所需的额外步骤。已有可读成果可用于独立工作。

## 桌面发行包

1. 解压或复制发行包到当前游戏工作区的 `project/`。Windows/Linux 通常在启动器旁有 `game/`。macOS 的 `.app` 常见布局为 `Contents/Resources/autorun/game/`。
2. 若脚本在 `.rpa` 中，使用支持其版本的工具提取并保留相对路径。只有缺少 `.rpy` 时才执行反编译。保留原有 `.rpy`。

```sh
node "<技能目录>/scripts/renpy.mjs" decompile --src "$RENPY_WORK_DIR/project/game"
```

<a id="android"></a>

## Android APK

解包后定位实际资源目录，例如 `assets/x-game` 或 `assets/game`。在 `make-project` 前处理 `.rpa` 或缺失的 `.rpy`。以下以 `assets/x-game` 为例。

```sh
node "<技能目录>/scripts/renpy.mjs" extract-apk --apk original.apk --dst "$RENPY_WORK_DIR/extracted"
node "<技能目录>/scripts/renpy.mjs" decompile --src "$RENPY_WORK_DIR/extracted/assets/x-game"
node "<技能目录>/scripts/renpy.mjs" make-project --src "$RENPY_WORK_DIR/extracted/assets/x-game" --dst "$RENPY_WORK_DIR/project/game"
```

`make-project` 去掉 Android 的 `x-` 前缀，并跳过编译脚本、缓存和存档。有原样路径的资源时可用 `--no-prefix`。默认创建新目标目录。

## 生成翻译模板

有源码时直接使用含 `game/` 的工程。用 SDK 启动器的 Generate Translations，或通过同一个 Node 入口调用 SDK CLI。

```sh
node "<技能目录>/scripts/renpy.mjs" sdk "--" "$RENPY_WORK_DIR/project" translate chinese --empty --no-todo
node "<技能目录>/scripts/renpy.mjs" sdk "--" "$RENPY_WORK_DIR/project" lint
node "<技能目录>/scripts/renpy.mjs" sdk "--" "$RENPY_WORK_DIR/project" compile
```

`chinese` 是示例语言标识。命令和参数以当前 SDK 为准，老版可使用启动器。更新时保留手写翻译样式与补丁，并在新版验证。
