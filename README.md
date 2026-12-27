# 轻壁纸

一个只依赖 Python 标准库的 Windows 桌面壁纸工具：提供普通桌面窗口和命令行两种用法，支持定时轮换、立刻切换、给壁纸添加/删除标签、按标签筛选切换范围。

## 环境

- Windows 10 / 11
- Python 3.10 或更新版本
- 不需要安装任何第三方包
- 图形界面使用 Python 自带的 Tkinter；Python 3.10 的官方 Windows 安装包默认包含它

## 桌面窗口版

### 直接运行 EXE（无需安装 Python）

启动 `dist\LightWallpaper.exe` 即可。也可以在 PowerShell 中运行：

```powershell
cd D:\DSH_workspace\wallpaper_tool
.\dist\LightWallpaper.exe
```

这个 EXE 是单文件、无控制台窗口的桌面程序，内置了 Python 和 Tkinter。它和源码版共用 `%APPDATA%\WallpaperTool`，所以之前用命令行或源码版设置的壁纸目录、标签和轮换进度都会保留。`WALLPAPER_HOME` 仍可用于指定便携数据目录。

EXE 没有做代码签名。自己打包生成的文件一般可以直接运行；如果从网络下载后被 Windows SmartScreen 拦下，需要先确认文件来源可信，再选择“更多信息 → 仍要运行”。

**旧版报错与启动方式：** 单文件 EXE 会把运行库解压到应用自己的 `%USERPROFILE%\AppData\LocalLow\LightWallpaper\Runtime` 临时目录，首次启动会自动创建。新版已经修复了旧版在 DSH 工作区启动时弹出 `Could not create temporary directory!` 的问题，不需要手动创建目录，也不需要改 `%TEMP%` 或完整性级别。建议直接在文件资源管理器里双击 `dist\LightWallpaper.exe`。

如果从 DSH 的受限终端直接运行仍看到这个报错，这是 DSH 沙箱不允许它启动的子进程在 `AppData\LocalLow` 下建目录，并不是 EXE 本身的问题；用文件资源管理器启动即可。旧版发布包没有包含这个修复，请使用 2026-12-27 之后重新生成的 EXE 或压缩包。

桌面版在 Windows 上会自动声明高 DPI 感知，并按系统缩放比例（例如 150%）调整窗口尺寸、控件间距和列表行高，避免整张窗口被系统放大后发虚；字体由 Tk 按系统 DPI 自动渲染。

### 从源码运行

在项目目录运行：

```powershell
cd D:\DSH_workspace\wallpaper_tool
python wallpaper_gui.py
```

窗口是普通桌面窗口，不需要安装额外依赖。已有命令行配置时会直接读取同一个数据目录；窗口启动后默认**不会**自动切换，需要手动点击开始。

### 第一次使用

1. 点击“选择文件夹…”，选中存放壁纸的文件夹。
2. 在“切换间隔”里填写 `30s`、`30m` 或 `2h`，点击“保存设置”。不修改时默认是 `30m`。
3. 在列表里点选一张图片，在“选中图片的标签”里输入标签，再点“添加标签”。
4. 在“按标签筛选”里输入标签，点击“筛选”或按回车；列表只保留符合条件的图片，“同时具备”和“具备任意一个”分别对应命令行里的 `all` 和 `any`。

### 日常使用

| 控件 | 作用 |
| --- | --- |
| 选择文件夹… | 更换壁纸目录。选到不同目录时会先确认；确认后旧目录的标签和轮换记录会清空 |
| 保存设置 | 保存当前切换间隔；同一个壁纸目录的标签和轮换记录不受影响 |
| 立刻切换 | 按当前已应用的筛选条件，立刻切换到下一张；下一周期仍接着轮换 |
| 开始自动切换 | 先保存当前间隔，再开始计时；需要保持窗口打开。第一次切换在一个间隔之后 |
| 停止 | 取消尚未执行的定时切换，恢复设置、筛选和标签编辑 |
| 筛选 / 清除筛选 | 应用或清空标签条件；只修改筛选文字而不点“筛选”不会立即生效 |
| 添加标签 / 删除标签 | 作用于列表里当前选中的图片；删除不存在的标签只会提示，不会报错 |

界面里的用法细节：

- 标签输入框支持空格、英文逗号、中文逗号和顿号分隔多个标签，例如 `风景 夜景` 或 `风景，夜景`。带空格的单个标签请写成 `"蓝色 天空"`。
- 标签区分大小写，不能包含逗号，规则与命令行版一致。
- 自动切换运行期间，设置、筛选、标签编辑和“立刻切换”会暂时禁用，只有“停止”可用；关闭窗口也会停止定时器。
- 删除标签或收紧筛选后，原先选中的图片可能从列表里消失，这时需要重新选中图片再编辑标签。
- 窗口底部的状态栏会显示保存结果、当前筛选命中的数量和最近一次切换结果；自动切换失败时不会弹窗打断，会在下个周期自动重试并更新状态栏。

桌面窗口版和命令行版可以混用：在一边设置的目录、间隔、标签和轮换进度，另一边再次启动时都能读到。不要同时在两个窗口里运行两套自动切换。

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

当前共 33 项测试，覆盖命令行核心和 Tkinter 窗口逻辑（包括高 DPI 缩放计算），使用假的壁纸设置函数，不会改动当前桌面壁纸。测试临时文件放在项目内的 `.test_tmp`，运行结束后自动清理。

## 打包成 EXE

在项目目录运行下面的命令，会创建独立的打包环境、安装固定版本的 PyInstaller，并生成 `dist\LightWallpaper.exe`：

```powershell
cd D:\DSH_workspace\wallpaper_tool
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_exe.ps1
```

脚本需要能访问 Python 包索引以下载 PyInstaller，过程中不会改动现有 Python 环境。重复打包会覆盖旧 EXE，并生成使用 `%USERPROFILE%\AppData\LocalLow\LightWallpaper\Runtime` 作为解压目录的新单文件程序；该目录及其上级目录都不需要事先手动创建。`build/`、`dist/`、`.build-tmp/` 和 `.build-venv/` 是生成目录，已加入 `.gitignore`，不会提交到 Git 仓库；发布给同学时可以直接附带重新生成的 `dist\LightWallpaper.exe`，或把它作为 GitHub Release 附件上传。数据仍保存在使用者的 `%APPDATA%\WallpaperTool`，不会写进程序目录。

## 项目结构

```text
wallpaper_tool/
├── wallpaper.py       # 扫描、标签、筛选、轮换与命令行
├── wallpaper_gui.py   # 普通桌面窗口版（Tkinter）
├── test_wallpaper.py  # 核心与命令行测试
├── test_wallpaper_gui.py  # 桌面窗口逻辑测试
├── build_exe.ps1      # 一键生成单文件 EXE
├── dist/
│   ├── LightWallpaper.exe  # 打包产物（不提交 Git）
│   └── LightWallpaper-1.0.0.zip  # 给同学解压后运行的发布包（不提交 Git）
├── README.md
├── spec.md
├── 启动轻壁纸.bat
└── .gitignore
```

## 当前范围

当前是轻量的桌面窗口 + 命令行版本，没有做托盘菜单、系统后台服务或开机自启；图形界面和命令行的自动切换都需要保持相应窗口运行，关闭窗口即停止。AI 自动识别图片内容并打标签也不在当前版本中，后续可以在 `add_tags` 之上增加一个自动生成标签的入口，不改变现有的标签存储和筛选逻辑。
