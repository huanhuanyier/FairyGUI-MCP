# FairyGUI MCP 操作说明：项目结构与组件归属规则

本文是 FairyGUI MCP 的执行者规则，用于指导 AI 或自动化脚本在 FairyGUI 项目里读取、创建、移动、校验 UI 包、组件、模板和资源。

它不属于某一个游戏项目的私有规则。之后在其他项目中引用 FairyGUI MCP 时，也应优先遵守本文。

## 适用范围

- `FairyGUI 项目`：包含一个 `.fairy` 工程入口文件与 `assets/` 的工程目录，例如 `UIProject.fairy` 或 `FGUIProject.fairy`。
- `FairyGUI 包`：`assets/<package>/` 下带有 `package.xml` 的一级目录，通常对应一个系统、模块或公共资源库。
- `全屏界面组件`：玩家一次看到的单一完整界面或主弹窗入口，例如主城、庇护所、搜索街区、人物关系、死亡档案等。
- `模板组件`：被多个页面或节点复用的按钮、卡片、资源项、状态条、进度条、弹窗零件、icon 槽位组件等。

## 工程入口与目录语义

`UI_PROJECT_PATH` 必须指向 FairyGUI 工程根目录，也就是同时包含 `.fairy` 工程入口文件和 `assets/` 的目录。

常见工程结构语义：

| 路径 | 中文含义 | MCP 操作规则 |
|---|---|---|
| `*.fairy` | FairyGUI 项目入口文件 | 用于确认工程类型、版本和项目根目录；文件名可随项目变化，例如 `UIProject.fairy` 或 `FGUIProject.fairy` |
| `assets/` | 正式包资源目录 | 一级子目录通常就是 FairyGUI 包，必须结合 `package.xml` 判断 |
| `settings/` | 项目配置目录 | 读取适配、发布、代码导出等配置，不要静默改写 |
| `.objs/` | 编辑器工作区、缓存或元数据 | 不当作正式运行时资源来源 |
| `Font/` | 字体源文件或工具目录 | 只在字体资源处理时读取，不当作普通 UI 包 |

发布配置以项目自己的 `settings/Publish.json` 为准。若存在代码前缀、成员前缀、发布路径或二进制发布配置，例如 `UI_`、`m_`、`..\trunk\bin\res\fg`，MCP 在发布或生成代码前必须先读取并说明，不得按默认值覆盖。

## 操作前必须先判定系统与包

当用户一次提供一个或多个效果图、布局合同、组件 JSON 或模板注册表时，FairyGUI MCP 执行前必须先判断它们属于哪个系统。

判断优先级：

1. 用户显式给出的系统名最高。
2. 用户未给系统名时，按页面语义、导航归属、运行时数据域和组件复用边界判断。
3. 判断不明确时，只追问一个边界问题，避免把不同系统误塞进同一个包。

执行规则：

- 同一系统的多个全屏界面可以放在同一个 FairyGUI 包内。
- 不同系统的效果图必须新建不同 FairyGUI 包，不能把所有页面和模板都放进一个包体。
- 包体代表系统边界，包根目录代表该系统的全屏页面入口，包内文件夹代表该系统的复用组件库。

## 包根目录与模板文件夹

全屏界面组件必须放在对应 FairyGUI 包根目录下。

模板组件、复用组件、按钮、卡片、资源项、状态条、进度条、弹窗零件、icon 槽位组件等不得直接放在包根目录，必须放入该包内的模板或组件文件夹。

推荐目录语义：

| 目录 | 中文含义 | 使用规则 |
|---|---|---|
| 包根目录 | 页面入口层 | 只放全屏界面组件或该系统的主弹窗入口 |
| `Com` / `Component` / `xxxCom` / `Part` | 复用组件层 | 放模板组件、页面局部组件、按钮、卡片、状态项等 |
| `wm_res` | 正式替换美术资源 | 放已经进入正式替换链路的图片资源 |
| `res` | 临时或分类资源 | 放临时替换图、过渡素材或按用途分类的素材 |
| `old_res` | 旧资源 | 放历史资源，只在迁移或兼容时读取 |

公共基础组件应优先放入公共包，例如 `Common`。业务系统包应只承载本系统页面和本系统私有模板。设计参考包，例如 `ADesign`，只作为效果图、参考图、标注图存放地，不应当作为运行时组件包。

## 系统包初始化

优先使用 FairyGUI MCP 的稳定新建包工具：

```text
fg_create_package(
  package_name="SearchStreet",
  display_name="搜索街区",
  package_id="pkgsearch"
)
```

`fg_create_package` 的中文定位是“稳定新建包工具”。它会按系统边界创建 `assets/<package>/`、`Com/`、`wm_res/`、`res/`、`old_res/` 和初始 `package.xml`，登记稳定包 ID，并向 MCPBridge 通信目录排队一次编辑器 reload 命令。

如果 MCP 连接不可用，或需要在无编辑器环境下做文件级 fallback，可以使用项目流水线脚本：

```powershell
python scripts/fairygui_system_package_pipeline.py `
  --project-root D:\末日降临UI测试\FGUIProject `
  --package-name SearchStreet `
  --display-name 搜索街区
```

这个脚本的中文定位是“系统包初始化器”，英文技术名是 `fairygui_system_package_pipeline.py`。它的作用也是按系统边界创建 `assets/<package>/`、`Com/`、`wm_res/`、`res/`、`old_res/` 和初始 `package.xml`，但它不经过 MCP 工具层。

无论使用 `fg_create_package` 还是脚本，都只代表文件级初始化和刷新命令排队成功，不代表 FairyGUI 编辑器已经真实识别、刷新、打开或预览该包。运行后仍必须继续执行编辑器级验证：刷新项目或包、校验组件 XML、打开目标页面组件、预览并截图。

执行约束：

- 新系统页必须先判定系统归属，再决定包名。
- `fg_create_package` 和脚本默认都拒绝覆盖已有包；需要重写已有包的 `package.xml` 时必须显式传入 `overwrite` / `--overwrite`。
- 新包 ID 必须稳定、可追踪、不可与已有包重复。能显式给出 `package_id` 时优先显式给出。
- 新包内全屏页面组件仍放包根目录，私有组件放 `Com/`，正式替换资源放 `wm_res/`。

## 资源事实源

`package.xml` 是 FairyGUI 包资源的事实源。文件存在不等于资源可用，必须确认资源已经登记在 `package.xml` 中。

执行检查：

- 创建或导入资源后，必须检查对应 `<resources>` 节点。
- 需要给运行时使用的组件或资源，应确认资源已登记，必要时确认 `exported="true"`。
- 如果目录里有文件，但 `package.xml` 的 `<resources/>` 为空，必须警告或失败；这类包不能当作可用运行时包。
- 读取项目结构时，优先通过 `fg_list_packages`、`fg_get_package_info`、`fg_list_resources` 交叉确认，而不是只扫描文件名。

## 命名约定

优先遵守项目已有命名。无法判断时使用以下通用前缀：

| 前缀 | 中文含义 | 示例 |
|---|---|---|
| `btn_` | 按钮 | `btn_search` |
| `text_` / `txt_` | 文本 | `text_title` |
| `lst_` | 列表 | `lst_rewards` |
| `com_` / `Com_` | 复合组件 | `com_resourceItem` |
| `bar_` | 进度条 | `bar_hp` |
| `c` / `c_` | 控制器 | `c_state` |
| `lod_` / `loader_` | 装载器 | `loader_icon` |
| `img_` | 图片 | `img_bg` |
| `mc_` | 动画或影片剪辑 | `mc_unlock` |

FairyGUI 编辑器自动生成的 `n...` 名称只能视为临时机器名，不能作为规范命名样例。生成组件时，如果节点需要给程序、策划或后续 AI 识别，必须提供稳定、可读、可追踪的名称。

## 设计尺寸与适配

不要硬编码单一分辨率作为校验标准。

FairyGUI 项目可能同时存在：

- 项目默认适配尺寸，例如 `1136x640`。
- 单个组件设计画布尺寸，例如 `1334x750`、`390x844`。
- 预览设备尺寸或运行时适配尺寸。

MCP 操作时应把这些尺寸区分为不同字段或不同上下文。校验时只检查组件自身坐标是否合理，不应因为它不等于项目默认尺寸就直接判错。

## MCP 操作检查清单

读取项目前：

1. 用 `fg_editor_status` 确认编辑器与插件连接状态。
2. 用 `fg_list_packages` 查看包列表。
3. 用 `fg_get_package_info` 读取目标包资源结构。
4. 用 `fg_list_resources` 或 `fg_search_component` 确认目标组件、模板和资源是否已存在。

创建或修改组件前：

1. 先判定系统归属与目标包。
2. 全屏界面组件写入包根目录。
3. 模板组件写入包内模板或组件文件夹。
4. 图片输入位优先使用 loader，不用 graph 伪装图片槽位。
5. 缺正式资源时，使用醒目的红色占位资源或红色占位图形，并明确标记为调试/缺资源信号。

谨慎写入规则：

- `fg_patch_component` 的中文定位是“组件安全补丁工具”。它不是整文件覆盖工具，只接受结构化 `operations_json`。
- 默认必须先用 `apply=False` 做 dry-run，读取返回 JSON 里的 `diff`、`operations` 和 `operation_count`，确认修改范围只包含目标节点。
- 只有确认 diff 后，才允许用 `apply=True` 写入。写入时工具会创建 `.mcp_backups/` 备份，写后重新解析 XML 并执行组件校验；如果出现新增错误，默认会回滚并返回 `VALIDATION_FAILED_ROLLED_BACK`。
- 当前 V1 支持两类操作：`set_attr` 修改单个节点属性；`replace_attr` 批量替换属性值。允许修改的属性集中在文本、坐标、尺寸、字体、颜色和资源引用，不能任意改 XML 结构。

创建或修改组件后：

1. 用 `fg_validate_component` 校验组件 XML。
2. 用 `fg_editor_reload` 刷新项目或包。
3. 用 `fg_editor_open_component` 打开目标组件。
4. 用 `fg_editor_preview` 或 `fg_editor_start_test` 预览。
5. 用截图工具记录编辑器画布或预览结果，便于人工确认。

编辑器定位与截图验收：

- `fg_editor_capture_state` 的中文定位是“截图验收编排工具”。它会按顺序打开组件、启动 F5 预览、按 `controller_name + page_index/page_name` 切换状态并截图，返回包含 `screenshot_path` 的 JSON。需要证明某个控制器状态可见时，优先使用它，而不是手工串多次命令。如果 FairyGUI/Unity 的预览画布截图触发 Texture2D 裁剪异常，工具会退回 Python 端编辑器窗口截图，并在 JSON 中标记 `fallback=true`、`capture_source=editor_window_fallback` 和原始 `preview_capture_error`。
- `fg_editor_select_node` 的中文定位是“节点定位工具”。它支持按 `name`、`id` 或 `path` 选中当前组件里的节点；路径使用斜杠，例如 `Panel/title`。它能更新画布 selection，但 FairyEditor 的右侧检查器面板是否同步仍受私有 API 限制。
- `fg_editor_jump_resource` 的中文定位是“资源跳转工具”。它支持按 `resource_name`、`resource_id` 或 `resource_path` 三选一定位包内资源。组件资源最可靠；图片、字体等非组件资源是否产生可见跳转取决于 FairyEditor 内部文档支持，必须读取返回 JSON 的 `jumped` 和 `warning`。

如果编辑器连接不可用：

- 可以退回文件系统解析和 XML 校验。
- 必须明确说明“本轮没有完成编辑器级校验”。
- 不能把文件系统校验描述成 FairyGUI 编辑器真实通过。

## 失败策略

涉及包、资源、模板、资产映射和组件生成时，宁可早失败，也不要静默兜底。

必须直接报错的情况：

- 目标包无法判定。
- 目标包没有 `package.xml`。
- 资源文件存在但没有登记进 `package.xml`。
- 模板组件被写入包根目录。
- 全屏界面组件被误写入模板文件夹。
- 节点声明了模板不支持的资产槽位或绑定字段。
- 必需资产、必需绑定、必需模板缺失。

报错信息必须包含：文件路径、字段路径、期望值、实际值，以及建议修复动作。
