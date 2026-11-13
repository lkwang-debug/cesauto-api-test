# 按CES执行版本筛选用例

## 2026-11-11：四档小版本及历史接口补强

当前支持4.39.7组、4.39.8、4.40.0、4.40.1。`execute_version=4.40`严格等同4.40.0，不能使用4.40.1专属字段及断言；构建号按前三段选择协议，未审计的4.40.2等版本拒绝执行。
9个历史接口新增58条，最低版本4.39.7；新增授权、任务配套5条最低版本4.40.1。另6条聊天导出留档用例因缺少定制客户端停用，不测试、不需要配置。
当前已只读核实部署为4.40.1.3，config.ini执行版本设置为4.40.1；本轮不实测旧版本。
旧版原有用例的请求、提取、断言及运行标记由指纹检查保护，新增历史用例合理增加旧版覆盖。
以下历史记录中的执行配置“4.40”不能作为后端确为4.40.0的证明。当前用法见[接口覆盖与4.40.1说明](api-coverage-and-4401.md)。

## 2026-11-06：本轮接口变更的协议隔离

本轮变更仅属于4.40。使用既有[test] execute_version选择协议，也可用--test-version临时覆盖；不改API地址、不改Excel原始参数。
协议绑定由common/protocol_versions.py定义，生成到data/case_versions.json。每条相关用例同时记录最低版本和可用协议分支。

| 接口/行为 | 4.39.7 / 4.39.8 | 4.40 |
|---|---|---|
| CLOSE关闭会议 | 保留旧请求和旧断言；两份旧文档均为param无参数，当前Excel发送param={} | param={}，不发送clearAuthUsers，成功要求data.result=0；授权保留由专属场景验证 |
| 普通会议授权 /room/authUser | 原roomUserStr/authType保持不变 | 普通授权继续使用；authType=0且roomUserStr为空的整室清权场景仅4.40 |
| 批量用户更新 /user/batch | 不选U10的4.40链路，不将旧用户接口替换成新批量接口 | 新增/更新/授权及后置验证使用U10专属链路 |
| 录制列表 /record-summaries/{groupId}/records | 4.39.7不选此接口；4.39.8沿用分页参数和原断言，playUrl=播放、downloadUrl=下载，duration为时分秒字符串 | 可传recordScope/status=3/4/6；playUrl=下载、videoPlayUrl=播放、移除downloadUrl，完成文件要求md5，duration为整数 |
| 创建/修改第三方部门 /departments/third | 不选dept_440链路；原部门模块的旧接口和参数保留 | 创建data为正整数ID；按最新根/非根规则更新并检查副作用 |

清除会议室全部授权的实际接口为POST /api/v1/room/authUser，并非/user/batch。
不会给旧版本补造clearAuthUsers参数；历史MC09_008/012/013始终按退役处理，手动勾选也不会被新协议执行。

共享旧录制用例运行到4.40时，旧响应路径downloadUrl映射到playUrl，旧playUrl映射到videoPlayUrl；只调整内存副本中的断言/提取路径，以保留下载与播放的含义。4.39.8原断言和提取不变。
运行时还检查$request.query/body中的新参数，以及旧ID中新加的md5/videoPlayUrl等断言，不能通过保留旧ID绕过版本限制。

Allure增加“接口协议”和“按执行版本选择接口协议”附件，执行清单case-selection.json记录协议绑定；collect-only也显示协议名称。

当前846条用例含关闭行；实际启用清单及pytest collect-only一致：

| 执行版本 | all | regression | control |
|---|---:|---:|---:|
| 4.39.7 | 388 | 232 | 156 |
| 4.39.8 | 678 | 522 | 156 |
| 4.40 | 782 | 626 | 156 |

本轮仅做本地模拟、版本审计及收集验证，未连接旧版服务、未执行业务写请求。Excel和config文件SHA256核对无变化。
审计入口：python tools/audit_protocol_versions.py；证据：reports/version-protocol-audit-20261106/audit.json。

后续全量失败修正：dept_004/013/014的4.40空名称断言已按用户确认更新；4.39.7/4.39.8原断言保存于data/case_assertion_variants.json，生成到每条用例的version_overrides，在内存选择对应分支，不将4.40的2006/成功结果强加给旧版本。

以下为原2026-10-14审计说明，数量及个别执行链说明以本节最新结果为准。

核对日期：2026-10-14。版本依据为 `4.39.7api.html`、`CES4.39.8_新.html`、`4.40.0api.html`，并补充本仓库的4.39.8独立水印文档及用户已确认的4.40 authUserBatch方案。

## 使用方法

执行前在 `data/config.ini` 设置：

```ini
[test]
# 可选：4.39.7、4.39.8、4.40；完整补丁号如4.40.0.6也可
execute_version = 4.40
```

- 4.39.7及之前：只选基础版本已支持的场景。
- 4.39.8：基础场景加4.39.8新增接口/字段场景。
- 4.40：累加4.40新增和变更场景。
- Excel“是否运行=否”始终优先，版本选择不会重新启用关闭的用例。R04_014_01仍默认关闭。
- `execute_version`描述被测系统版本，不自动切换API地址、鉴权、用户或样本会议室。更换环境时同时核对既有配置。

原有入口继续有效：

```powershell
python run_tests.py
python run_tests.py --suite regression
python run_tests.py --suite control
```

预览执行清单，不调用业务接口、不执行用例、不清理或生成Allure：

```powershell
python run_tests.py --suite regression --collect-only
```

也可仅本次覆盖配置：

```powershell
python run_tests.py --suite regression --test-version 4.39.7 --collect-only
python run_tests.py --suite regression --test-version 4.39.8 --collect-only
```

`--suite ces440`、`--suite s29`只适用于4.40。配置低版本时会在网络预检和报告清理之前停止并说明原因，避免专属套件越版本执行。

未配置此项时保持4.40兼容默认值；配置错误或新用例没有版本标识时停止，不退回“运行全部”。

## 本工作簿的筛选结果

808条用例均已建立版本标识，记录在 `data/case_versions.json`。分类的含义是当前场景需要的最低协议版本，不等于用例最早编写日期。

| 当前场景最低版本 | 包含关闭用例的数量 |
|---|---:|
| 4.39.7及之前基线 | 424 |
| 4.39.8 | 294 |
| 4.40 | 90 |
| 合计 | 808 |

按当前Excel是否运行标识，启动预览与实际pytest收集结果如下：

| 执行版本 | all全部模块 | regression不含会控 | control仅会控 |
|---|---:|---:|---:|
| 4.39.7 | 376 | 220 | 156 |
| 4.39.8 | 666 | 510 | 156 |
| 4.40 | 747 | 591 | 156 |

4.40专属ces440套件仍为95条已启用用例，包含所需复用前置；版本标识不把这95条全部认定为4.40新接口。

## 核对规则

1. 按HTTP方法和路径比较三份HTML接口定义。路径中的groupId、roomId等占位符按模板匹配。
2. 核对既有路径的请求字段与枚举变化：4.39.8新增creatorId/creatorName、additionParam、privateData/publicData、recordMode=8、enableExtFullRecord；4.40新增records的recordScope/status、room查询type=4及streams格式。
3. 4.39.8新增录制纪要接口、S27创会人场景和独立水印场景，包括其前置步骤。
4. dept_440、U09、U10、R05、MC09、S28、S29属于4.40专属执行链，旧版本排除整个链。
5. 对Sxx/Uxx场景取场景内最高要求，保持前置、创建、修改、查询等步骤一起筛选，避免只排除中间一步却保留引用它变量的后续步骤。R04是多个接口组成的目录，按单条功能保留差异。
6. 旧版文档中存在、后续HTML遗漏的接口不会仅因为文档未列出就被认定为停用，例如旧录制任务查询。此规则保留其历史最低版本。
7. 三份HTML均未列出独立水印与authUserBatch，分别使用 `room-watermark-api-v1.md` 和用户已确认的S29版本依据，并在分类中明示来源。

每条记录包括sheet、标题、最低版本和版本依据。三份源文档的SHA256、接口数量、字段差异也随清单保存，便于维护核查。

## 4.39.8与4.40的单流格式

现有25条U06/U08旧用户用例已在Excel中改为 `privateData.streams`，其用户类型/RTSP业务本身从4.39.8支持。

执行4.39.8时，只在运行内存中将恰好一路的数组转换为 `privateData.stream`，同时把 `.privateData.streams[0]` 断言路径转换为 `.privateData.stream`。执行4.40继续发送Excel当前的streams格式。不会修改Excel，也不会丢弃多路流来伪造旧版兼容；多流内容不能转换时归入4.40。

## 前置与Allure标识

4.40执行链按依赖排序，部门根编码前置先于使用它的部门创建；R04_003等实际生产者先于R05筛选。普通回归中，必要的复用生产者进入相同运行时，并将原Excel提取值发布给后续旧用例。旧版本保持原始旧场景顺序。

S29_005授权集合快照使用S29_001～004的用户变量，已补齐这些依赖；上游失败时明确阻断，不再因seed未生成抛KeyError。

Allure每条用例显示“执行版本”和“功能最低版本”；4.39.8单流转换增加“版本参数适配”说明。报告环境栏记录ExecutionVersion、VersionFamily和Suite；原始results中的 `case-selection.json`记录选中ID及被版本排除的ID。

all套件HTML输出改为 `reports/all-allure-report`，避免清理整个reports根目录；其余套件继续使用原有各自报告目录。

## 维护和验证

新增用例或更改场景所需字段后运行：

```powershell
python tools/build_case_versions.py
```

生成器只读三份HTML与Excel，生成JSON分类，不改动Excel内容或运行标识。运行时再次检查新路径、新增请求字段和streams形态，避免用旧ID绕过版本条件。

验证完成：69项版本筛选、参数转换、依赖、运行时与Allure展示测试通过；三个版本的实际pytest collect-only结果与入口预览一致（regression为220/510/591）。验证过程没有调用4.39.7/4.39.8业务接口，没有重跑全量回归或改写现有测试报告。

版本过滤解决未支持功能/字段导致的失败；被测环境的权限、会议状态、录制样本和具体错误文案仍须与该环境一致。旧环境实跑结果需在对应实际服务器验证。
