# ok-ht — 幻塔世界 Boss 自动讨伐

基于 [ok-script](https://github.com/ok-oldking/ok-script) 的 Windows 桌面自动化脚本。它通过屏幕识别和真实的鼠标/键盘输入运行《幻塔》世界 Boss 循环：返回海嘉德、选择目标、神临、按固定节奏战斗，并在确认击杀后抢限时宝箱。

> 本项目不是 ok-script 或《幻塔》的官方项目。自动化可能违反游戏服务条款并导致账号处罚，请自行评估并在允许的范围内使用。脚本不会读取游戏内存、修改客户端、调用未公开接口或绕过游戏安全机制；它只会采集窗口画面并模拟前台键鼠操作。请勿用于商业代练、账号交易或其他违规用途。

## 功能

- 每轮先打开地图点「前往海嘉德」，真实传送结束后再去「世界BOSS」。
- 从下拉列表选择目标 Boss；支持 33 个已登记 Boss 和每日 UP 外观。若目标正在重生，只等待该目标所在卡片的倒计时。
- 神临后按 `E` 切换武器、按 `W` 接近并循环输出；**神临不等待冷却**。
- 玛格玛使用单独标定的战前左转；其他 Boss 不转镜头。
- Boss 血条确认消失后立刻中断恢复/攻击，打开地图寻找并验证「虚空渊流」传送，随后自动交互、强制破解并确认。
- 整个过程是无限循环，普通异常会记录、恢复世界并继续；只有手动停止才会结束。

## 环境要求

- Windows 10/11 x64，官方 Windows 客户端《幻塔》。
- **以管理员身份运行游戏启动器和本工具**。游戏以管理员令牌运行时，非管理员进程无法正常截图和注入键鼠。
- 游戏窗口需保持前台，运行期间不要移动鼠标、按键或切换到其他窗口。
- 当前视觉资源和测试针对 **2560×1440** 游戏画面制作。其他分辨率/缩放或游戏 UI 改版后，需要重新采集并验证模板。
- 运行前请在游戏内准备好任务所需的武器、源器和传送点。任务说明会提示：宝箱位置放置南音传送点、武器「孟章」位于 3 把武器中间、装备「湮灭之星」、源器 2 装备霸体源器、源器 3 装备磁暴、保持坚毅共鸣。实际可用性取决于游戏版本与账号进度。

## 安装与启动

### 从 Release 安装

下载最新 `ok-ht-win32-release-setup-*.exe` 运行安装，或下载 `ok-ht-win32-release-*.zip` 解压后运行启动批处理。程序会请求管理员权限，这是输入和截图所需。更新由 PyAppify 根据仓库版本标签提供；也可以下载新安装包覆盖升级。

### 从源码运行

需要 Python 3.12（64 位）：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start_gui.py
```

如果使用已配置好的开发环境，可直接用其虚拟环境解释器运行 `start_gui.py`。项目不依赖任何本机绝对路径；不要提交 `.venv`、日志或个人配置。

工具会尝试从已运行的游戏客户端、Windows 卸载注册表或默认安装目录查找官方 `gameLauncher.exe`。如使用自定义/绿色安装，或自动启动未成功，请先手动启动游戏并进入可操作画面；也可以设置：

```powershell
$env:OK_HT_GAME_LAUNCHER = 'D:\Games\HT\gameLauncher.exe'
```

## 使用

1. 先启动游戏并保持可操作的世界画面。
2. 启动 `ok-ht`，在任务「世界Boss·神临讨伐」的「目标BOSS」下拉框选择目标。
3. 运行任务。首次使用建议先观察一轮，确认客户端布局、网络与角色状态正常。
4. 需要结束时在界面点击停止。停止会释放仍按住的鼠标/按键；不要直接强杀进程。
5. 可选：在 GUI 的「子会话（Child Session）」页面启用后，自动化运行在独立的 Windows 会话中，不再占用桌面的鼠标键盘。子会话分辨率固定 2560×1440（`config.py` 的 `child_session`），与识别模板一致；首次启用需管理员授权，并用 Windows 账号密码登录子会话，游戏需在子会话内启动。

脚本不会领取邮件/活动奖励、拾取掉落、出售物品或修改账号设置。Boss 宝箱有约 1 分钟存在时间，脚本会尽快执行，但网络延迟、遮挡、其他玩家抢杀或游戏改版都可能导致单轮失败并进入下一轮。

## GUI 内置功能开关（2027-01-01）

- **交互方式下拉**：`config.py` 的 `windows.interaction` 现在是列表 `["Pynput", "Genshin", "PostMessage", "ForegroundPostMessage", "PyDirect"]`；GUI 连接页显示全部选项，第一项 Pynput 仍是本项目实测默认，其余仅供实验、未在本游戏验证。
- **插件系统**：`config["plugin"] = True` 后 GUI 顶部出现“插件”页，可安装/管理 ok-script 插件。
- **Overlay 悬浮框调试**：`config["use_overlay"] = True` 启用 Win32 GDI 悬浮层，在游戏画面上框出识别到的区域；连接页也有同名开关。
- **安卓模拟器/手机捕获（暂未启用）**：曾按计划配置 `config["adb"] = {}`，但 ok-script 的设备刷新循环会在 try 块**开头**导入 `adbutils`，模块缺失时异常直接中断整次刷新，**排在后面的 PC 窗口扫描永远执行不到**，GUI 因此找不到游戏窗口（2027-01-01 实机日志复现）。已把 `adb` 从配置移除；联网装好 adb 扩展后再手动加回。
- **内置 OCR（暂未启用）**：同理，`onnxocr` 未安装时也会在初始化路径报 `ModuleNotFoundError`；已移除 `config["ocr"]`，装好扩展后再启用。
- **触发任务与诊断任务**：`trigger_tasks` 注册了默认关闭的「心跳触发器」（`tasks/support_tasks.py` 的 `SupportHeartbeatTask`，每 30 秒记录一次游戏窗口状态），任务页出现“触发器”分组；诊断任务 `ok.task.DiagnosisTask` 同时注册到一次性任务列表，可对帧率/截图/OCR 延迟/CPU 做基准测试。
- **依赖**：`requirements.txt` 已升级为 `ok-script[default,qt,adb,ocr]==3.0.34`（adb=adbutils、ocr=onnxocr-ppocrv6）。当前机器离线未能安装这两个扩展，联网后请运行 `& ..\.venv\Scripts\python.exe -m pip install -r requirements.txt`，然后把 `"adb": {}`、`"ocr": {"default": {"lib": "onnxocr"}}` 加回 `config.py` 才能打开对应页面。

## 当前流程

1. 确保世界界面，按 `M` 进入地图，点击固定坐标「前往海嘉德」`(720,1280)` 并等待至少 2 秒加载证据后确认回到世界。
2. 再开地图点「世界BOSS」`(473,1280)`，直接识别当前可见目标；否则回最左端锚点后向左扫描。
3. 可选目标若显示「重生中」，单次最多等待 30 分钟。点击「前往」→「神临」，到达判定要求真实加载证据（或 HUD 连续稳定 3 秒），**不等待神临冷却**。
4. 抵达后按 `E`，等 1 秒；玛格玛先做专属左转 1550 相对鼠标计数并等 1 秒；再按住 `W` 2 秒。
5. 长按左键 50 秒 → 按 `2` 恢复 15 秒；恢复第 13 秒按一次 `3` → 第 15 秒按 `2` 取消 → 等 0.5 秒进入下一轮攻击。
6. 血条连续消失 10 秒确认击杀。长按攻击期间确认会先松开鼠标；恢复期间确认会直接结束战斗，**不再按 `2` 取消或等待 0.5 秒**，立即去抢宝箱。
7. 开图后先找金色「虚空渊流」传送漩涡图标，再追加玩家箭头、金色几何/像素质心等后备候选。点击候选后，只有右侧出现「虚空渊流」列表，或直接进入详情且**同一帧**识别到标题和橙色「传送」按钮，才会点模板命中框中心并确认。全部候选失败会安全关图中止，不会盲传到固定坐标。
8. 确认传送加载后，识别宝箱提示（高级密码箱、太极匣·阴阳、机密魔方等），按 `F` 并识别右侧强制破解选项，点命中框中心；若出现持钥匙二次确认则点「确定」。回到可操作世界后再进入下一轮。

若单轮发生普通异常，会记录异常并尝试恢复世界，随后继续；取消/禁用信号会立即向上传播。恢复失败只记日志并继续重试。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `start_gui.py` / `launcher_common.py` | Qt 用户界面入口与两种入口共用的启动逻辑 |
| `start_mcp.py` | 开发/代理使用的无界面 MCP 入口，与用户 GUI 不要同时占用同一项目实例 |
| `config.py` | ok-script 配置、任务注册、版本号与官方启动器查找 |
| `tasks/world_boss.py` | 世界 Boss 主流程、地图/宝箱识别、战斗循环 |
| `tasks/bosses.py` | Boss 注册表、轮播顺序、真实/合成外观映射 |
| `ok_templates/` | 带 COCO 标注的完整作者截图，供修改模板 |
| `assets/templates/` | 从 `ok_templates/` 正式导出的运行模板，不要手改 |
| `tests/` | 全离线回归；`tests/fixtures/` 是公开测试所需的真实截图 |
| `tools/` | 模板导出/自检、UP 外观合成、MCP 调试客户端等开发工具 |
| `deploy.txt` / `pyappify.yml` | 发布包文件白名单与 PyAppify 构建配置 |

`logs/`、`screenshots/`、`configs/`、`.agents/`、虚拟环境、快捷方式和下载产物都属于本地数据，已被 `.gitignore` 排除。运行日志、MCP 连接文件含本机信息或访问令牌，**不要公开**。

## 常见问题（用户报障速查）

- **日志出现 `RuntimeError: 等待进入《幻塔》游戏世界超时` / `连续两次无法捕获游戏画面`：**
  任务 60 秒内既没看到世界 HUD，甚至窗口都取不到帧。按顺序排查：
  1. 游戏是否已登录并停在可操作的大世界（登录界面/选择角色界面会一直超时）；
  2. 是否启用了「子会话」：子会话需要按连接页提示用 RDP 登录子会话、在子会话内启动并登录游戏，主程序才能接管；只勾选子会话但游戏仍在主会话，或子会话里没人登录，都会出现本错误（此时设备列表 `real_hwnd:0`、`connected` 抖动）。不确定就先关掉子会话，把游戏留在主会话前台重试；
  3. 连接页是否显示已连接且分辨率 2560x1440；游戏不能最小化或被遮挡为 0 尺寸；
  4. 等待期间每约3秒会输出“仍在等待游戏世界 HUD”进度，不再静默；取帧失败保存 `ensure_world_no_frame`，按 Esc 5 次后仍未识别世界 HUD 保存 `ensure_world_hud_missing_after_esc`，60 秒超时保存 `ensure_world_hud_timeout`。把对应截图和日志一起反馈，即可判断卡在登录页、加载页还是世界 HUD 识别失败。
- **启动时弹出 `Failed to get version list: Git clone failed for __REPOSITORY_URL__`：**
  这是 v0.1.1 安装包内的一个发布缺陷：打包配置里的仓库地址占位符没有被替换，PyAppify 的更新检查会克隆占位符地址并失败。**它只影响自动更新检查，不影响自动化任务本身**；新版本安装包已在 CI 增加「发布产物占位符泄漏检查」，构建时若发现占位符会直接失败。

## 开发与测试

```powershell
# 单元测试（只读 fixtures，不启动游戏、不连接 MCP）
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v

# 校验所有 Boss 外观与导出模板
.\.venv\Scripts\python.exe tools\check_templates.py
```

测试覆盖战斗节奏、神临到达与取消、Boss 重生、地图候选与封闭验证、真实模板识别、循环恢复、玛格玛转向、宝箱界面和便携配置/发布清单。真实截图保存在仓库内，测试不依赖私人日志目录。

### 修改识别模板

1. 在 `ok_templates/` 保存完整尺寸作者截图，用 `CocoTemplateStore` 维护命名标注。
2. 用 ok-script 的 `generate_templates` / 项目的 `tools/export_templates.py` 正式导出到 `assets/templates/`，不要手写导出 PNG。
3. 运行 `tools/check_templates.py` 和完整单元测试。
4. 合成 UP 外观仅适用于真实普通蓝主模板；当前跳过集合见 `tools/synthesize_up_variants.py`。真实金 UP、真实普通蓝变体必须用实拍替换。

### MCP 开发入口

游戏和运行时都需管理员权限：

```powershell
.\.venv\Scripts\python.exe start_mcp.py
# 可选：--port 8766
```

连接元数据在 `logs/mcp/connections/`，包含访问令牌，切勿提交或发送给不可信对象。MCP 仅用于开发调试；普通用户使用 GUI 即可。

## 发布到 GitHub

仓库自带 `.github/workflows/build.yml`，推送 `v*` 标签会执行离线测试、模板校验、内联运行依赖，并用 [PyAppify](https://github.com/ok-oldking/pyappify) 在 Windows runner 生成安装包和便携 ZIP，最后发布到 GitHub Release。

```powershell
git init -b main
git add .
git commit -m "Initial public release"
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
git tag v0.1.0
git push origin v0.1.0
```

`pyappify.yml` 中的 `git_url` 必须写真实公开仓库地址（当前为 `https://github.com/201917221/ok-ht.git`），不能保留占位符：PyAppify 打包后会在 `working/pyappify.yml` 保留该地址，启动器首次运行时会据此生成 `app.json`；占位符会导致自动更新检查失败。仓库必须公开且需要带版本标签。构建时 `inline_ok_requirements` 会把 `ok-script`/`pyappify` 及其必要组件放进发布包，并从发布副本的依赖列表中移除这两项；不要手工提交 CI 生成的 `ok/`、`pyappify/`。`deploy.txt` 只允许运行必需文件进入安装包，`tests/`、`ok_templates/`、`tools/` 和私人数据不会随安装包分发。

提交前请确认 `git status --short` 中没有日志、配置、令牌或大体积测试外截图；公开仓库自身的源码和 `tests/fixtures/` 会包含游戏截图，请确认你愿意公开这些内容。

## 许可

本项目以 [ok-script License](LICENSE) 发布：Apache License 2.0 附加 Commons Clause，并包含 ok-script 的附加条款。分发、发布或提供修改版本时，请保留 ok-script 的名称与归属，并链接到 [ok-script.com](https://ok-script.com/) 或 [ok-script 项目主页](https://github.com/ok-oldking/ok-script)。PyAppify、opencv-python、Pillow 等依赖遵循各自许可；打包后的第三方组件许可文件随安装包保留。
