# 4.40 录制列表新协议验证

> 2026-11-11小版本修订：本文的新下载/播放字段、MD5及3/4/6状态按4.40.1选择；4.40/4.40.0保留旧协议。当前命令使用`--test-version 4.40.1`，详见[四档协议说明](api-coverage-and-4401.md)。

协议依据：用户提供的2026-11-05版 `GET /api/v1/room/record-summaries/{groupId}/records` 文档。

## 配置与执行

- 全局视频样本复用 `[record] room_id`。
- 单用户视频样本复用 `[ces440] single_user_record_room_id`。
- 通过配置会议室查询录制摘要，再动态提取groupId，不固定文件ID或地址。
- 各类样本至少有一条已完成记录；分页需要同一groupId下至少两条已完成记录。
- 必需样本缺失报前置失败；分页样本不足跳过，不宣称覆盖完成。

```powershell
python run_tests.py --suite record-list --test-version 4.40.1 --collect-only
python run_tests.py --suite record-list --test-version 4.40.1 --no-open-report
```

本入口仅运行本次8条优化用例和4条启用的新增用例，不运行录制删除、创会、会控或桌面操作。
配置中的默认执行版本保持原值。报告独立输出到 `reports/record-list-allure-report`。
API连接预检失败时生成12条环境阻塞记录，不发业务请求，入口返回非零退出码。

## 场景

优化：R05_002/003/004/005/008/011/013/014。

新增：

| ID | 场景 | 默认运行 |
|---|---|---|
| R05_041 | 全局下载地址小流量访问 | 是 |
| R05_042 | 全局播放地址小流量访问 | 是 |
| R05_043 | 单用户下载及播放地址访问 | 是 |
| R05_044 | 下载IPv4/IPv6双栈地址 | 否：未部署IPv6 |
| R05_045 | 播放IPv4/IPv6双栈地址 | 否：未部署IPv6 |
| R05_046 | 多页字段及记录完整性 | 是 |

## 响应与访问规则

本接口状态为3排队、4编码中、6已完成，不修改其他任务接口的状态定义。
排队/编码中查询可以为空；非空逐条验证状态。Allure记录是否获得真实瞬态样本，空结果不证明真实任务过滤。

已完成记录必须具有playUrl（下载）、videoPlayUrl（播放）、记录和文件标识等元数据。
旧downloadUrl/download字段存在即失败，不以旧字段回退。md5非空时验证32位十六进制。
地址支持域名、IPv4和带方括号的IPv6，多个地址以分号拆分；不绑定部署域名、端口或路径。
分页以(recordId,fileId)比较基线，不比较可能变化的URL签名。

每种地址选一条真实完成记录，独立会话GET，Range=bytes=0-1023，stream=True，读取最多1KiB即关闭。
连接/读取超时3/10秒，最多3次重定向。媒体会话不携带API Authorization，不继承netrc或代理凭证。
接受200/206及application/octet-stream，拒绝空数据、HTTP错误、HTML登录页或JSON错误响应。
本检查不证明整文件下载、完整播放或音画正确，仍需人工验收。

## 生成与兼容

`tools/build_ces440_cases.py --emit-record-list-payload .codex-temp/record-list-payload.json`
生成仅本次14行及对应manifest；全量生成也使用同一优化函数，避免恢复旧字段/状态。
表格编辑遵循原样式；更新后使用 `tools/build_case_versions.py` 重新生成版本目录。
所有本次用例最低版本4.40，4.39.7/4.39.8不选入。
IPv6场景默认关闭并明确不适用；模拟地址拆分测试不代替真实IPv6覆盖。
