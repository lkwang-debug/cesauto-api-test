# 在线接口用例：A/B提前入会一次

> 所有配置统一在data/config.ini修改。准备工具自动记录会议号和A/B，下面这些字段可留空；只需要开启online_enabled。详情见[配置说明](configuration.md)。

配置文件：`data/config.ini`，修改已有`[api_coverage]`段，不重复新建同名段。

## 1. 准备两个登录账号和两个客户端会话

A/B必须是平台中已存在、知道密码的两个不同用户。示例用hzk00和hzk01；请换成你实际准备的账号。
两个客户端连接与API一致的被测环境。自动化不填写或修改客户端密码。
管理员身份A和参会人身份B用于本轮操作；账号全局系统管理权限不等同普通会议角色，建议使用普通测试账号。

## 2. 选择测试会议

已有测试会议时，直接在config.ini填online_room_id、online_user_a、online_user_b，并让A/B入会。无需改会议名或换会议。脚本自动创建独立REFERENCE会议用于权限核查，保留目标会议原有名称及授权，不修改账号密码。

尚未准备会议时，也可以使用工具：

在项目根目录运行：

```powershell
python tools/prepare_api_coverage_online.py --user-a hzk00 --user-b hzk01 --test-version 4.40.1
```

工具创建`API-COVERAGE-ONLINE-…`目标会议和REFERENCE对照会议，为A/B授权，不修改账号密码。
运行后自动记录会议号和A/B，按当前API地址隔离，不需要复制ID到配置。
若提示部署证据缺失或版本不符，先运行只读核对工具：

```powershell
python tools/verify_deployment_version.py --host 192.168.6.160 --username root
```

## 3. 启用已有配置段

准备工具运行后，下面3个空字段会自动读取记录，不是缺失配置。

```ini
[api_coverage]
# 在线用例开关；A/B提前入会一次
online_enabled = true
# 测试会议号；自动记录，可留空
online_room_id =
# 账号A（登录名；自动读取可留空）
online_user_a =
# 账号B（登录名；自动读取可留空）
online_user_b =
# 等待初次入会（秒）
online_ready_timeout = 300
```

| 配置项 | 填写内容 |
|---|---|
| online_enabled | true才启用在线场景；执行结束可改回false |
| online_room_id | 留空自动读取；手填时为数字会议号 |
| online_user_a | 留空自动读取；手填时为A的登录用户名 |
| online_user_b | 留空自动读取；手填时为B的登录用户名 |
| online_ready_timeout | 等待初次入会和离会后人数同步的秒数，默认120 |

在线接口场景接受明确配置的已有测试会议，核对用户存在、已获权、初始恰好A/B在线。用户名对应的userId由接口查询，不用配置；自动生成的对照会议仍使用API-COVERAGE-前缀。
本组不需要设置`[control]`。重复的`[ces440] control_*`已移除；CLOSE/MC09仍保留独立专用会议限制，不会因此放开对任意会议的操作。
真实删除和聊天导出配置保持原状，不要为运行在线用例启用它们。

## 4. 人工入会后执行

提前让A/B进入该ONLINE会议即可，不需要先离会再重新进入。
保持会议中只有本轮A/B两个真实参会用户，避免人数/列表断言被其他人干扰。

默认选择12条。先验证人数、名单、分页和在线消息，再自动请出A，用本次离会验证人数变化、参会记录、离线请出和离线消息；B始终留会。

只预览执行清单：

```powershell
python run_tests.py --suite api-online --test-version 4.40.1 --collect-only
```

仅执行本组在线场景，不运行43条独立离线场景、CLOSE或整套会控：

```powershell
python run_tests.py --suite api-online --test-version 4.40.1
```

运行期间不需要反复人工操作：

- 在线查询及消息全部在请出之前完成。
- 脚本只让A实际离会一次；后续复用该状态，不重复制造入会条件。
- roomLog核对本轮新产生或更新的完整进出记录，不能用旧记录代替。
- 自动请出失败或响应不明时明确失败，不盲目重发，也不要求人工重新入会来掩盖问题。
- 消息送达和自定义提示仍由人工观察；接口成功不自动计为消息显示验收通过。

执行结束后A离会、B仍在线。再次启动一轮测试时，需要先让A重新进入；单轮内不需要重新入会。

## 5. 三条重复请出变体

`S37_002～004`（按用户名单用户、按ID多用户、按用户名多用户）保留设计，默认不进入本流程，报告明确列出“需要重新入会”。不能用已离线用户返回成功证明真实请出有效。
若单独验证全部请出参数变体，可在同一个config.ini的api_coverage段临时添加`online_rejoin_enabled=true`恢复原15条人工配合流程；此模式需要按提示重新入会，不属于单次入会自动流程。正常运行不需要添加此配置。

报告生成在`reports/api-online-allure-report`。
REFERENCE会议用于跨会议权限反查，不允许把目标会议当作自己的对照。手动覆盖会议号或A/B后需要重新准备匹配记录。
执行结束后将online_enabled改回false，普通回归就不会等待人工入会。
