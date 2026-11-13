# 单用户A桌面录制套件

## 已实现与当前状态

独立入口、配置校验、三种录制配置、客户端动作适配、后台编码轮询、Allure及JSON/Markdown人工验收清单已实现。
该套件不修改Excel，不加入普通API回归，也不会修改A的密码或自动下载录制产物。
按用户补充的前置顺序，每个场景另建两个独立测试账号用于验证授权；它们不会替代客户端账号A，也不要求实际入会。

**当前尚未完成真实客户端录制验收。** 2026-11-03检查与会前校准结果：

- 客户端EXE存在。computer-use只读查询能发现好视通云会议3.45窗口，但控件树只有两层Pane。
- 窗口截图读取曾返回`FrameArrived timed out`，置前检查返回`window is not a usable app window`，无法据此校准共享/录制控件。
- `.venv-desktop`隔离环境已安装pywinauto、RapidOCR及依赖，模型加载和pip依赖检查通过；系统Python未被修改。
- 项目自身的截图诊断已成功。已校准账号菜单、个人信息关闭按钮、OCR识别用户名hzk00、云会议室标签、搜索开关和搜索输入框。
- 已实际输入并识别`DR-calibration-only`测试搜索词，之后清空搜索、恢复会议列表，未加入任何会议。
- 修复了同进程提示/阴影窗口干扰、UIA遗漏个人信息模态窗口、鼠标遮挡文字及会议搜索的动态OCR区域问题。
- 加入按钮只匹配目标会议行，避免点击列表中其他会议的加入按钮；尚待新会议实测。
- 定位配置`calibrated=false`，运行开关`enabled=false`；均保留初始状态。
- 原素材已复制到项目，SHA-256与源文件一致。MP4头部时长约552.6秒，已通过可读性和时长检查。
- 当前API为`http://192.168.6.110:28080`，`GET /api/v1/room/record-summaries/room`实际返回HTTP404。
  固定账号hzk00查询成功，但该环境不能完成4.40录制结果验收。新增只读接口能力预检，失败时不会创建测试会议室。

代码测试通过不能替代控件校准、实际三模式执行和人工内容验收。三个场景各连续3轮的真实试运行尚未完成。

## 素材与准备

当前`config.ini [desktop_recording]`使用项目根目录相对路径，随项目移动有效：

```ini
document_file = assets/desktop_recording/document/Testlink详细使用介绍.pptx
media_file = assets/desktop_recording/video/测试视频-改了倒计时地方.mp4
```

PPTX约3.47MB，MP4约60.33MB。原文件未移动或修改。运行时记录所用副本的路径、大小和SHA-256。
可改为其他绝对路径；不能只将客户端EXE单独复制到项目，应使用完整安装目录。

需准备：已在同一被测环境设置自动登录的A、可用摄像头、解锁的Windows交互桌面。
运行期间保持客户端可见，不进行其他鼠标键盘操作。客户端不能已经处于其他会议。
不操作登录密码框、系统权限提示或安全桌面。若自动登录失效，由人工恢复。

安装独立依赖（普通API套件无需这些库）：

```powershell
python -m pip install -r requirements-desktop.txt
```

本机已准备好的隔离环境可以直接使用：

```powershell
.\.venv-desktop\Scripts\python.exe run_tests.py --suite desktop-recording --desktop-inspect --no-open-report
```

pywinauto提供UIA操作，OpenCV提供窗口内模板匹配。自绘界面的动态账号/会议名称/会议号可用RapidOCR识别；
静态按钮模板不能代替动态会议身份核验。MP4/MOV直接读取媒体头时长，不会播放素材；其他格式需已有ffprobe。

## 控件诊断与校准

先恢复客户端至可操作的自动登录主界面，再执行：

```powershell
python run_tests.py --suite desktop-recording --desktop-inspect --no-open-report
```

诊断连接或启动客户端，导出当前进程窗口的控件树和Allure截图，不入会、不创建会议室、不调用接口写操作。
诊断不自动填写账号密码，也不枚举其他应用的控件。

定位配置为`data/desktop_recording_locators.json`。仓库中的UIA文字是候选，未视为实测成功。
在实际客户端验证每个动作和状态后才能将`calibrated`改为`true`。需完成主界面、选择会议、入会、
摄像头、四类共享及停止、停止/重新录制、结束会议的完整定位校准。

支持三种定位。例如：

```json
{
  "uia": {"title_re": "^共享$", "control_type": "Button"},
  "window_re": ".*"
}
```

```json
{
  "image": "assets/desktop_recording/locators/share-button.png",
  "window_size": [1320, 640],
  "region": [0, 500, 960, 140],
  "confidence": 0.94
}
```

上述图像路径、窗口尺寸和区域只是格式示例，必须替换为本机实际校准数据，仓库未生成虚构图像。
图像尺寸不匹配、多处匹配或截图空白时拒绝操作。所有区域为目标窗口内部像素，不使用固定桌面坐标。

动态文字可用`{"ocr":"{room_name}"}`或`{"ocr":"(?<!\\d){room_id}(?!\\d)"}`，
占位符从当前运行上下文填充；只在绑定客户端的窗口内识别。A的身份使用`{account}`。
OCR多处命中也会阻断，不能随便选第一项。

白板可定位完整UIA画布，或通过已验证图像锚点加`canvas_region`指定画布范围。
该区域必须位于已校准窗口内；简单标记只在画布中间绘制，不把按钮边界当成画布。

校准状态时必须使用实际状态的唯一特征：

- `document_active`应证明页面已加载，不能只识别文件选择框中的文件名。
- `media_active`应证明正在播放，不能只识别播放器窗口存在。
- 共享停止后还会验证之前的active状态消失。
- `recording_on`和`recording_off`必须互斥。
- `premeeting`用于证明已退出会议，`meeting_identity`必须包含本轮会议身份。

## 执行

预览不会启动客户端、调用API或创建报告；不要求enabled=true：

```powershell
python run_tests.py --suite desktop-recording --recording-mode all --test-version 4.40 --collect-only
```

环境、素材和定位就绪后，设置`enabled=true`：

```powershell
python run_tests.py --suite desktop-recording --recording-mode all --test-version 4.40
```

模式也可使用`full`、`user-merge`、`user-split`分别执行。只影响本次执行版本，不改写普通回归配置。
为避免越版本使用，本套件只接受4.40版本族；`--skip-preflight`不会绕过桌面套件自身校验。

每种模式均新建独立会议室、授权固定A为管理员并回读验证；不使用`[record] room_id`或`[control] room_id`。
完整模式使用recordMode=1；合流使用4；分流使用8。两种指定用户模式均仅指定A并启用额外全局录制。
三个模式都自动录制、关闭文件切片。A的账号只查询、授权，不调用用户新增/更新接口。

### 六步会议室前置（2026-11-03补充）

主要接口严格按以下顺序调用，必要的用户反查穿插在对应操作之后：

1. `POST /api/v1/department/list`：分页查询，提取唯一根组织的departId，不写死1。
2. `POST /api/v1/room/addRoomInfo`：在提取的组织下创建独立会议室。
3. `POST /api/v1/user/addBatch`：独立随机前缀新增2个测试账号。当前环境响应userId可能为null，随后按返回用户名查询实际落库ID。
4. `POST /api/v1/room/authUser`：授权固定A为管理员、批量账号分别为管理员和参会人。
5. `POST /api/v1/room/editRoomRecordSettings`：完整/合流/分流模式；指定名单只包含实际入会的A。
6. `GET /api/v1/room/queryRoomRecordSettings`：回读模式、自动录制、指定名单、额外全局开关和切片配置。

最后逐个用户调用会议权限查询，确认目标会议室存在。批量测试账号密码为随机值，只用于创建，不更改A的保存登录状态，也不写入报告。

可以只执行这条API前置，不启动客户端、不执行录制：

```powershell
.\.venv-desktop\Scripts\python.exe run_tests.py --suite desktop-recording --recording-mode all --desktop-prepare-only --no-open-report
```

`--desktop-prepare-only`是显式的前置执行入口，不要求enabled=true，也不以录制摘要404阻断创建。
此入口使用当前实际配置版本，记录`execution_scope=api-preparation-only`与`automated_status=prepared`，不表示录制功能验收通过。
完整端到端入口仍检查enabled、控件校准和录制查询能力，不跳过后置验收。

实际前置验证：3条通过；完整录制会议室10414、合流10415、分流10416。
合流/分流回读recordUsers均为hzk00的实际ID1000000034，enableExtFullRecord=true。
报告：`reports/desktop-recording-20261103-113534-a204c3/allure-report`。
首次验证因addBatch响应userId=null中止，原始报告和最初创建的10411/10412/10413及账号保留供核查，未删除。

共享顺序为桌面、白板、文档、影音；每项确认成功后保持5秒，停止并确认后间隔5秒。
摄像头保持开启。停止录制确认后等待10秒，再次录制确认后保持10秒，由客户端结束会议。
API同时检查实际用户/管理员身份、摄像头广播状态、录制状态和会议关闭状态。
录制按钮不会盲目重试。收尾不能确认结束时，后续场景阻断。

## 后台查询与人工验收

按本轮动态会议室和时间窗口查询所有摘要、任务和文件，分页检查不重复、不提前结束。
录制类型1/3均查询；所有已发现任务必须完成并关联文件，不接受只完成一部分的结果。
每10秒轮询，最长600秒；连续两次文件标识集合稳定后结束。
分流要求A的单用户文件以及全局文件；单用户文件归属其他用户直接失败。
合流与额外全局产物无法仅凭元数据区分时，明确交给人工核查，不伪造额外验证结论。

产物位于独立目录：

```text
reports/desktop-recording-日期时间-唯一编号/
├─ allure-results/
├─ allure-report/
└─ 场景-唯一编号/
   ├─ handoff.json
   └─ handoff.md
```

每个场景从前置阶段就保存清单，失败也保留阶段、最后响应、部分产物、截图及收尾异常。
原始错误不会被收尾错误覆盖。缺少素材/登录等前置条件时，不创建会议室。
会议室、用户和录制文件不自动删除；创建的测试会议在正常结束或失败收尾时尽力关闭。

JSON含配置、素材校验、会议室/A、会议实例、每项动作起止时间、录制启停时间、所有摘要/任务/文件。
Markdown列出文件及原始访问链接和人工核查项；访问URL中的IPv4/IPv6组合保留原值，不自动请求文件。
如果下载URL不可用，按会议室/groupId/recordId/fileId在后台定位，不假设downloadUrl一定有效。

人工负责下载、播放、共享内容、影音声音画面、录制分段以及额外全局产物检查。
自动检查通过后`manual_status`仍为“待验收”，不能据此宣称业务最终验收通过。

## 验证记录

核心及现有回归单元测试152条通过，包含3种模式状态机、预检无写入、文件时长、配置非法值、
共享失败收尾、收尾失败阻断、编码超时、串会串用户、产物缺失、分页重复、录制按钮不盲目重试。
另覆盖六个前置接口顺序、addBatch空ID反查、仅API前置不操作桌面、UIA文字正则和automation ID过滤。
这些使用受控替身验证逻辑，不表示Windows真实客户端已通过。

已执行专用入口的禁用状态检查：3条均明确报告`enabled=false`环境阻塞，未调用API或操作客户端，
生成独立Allure及3份人工清单。会前诊断报告：`reports/desktop-recording-20261103-111349-5e4b46/allure-report`。
还需确认支持4.40录制接口的目标地址与客户端登录环境一致，之后完成会中控件校准，再进行每种模式3轮真实试运行。
