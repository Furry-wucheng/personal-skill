# 平台交付

<a id="desktop"></a>

## 桌面 · Windows / macOS / Linux

### 装回已有原版

在干净的同版本桌面发行包副本中安装补丁，从原启动器验证。按改动范围选择汉化文件的组织方式。

- **纯文本汉化**可以合成一个 `.rpy`。前提是目标引擎能加载散装脚本，翻译 ID 匹配原版，字体覆盖中文，游戏能启用目标语言。保留对白翻译块以及必要的 `translate <lang> strings`，把单文件放进 `game/tl/<lang>/`。首次启动时用原有入口启用中文。
- **完整汉化**把需要的译文、字体、语言入口和界面适配一起交付。按 `game/` 相对路径复制是一种交付形式。若用户要单文件，优先将可追加的适配脚本编译为 `.rpyc` 或 `.rpymc`，连同译文和字体放进一个 `.rpa`，玩家复制进 `game/` 即可。编译只在构建副本执行。

制作 `.rpa` 时，在构建副本声明 `build.archive("zh_patch", "all")`，用 `build.classify` 把补丁编译脚本以及它引用的字体、图片归入 `zh_patch`。例如 `build.classify("game/tl/chinese/**.rpyc", "zh_patch")`。按实际清单增加其他路径，确认现有规则的匹配顺序，并把构建用声明排除在补丁之外。用 SDK 正常执行分发构建并从成品的 `game/` 取出 `zh_patch.rpa`。只把这一份 `.rpa` 装进干净原版副本，再检查实际读取到的是汉化内容。

如果必须替换已有界面脚本，核对原版资源的位置和加载优先级。只有单文件试装通过，才把它交付为单文件补丁。其他情况说明冲突具体在哪，再确认改用覆盖补丁或完整发行包。

### 生成完整发行包

在当前游戏的 `.vnwork/<游戏工作区>/` 下准备干净的构建副本，装入汉化，保留已有 `.rpyc` 和游戏资源，排除试玩存档、缓存、测试脚本和日志。检查 `build.classify` 对译文、字体及其他新增文件的实际分类。Windows 可以用 SDK 启动器的 Build Distributions，或在 SDK 目录执行下面的命令。把示例路径替换成实际路径。

```powershell
.\lib\py3-windows-x86_64\python.exe renpy.py launcher distribute "D:\games\.vnwork\Game-1.0\build-stage" --package win --destination "D:\games\.vnwork\Game-1.0\build-output" --no-update
```

Windows/Linux 合包可用 `--package pc`。从完成的 ZIP 解压到新目录，双击产物自带的 `.exe` 验证启动、菜单、对白和字体。其他桌面平台也用该平台的游戏入口验证，再交付对应产物。

<a id="android"></a>

## Android

- **有可构建工程时**，在构建副本装入汉化，通过 Ren’Py 启动器配置配套 RAPT、Android SDK、JDK 和签名，再构建可安装 APK。应用商店要求 AAB 时，构建并交付 AAB。
- **沿用现有 APK 时**，准备 Android SDK Build-Tools（`zipalign` 和 `apksigner`）、兼容的 Java 和签名密钥。`build-apk` 串联编译、检查、注入、对齐、签名和回验。

```sh
node "<技能目录>/scripts/renpy.mjs" build-apk --project "$RENPY_WORK_DIR/project" --src original.apk --out "$RENPY_WORK_DIR/build-output/localized.apk" --language chinese --scripts screens.rpyc --fonts NotoSansSC-Regular.ttf --build-tools path/to/android/build-tools/version --keystore path/to/release.jks
```

从任务工作目录运行，先[设置当前游戏的 `RENPY_WORK_DIR`](first-time.md)，换成实际的技能和工具路径。用实际新增或修改的文件替换 `--scripts` 和 `--fonts`，没有改动时可省略。字体列表相对于 `game/font/`，其他文件用 `--extra` 指定为 `game/` 下的相对路径和本地文件路径，例如 `--extra "images/logo.webp=$RENPY_WORK_DIR/logo.webp"`。布局需要手动指定时，传 `--apk-root` 和 `--path-prefix`。Java 默认从 `JAVA_HOME` 或 `PATH` 查找，签名口令可交互输入或通过 `--ks-pass-env`、`--key-pass-env` 指定环境变量名。回验通过后将 APK 放到交付位置。

需要手动控制步骤时，分别用 `pack-apk` 和 `verify-apk`，中间运行 `zipalign`、`apksigner sign` 和 `apksigner verify`。注入和回验应传相同的语言、文件及布局参数。

覆盖升级须沿用兼容的包名和签名，并检查 `versionCode`。签名与原版不同的汉化 APK 无法直接覆盖原版。用设备或模拟器验证实际安装和启动。

<a id="environment"></a>

## 构建和验证环境

| 所选交付 | 构建和验证所需环境 |
| --- | --- |
| 桌面直装 `.rpy` | 同版本可运行原版。脚本准备阶段按需使用反编译工具；用原引擎即可验证松散补丁。 |
| 桌面直装 `.rpa` 或完整 ZIP | 目标版本兼容的 Ren’Py SDK 和可构建副本。直装包还需要干净原版，完整包需要对应平台的可运行环境。 |
| Android 源工程重建 | 匹配的 Ren’Py SDK、RAPT、Android SDK、JDK 和适用的签名。 |
| Android 注入原 APK | 原 APK、能产出兼容脚本的 Ren’Py SDK、Android Build-Tools、Java 和适用的签名。 |
| Android 实机验证 | 能安装目标产物的设备或模拟器。缺少设备可完成结构和签名核验，交付时注明安装和启动验证的状态。 |

缺少原版、工具、签名或目标环境时，报告具体缺项和受影响的产物。先在已有权限范围内处理其余步骤，测试环境缺失时注明实测范围。最终玩家收到的是复制即用的补丁、解压即玩的桌面包，或可安装的 APK。
