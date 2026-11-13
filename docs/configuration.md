# 单文件配置

所有设置只修改 `data/config.ini`，不再使用独立环境配置文件或 `active`。

## 切换被测环境

在同一文件中核对以下项目；没有变化的值不用修改。

| 配置 | 内容 |
|---|---|
| `[api] base_url` | 接口地址 |
| `[auth] key、secret` | 接口鉴权 |
| `[database]` | 数据库连接 |
| `[test] execute_version` | 4.39.7、4.39.8、4.40.0、4.40.1；4.40等同4.40.0 |
| `[record] room_id` | 已有全局录制样本会议号 |
| `[ces440] single_user_record_room_id` | 已有单用户录制样本会议号 |
| `[control] room_id、authorized_user_*` | 原整套会控使用的会议和用户ID |

录制样本会议号、鉴权不能根据IP自动推算。桌面路径、回调地址、超时等通常保持不变。
兼容打包配置 `data/config.dat` 和显式设置的 `CESAUTO_CONFIG_PATH`；普通源码执行读取 `data/config.ini`。

## 已移除的重复参数

`[ces440] control_room_id、control_user_id、control_user_name、control_other_user_name、control_other_room_id、control_fixture_verified`等旧人工参数已移除。
MC09复用在线准备工具生成的目标/对照会议和A/B；实际userId及条件实时查询。
聊天导出3个空字段和固定server_version_evidence路径已从主配置移除。聊天接口仍停用。

## 在线用例最少操作

```powershell
python tools/prepare_api_coverage_online.py --user-a hzk00 --user-b hzk01 --test-version 4.40.1
```

工具自动记录会议及账号，不改账号密码。
若已有测试会议，可直接填写online_room_id、online_user_a、online_user_b并让两人入会，工具不是必需步骤；脚本会自动准备独立对照会议。
准备完成后，在config.ini开启online_enabled=true；online_room_id、online_user_a、online_user_b可以留空，自动读取准备记录。每项含义及人工入会步骤见[在线用例操作](api-online-setup.md)。
用户名只是示例，应换成已有的两个测试账号；密码不进入配置。

人工A/B提前进入同一会议后运行；无需先离会再重新进入：

```powershell
python run_tests.py --suite api-online --test-version 4.40.1
```

MC09使用参会人B作为请出对象、A作为对照；B必须是普通账号。CLOSE仍需单独启用，api-online不包含CLOSE。
api-online默认12条：先查询和发消息，再自动请出A，B保持在线，后续核对本次离会。另3条重复请出变体默认不执行，需要独立重新入会条件，不计为已覆盖。
准备记录和部署版本证据按实际API地址保存：`reports/environment-state/<地址指纹>/`，不会串环境。
这些是自动生成的运行记录，不是需要维护的环境配置文件。新环境首次运行受版本核对保护的套件前，运行只读核对工具，再准备该环境的在线会议；记录路径无需配置。主机地址改为实际环境。

```powershell
python tools/verify_deployment_version.py --host 192.168.6.160 --username root
```

不会自动修改服务器、数据库或客户端登录环境。首次准备仍需要具备实际账号和客户端登录条件。
