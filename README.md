# 轻壁纸 v1.3.0

一个以 Python 标准库为基础、仅用可选 Pillow 显示图片预览的 Windows 桌面壁纸工具：提供普通桌面窗口和命令行两种用法，支持定时轮换、立刻切换、给壁纸添加/删除/改名标签、按标签筛选切换范围。桌面窗口版还能在选中图片时显示缩略图预览、检测桌面是否可见并在用户能看到壁纸时暂停自动切换计时，并提供可选的 AI 标签建议。

项目规格见 [docs/spec.md](docs/spec.md)，协作约定见 [AGENTS.md](AGENTS.md)，真实的 AI 协作记录与反思见 [docs/ai-log.md](docs/ai-log.md)。

## 环境

- Windows 10 / 11
- Python 3.10 或更新版本
- 源码版显示图片预览需要 Pillow；打包好的 EXE 已内置，无需另装
- 图形界面使用 Python 自带的 Tkinter；Python 3.10 的官方 Windows 安装包默认包含它

## 桌面窗口版

### 直接运行 EXE（无需安装 Python）

**不要直接双击工作区里的 `dist\LightWallpaper.exe`。**请用文件资源管理器打开 `dist` 文件夹，右键 `LightWallpaper-1.3.0.zip`，选择“全部解压缩”，解压到桌面或下载等普通目录（例如 `C:\Users\Countless\Desktop`），再运行解压出来的 `LightWallpaper.exe`。首次启动如果被 Windows SmartScreen 拦下，选择“更多信息 → 仍要运行”。

**不要解压到 `D:\DSH_workspace` 或 `dist` 里的任何子文件夹**（例如 `D:\DSH_workspace\wallpaper_tool\dist\LightWallpaper-1.3.0`）。那些位置仍在工作区内，解压出来的新文件还是会继承低完整性标签，错误照旧。判断方法：在资源管理器地址栏里不应再看到 `D:\DSH_workspace`，而应停在“桌面”或 `C:\Users\Countless\Desktop` 下的文件夹。

原因是：本项目的 EXE 在 DeepSeek Harness 工作区中生成，会继承 Windows 的“低完整性级别（Low Mandatory Level）”标签。Windows 启动这类 EXE 时，也会把进程降为低完整性；低完整性进程不能写 `%APPDATA%\WallpaperTool`，也不能设置桌面壁纸。典型报错是：

- `切换失败：…… Windows 没有接受这张图片（错误码 5）`
- `无法写入数据文件 …\AppData\Roaming\WallpaperTool\config.json: Permission denied`

这不是壁纸文件损坏或格式问题，不需要关闭杀毒软件、UAC 或修改系统权限，也不是换一张图片能解决的。通过资源管理器把压缩包解压到普通目录后，新文件不再带低完整性标签，就可以正常使用。

如果桌面上已有指向工作区 `dist\LightWallpaper.exe` 的快捷方式（例如 `LightWallpaper.lnk`），请删掉它，改用解压后的 `LightWallpaper.exe` 重新创建快捷方式；旧快捷方式仍会启动低完整性版本并复现错误码 5。

这个 EXE 是单文件、无控制台窗口的桌面程序，内置了 Python 和 Tkinter。它和源码版共用 `%APPDATA%\WallpaperTool`，所以之前用命令行或源码版设置的壁纸目录、标签和轮换进度都会保留。`WALLPAPER_HOME` 仍可用于指定便携数据目录。

EXE 没有做代码签名。如果文件来自网络，SmartScreen 提示与上面的完整性级别问题是两回事：在确认来源可信后选择“更多信息 → 仍要运行”即可，不必先购买证书或给 EXE 自签名。

**旧版报错：** 单文件 EXE 会把运行库解压到应用自己的 `%USERPROFILE%\AppData\LocalLow\LightWallpaper\Runtime` 临时目录，首次启动会自动创建。新版已经修复了旧版弹出 `Could not create temporary directory!` 的问题，不需要手动创建目录，也不需要改 `%TEMP%`。但请仍然先解压到普通目录再运行，避免低完整性标签导致的其他权限错误。

桌面版在 Windows 上会自动声明高 DPI 感知，并按系统缩放比例（例如 150%）调整窗口尺寸、控件间距和列表行高，避免整张窗口被系统放大后发虚；字体由 Tk 按系统 DPI 自动渲染。

### 从源码运行

在项目目录运行：

```powershell
cd D:\DSH_workspace\wallpaper_tool
python wallpaper_gui.py
```

窗口是普通桌面窗口。运行源码时，图片预览需要先安装 Pillow：`python -m pip install -r requirements.txt`；打包好的 EXE 已经内置，其他功能也不依赖第三方包。已有命令行配置时会直接读取同一个数据目录；窗口启动后默认**不会**自动切换，需要手动点击开始。

需要确认版本时，可以运行 `python wallpaper.py --version`；标题栏和命令行帮助也会显示 `v1.3.0`。

### 版本约定

- 新增用户可见的功能或行为升级时，自动增加次版本号，例如 `1.1.0 → 1.2.0`。
- 只修复问题、不增加功能时，增加补丁号，例如 `1.2.0 → 1.2.1`。
- 出现不兼容的配置或用法变化时，增加主版本号，并在 README 中说明迁移方法。
- 发版时同步更新 `wallpaper.py` 的 `VERSION`、README、测试和发布 ZIP 的文件名。

### 第一次使用

1. 点击“选择文件夹…”，选中存放壁纸的文件夹。
2. 在“切换间隔”里填写 `30s`、`30m` 或 `2h`，点击“保存设置”。不修改时默认是 `30m`。
3. 在列表里点选一张图片，列表右侧的“图片预览”会立即显示它的缩略图；切换选中、应用筛选或增删标签后会同步更新。
4. 在“选中图片的标签”里输入标签，再点“添加标签”。标签会显示在对应图片行的圆角标签块里；点击标签文字可以原地改名，点击 × 可以只删除这一个标签。
5. 在“按标签筛选”里输入标签，点击“筛选”或按回车；列表只保留符合条件的图片，“同时具备”和“具备任意一个”分别对应命令行里的 `all` 和 `any`。

### 日常使用

| 控件 | 作用 |
| --- | --- |
| 选择文件夹… | 更换壁纸目录。选到不同目录时会先确认；确认后旧目录的标签和轮换记录会清空 |
| 保存设置 | 保存当前切换间隔；同一个壁纸目录的标签和轮换记录不受影响 |
| 立刻切换 | 按当前已应用的筛选条件，立刻切换到下一张；下一周期仍接着轮换 |
| 开始自动切换 | 先保存当前间隔，再开始计时；需要保持窗口打开。桌面可见时自动暂停，累计满一个完整间隔后第一次切换 |
| 停止 | 取消尚未执行的定时切换，恢复设置、筛选和标签编辑 |
| 筛选 / 清除筛选 | 应用或清空标签条件；只修改筛选文字而不点“筛选”不会立即生效 |
| 图片预览 | 选中列表中的图片后，在列表右侧按比例显示缩略图；未选中、图片损坏或缺少 Pillow 时显示可读提示 |
| 添加标签 | 作用于列表里当前选中的图片；添加后标签会立即显示在该图片行的圆角标签块中 |
| 标签块文字 / × | 单击标签文字可原地编辑并按 Enter 保存、按 Esc 取消；点击 × 只删除该标签；自动切换运行期间不可编辑 |
| AI 建议标签 | 根据选中图片的文件名和已有标签请求候选标签；勾选并确认后才写入 |

界面里的用法细节：

- 标签输入框支持空格、英文逗号、中文逗号和顿号分隔多个标签，例如 `风景 夜景` 或 `风景，夜景`。带空格的单个标签请写成 `"蓝色 天空"`。
- 标签区分大小写，不能包含逗号，规则与命令行版一致。
- 自动切换运行期间，设置、筛选、标签编辑和“立刻切换”会暂时禁用，只有“停止”可用；关闭窗口也会停止定时器。
- 标签块空间不够时会自动换行；删除标签或收紧筛选后，原先选中的图片可能从列表里消失，此时预览会回到“未选择图片”，重新选中图片即可恢复预览和标签编辑。
- 窗口底部的状态栏会显示保存结果、当前筛选命中的数量和最近一次切换结果；自动切换失败时不会弹窗打断，会在下个周期自动重试并更新状态栏。

### 自动切换的可见性保护

自动切换只在**桌面被遮住**时计时；只要桌面可能被看到，倒计时就暂停并保留剩余时间。切换前还会再确认一次，避免用户恰好切回桌面时看到壁纸突变。

- 用户在桌面、任务栏前，或者本工具窗口、普通小窗口在前台时，计时暂停。
- 单显示器上，当前前台窗口最大化或全屏覆盖屏幕时，计时继续（最大化时露出的任务栏同样是不透明的）。
- 多显示器上，只有前台窗口覆盖全部显示器组成的整个虚拟桌面时，计时才继续；否则暂停。
- 无法确认桌面是否被完全遮住时，按“桌面可见”处理并暂停。
- 暂停时间不计入间隔。例如设置为 `30s`，看到 20 秒时切到普通窗口，剩余仍是 10 秒；再切到最大化窗口后，从这 10 秒继续。
- 操作栏右侧会显示“自动切换中 · 桌面可见，计时暂停”，底部状态栏也会提示暂停和继续。

“立刻切换”不受此保护影响，点击就会换壁纸。此保护只适用于桌面窗口版的“开始自动切换”；命令行的 `run` 没有桌面可见性检测，仍按 `run` 的间隔轮换。

桌面窗口版和命令行版可以混用：在一边设置的目录、间隔、标签和轮换进度，另一边再次启动时都能读到。不要同时在两个窗口里运行两套自动切换。

## AI 标签建议（可选）

选中一张壁纸后点击“AI 建议标签”，程序会调用兼容 OpenAI Chat Completions 的接口，只发送图片文件名和已有标签，不发送图片或其他本地文件。模型返回的候选先显示为复选列表，**只有点击“确认添加”后，勾选的标签才会写入**。

API 密钥只从环境变量读取，不会写入配置、日志或 EXE。在 PowerShell 设置后再启动源码版：

```powershell
$env:WALLPAPER_AI_KEY = "sk-你的密钥"
# 可选；不设置时默认使用 https://api.openai.com/v1 和 gpt-4o-mini
$env:WALLPAPER_AI_BASE_URL = "https://api.openai.com/v1"
$env:WALLPAPER_AI_MODEL = "gpt-4o-mini"
python wallpaper_gui.py
```

例如改用 DeepSeek：`$env:WALLPAPER_AI_BASE_URL = "https://api.deepseek.com/v1"`、`$env:WALLPAPER_AI_MODEL = "deepseek-chat"`。远程接口必须使用 HTTPS。双击 EXE 时环境变量必须在启动它的环境中已经存在：可以在同一个 PowerShell 里设置后运行 `.\LightWallpaper.exe`，或用 `setx WALLPAPER_AI_KEY "sk-你的密钥"` 等方式保存到当前用户环境变量后重新打开程序。

- 只接受 JSON 字符串列表；最多保留 3 个新标签，每个最多 20 个字符，已有标签和重复项自动忽略；空白项会被跳过。
- 返回不是 JSON 字符串列表、标签超长、含逗号或换行、请求超时、网络/HTTP 错误或没有配置密钥时，会提示“AI 建议暂不可用”，标签保持不变。
- 取消对话框或取消勾选所有候选都不会改动标签。不配置 AI 时，轮换、筛选和手动标签功能完全不受影响。

## 命令行版：快速开始

在项目目录打开 PowerShell：

```powershell
cd D:\DSH_workspace\wallpaper_tool

# 1. 设置壁纸文件夹和默认间隔（支持 JPG、JPEG、PNG、BMP，包含子文件夹）
python wallpaper.py init "D:\Pictures\Wallpapers" --interval 30m

# 2. 查看图片和编号
python wallpaper.py list

# 3. 给第 1、2 张添加标签（可一次写多个标签）
python wallpaper.py tag add 1 风景 清爽
python wallpaper.py tag add 2 风景 夜景

# 4. 只查看“风景”且“夜景”的图片
python wallpaper.py list --tag 风景 --tag 夜景

# 5. 立刻切换到筛选范围内还没看过的一张
python wallpaper.py switch now --tag 风景

# 6. 在前台定时轮换；这里用 15 分钟覆盖刚才保存的默认间隔
python wallpaper.py run --interval 15m --tag 风景
```

`run` 启动后先等待一个间隔再切换。请保持这个窗口开着，按 `Ctrl+C` 停止；关掉窗口也会停止自动切换。

## 命令

| 命令 | 作用 |
| --- | --- |
| `python wallpaper.py init "壁纸目录" [--interval 30m] [--force]` | 设置壁纸目录和默认间隔；重复初始化需要加 `--force` |
| `python wallpaper.py list [--tag 标签 ...] [--match all\|any]` | 列出图片、编号和标签，可按标签筛选 |
| `python wallpaper.py tag add 图片 标签 [标签 ...]` | 给一张图片添加标签 |
| `python wallpaper.py tag remove 图片 标签 [标签 ...]` | 从一张图片删除标签；删光后该图片的标签记录会清除 |
| `python wallpaper.py switch now [--tag 标签 ...] [--match all\|any]` | 立刻切换一次 |
| `python wallpaper.py run [--interval 15m] [--tag 标签 ...] [--match all\|any]` | 前台定时自动切换 |
| `python wallpaper.py 子命令 --help` | 查看某个命令的参数 |

### 间隔写法

`init --interval` 和 `run --interval` 接受“正整数 + 单位”：

- `30s`：30 秒
- `30m`：30 分钟（默认）
- `2h`：2 小时
- 最大一年

`init` 保存的是默认值；`run` 不写 `--interval` 就用这个默认值，写了就只在本次运行生效。

### 图片怎么指定

`tag add` 和 `tag remove` 的 `图片` 参数可以写：

- `list` 中的编号，例如 `1`；
- 相对于壁纸目录的路径，例如 `sub/b.PNG`。

**编号以完整的 `list` 输出为准。** 加上 `--tag` 筛选后，编号仍然保留原来在完整列表中的编号，方便直接拿它去加标签或删标签。

### 标签筛选

`--tag` 可以重复使用，`--match` 决定多个标签的关系：

- `--match all`（默认）：图片必须同时具备写出的全部标签；
- `--match any`：图片具备任意一个标签即可。

例如：

```powershell
# 同时有“风景”和“夜景”
python wallpaper.py list --tag 风景 --tag 夜景 --match all

# 有“风景”或“夜景”任意一个
python wallpaper.py list --tag 风景 --tag 夜景 --match any

# 筛选只影响本次命令；不会改动已经保存的标签
python wallpaper.py switch now --tag 风景 --tag 夜景 --match any
python wallpaper.py run --interval 10m --tag 暗色
```

标签规则：

- 标签按文字精确匹配，区分大小写；`风景` 和 `风景 ` 视为同一个标签（会自动去掉两端空白）；
- 标签内可以有空格，但在命令行里要用引号括起来，例如 `tag add 1 "蓝色 天空"`；
- 标签不能为空，不能包含英文或中文逗号，也不能包含换行等控制字符；
- 同一张图片重复添加同一个标签不会重复保存；
- 删除一个本来就不存在的标签不会报错，只会在输出中提示已忽略。

### 轮换规则

- 图片按相对路径排序，第一次切换从第一张开始，之后依次轮到下一张；到末尾后回到开头。
- 加筛选后只在命中的图片之间轮换；如果上次的图片不在当前筛选范围内，就从当前范围的第一张开始。
- 如果某张图片设置失败（例如文件损坏），本次会跳过它继续试后面的图片，并在输出里列出被跳过的图片。
- 所有候选图片都设置失败时，命令会报错，并保留原来的桌面壁纸和上一次的切换记录。
- 自动切换失败后不会退出，会等到下个周期再试。
- 电脑睡眠或程序卡顿导致错过多个周期时，恢复后最多切换一次，不会连续快速切换很多张。

## 数据放在哪里

默认在 `%APPDATA%\WallpaperTool`：

- `config.json`：壁纸目录和默认间隔；
- `tags.json`：每张图片对应的标签；
- `state.json`：上一张切换成功的图片和时间，用来接着轮换。

这些文件都是可读的 JSON，程序采用“先写临时文件再替换”的方式保存。不要手动改坏格式；如果格式不对，程序会提示是哪个文件有问题。

如需把数据放到别处（例如 U 盘便携使用），先设置环境变量再运行：

```powershell
$env:WALLPAPER_HOME = "D:\WallpaperToolData"
python wallpaper.py list
```

同一个终端会话中的后续命令会一直使用这个数据目录；关闭终端后失效。

## 更换壁纸目录或修复配置

```powershell
python wallpaper.py init "D:\新的壁纸目录" --interval 30m --force
```

- 新目录和旧目录相同：只更新配置里的默认间隔，标签和轮换记录保留。
- 新目录不同：标签和轮换记录按相对路径保存，换目录后不再适用，因此会一并清空。
- 旧配置文件损坏时，也可以用 `--force` 重新初始化。

## 测试

```powershell
python -m unittest -v
```

当前共 55 项测试，覆盖命令行核心、Tkinter 窗口逻辑（包括标签块的点击编辑/单标签删除、列表滚动后的点击定位与滚动位置保持、高 DPI 缩放计算、桌面可见时的暂停/续计与切换前确认、选中/筛选后的预览同步、损坏图片和缺少 Pillow 时的提示）和 AI 标签建议（假模型、无网络）。测试使用假的壁纸设置函数，不会改动当前桌面壁纸。测试临时文件放在项目内的 `.test_tmp`，运行结束后自动清理。

## 打包成 EXE

在项目目录运行下面的命令，会创建独立的打包环境、安装固定版本的 PyInstaller 与 Pillow，并生成 `dist\LightWallpaper.exe` 和带当前版本号的 `dist\LightWallpaper-1.3.0.zip`：

```powershell
cd D:\DSH_workspace\wallpaper_tool
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_exe.ps1
```

脚本会从 `wallpaper.py` 的 `VERSION` 读取版本号，并组装发布用 ZIP；需要能访问 Python 包索引以下载 PyInstaller 与 Pillow，过程中不会改动现有 Python 环境。重复打包会覆盖旧 EXE，并生成使用 `%USERPROFILE%\AppData\LocalLow\LightWallpaper\Runtime` 作为解压目录的新单文件程序；该目录及其上级目录都不需要事先手动创建。`build/`、`dist/`、`.build-tmp/` 和 `.build-venv/` 是生成目录，已加入 `.gitignore`，不会提交到 Git 仓库；发布给同学时可以直接附带重新生成的 `dist\LightWallpaper-1.3.0.zip`，或把它作为 GitHub Release 附件上传。数据仍保存在使用者的 `%APPDATA%\WallpaperTool`，不会写进程序目录；AI 配置只在使用者自己的环境变量里，不会打进 EXE。

## 项目结构

```text
wallpaper_tool/
├── AGENTS.md          # AI 与贡献者协作约定
├── ai_tags.py         # 可选 AI 标签建议、本地校验和环境变量配置
├── wallpaper.py       # 扫描、标签、筛选、轮换与命令行
├── wallpaper_gui.py   # 普通桌面窗口版（Tkinter）
├── test_ai_tags.py    # AI 建议的假模型与边界测试
├── test_wallpaper.py  # 核心与命令行测试
├── test_wallpaper_gui.py  # 桌面窗口逻辑测试
├── build_exe.ps1      # 一键生成单文件 EXE
├── requirements.txt   # 源码版预览所需的 Pillow 固定版本
├── dist/
│   ├── LightWallpaper.exe  # 打包产物（不提交 Git）
│   └── LightWallpaper-1.3.0.zip  # 给同学解压后运行的发布包（不提交 Git）
├── docs/
│   ├── spec.md        # 一页项目规格与验收标准
│   └── ai-log.md      # 真实的 AI 协作过程与反思
├── README.md
├── 启动轻壁纸.bat
└── .gitignore
```

## 当前范围

当前是轻量的桌面窗口 + 命令行版本，没有做托盘菜单、系统后台服务或开机自启；图形界面和命令行的自动切换都需要保持相应窗口运行，关闭窗口即停止。AI 只提供可选的标签建议，不查看图片内容，不自动挑选下一张壁纸，也不做聊天助手；模型返回的标签必须经用户勾选确认才会写入。
