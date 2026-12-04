# 字体、界面和运行时字符串

## 字体和布局

- 检查对白、角色名、菜单和小字号界面的字体与字重。缺字时选覆盖实际译文的 CJK 字体，并核对再分发许可。公开分发可选授权合适的思源黑体或 Noto Sans CJK SC。
- 优先用项目现有样式。需要保留原字体的拉丁字符观感时，用 `FontGroup` 给所需 Unicode 区间指定中文字体，并检查全角标点、生僻字和按钮溢出。按语言切换样式时可用 `translate <lang> style`。
- `node scripts/renpy.mjs patch-project` 适用于与它预期结构相符的 `gui.rpy` 和 `screens.rpy`。用 `--font`、`--font-bold` 指定 `game/` 下的字体路径，`--font-source` 从指定目录复制字体，目的地由 `--font`、`--font-bold` 决定。按需关闭脚本中的字体或界面补丁（见 `--help`）。自定义界面手动适配，检查生成的改动再编译。

## 语言设置

优先沿用现有选择器。需要新增时用 `Language("chinese")` 切到目标语言，用 `Language(None)` 切回原文。仅在项目要求默认中文时设置首启默认语言，例如在支持的 SDK 中设置 `config.default_language`。用 `node scripts/renpy.mjs patch-project` 时显式指定 `--languages`，需保留原默认设置时加 `--default-language none`。验证干净首启和已有偏好下的切换。

## 漏翻字符串

搜索运行时残留的原文。可编辑源脚本时，用 Ren’Py 的 `_()` 等本地化标记让生成器收录字符串。已经走 Ren’Py 翻译查找的字符串可用 [补翻模板](../assets/zz_extra.example.rpy) 添加遗漏的 `old`/`new` 对。运行时拼接或未经过翻译查找的文本，需要修正调用点并在游戏里验证。已有相同 `old` 时更新现有条目。
