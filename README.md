
# CES API 自动化测试

支持4.39.7及之前、4.39.8、4.40.0、4.40.1的版本隔离、Excel数据驱动及独立Allure报告。`4.40`等同`4.40.0`，不包含4.40.1专属协议。

## 安装与配置

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-coverage.txt
Copy-Item data/config.example.ini data/config.ini
```

安装Java及Allure CLI后，在`data/config.ini`填写实际API地址、鉴权、执行版本和样本会议号。所有环境设置统一在这个本地文件修改。真实配置不进入Git；已有配置不要覆盖。旧数据库工具可按需复制`data/database_config.example.ini`为`data/database_config.ini`。

```powershell
# 查看清单，不调用接口
python run_tests.py --suite regression --collect-only
# 全量非会控
python run_tests.py --suite regression
# 仅会控：先准备配置中的会议、六个用户及匿名用户
python run_tests.py --suite control
# 在线场景：两个真实客户端提前进入同一测试会议
python run_tests.py --suite api-online
```

报告分别输出到`reports/regression-allure-report`、`reports/control-allure-report`等目录。

配置、操作及适用范围见[配置说明](docs/configuration.md)、[在线场景](docs/api-online-setup.md)、[版本规则](docs/case-version-execution.md)和[4.40系列覆盖说明](docs/api-coverage-and-4401.md)。真实录制删除默认关闭，须使用独立可删除样本。聊天导出当前停用。桌面录制仍为独立可选套件，素材和客户端需自行准备，见[桌面录制说明](docs/desktop-recording.md)。

## 框架介绍
这是一个基于Python的CES系统接口自动化测试框架，主要特点包括：
使用Excel管理测试用例，支持多sheet分类（组织管理、会议室管理等）
动态生成测试用例，无需手动编写测试代码
集成Allure生成美观的测试报告
支持多种HTTP请求方法和参数化测试
提供变量关联和随机数据生成功能
支持多种断言方式（相等、包含、正则、长度等）

主要技术
HTTP通信：基于requests库实现RESTful API调用
数据驱动：Excel作为测试数据源，支持复杂数据结构
动态测试：利用pytest参数化动态生成测试用例
报告系统：Allure + pytest生成详细测试报告
数据库验证：支持MySQL数据库断言


实现功能
HTTP请求管理 - 支持GET/POST/PUT/DELETE等多种请求方法
Excel用例管理 - 从Excel读取测试用例，支持按模块分sheet
动态测试生成 - 根据Excel自动生成pytest测试用例
参数处理 - 支持变量替换、随机数据生成、参数关联
结果验证 - 多种断言方式，支持JSONPath提取
测试报告 - 集成Allure生成详细测试报告
接口关联 - 支持接口返回值提取和引用
数据库断言 - 支持数据库查询结果验证


架构设计
本框架采用分层架构设计，各层职责明确：
驱动层：
request_util.py：封装HTTP请求核心通信能力
auth.py：CES认证token生成工具
数据层：
excel_reader.py：Excel测试数据读取与处理
config_util.py：全局配置管理
random_util.py：随机数据生成器
执行层：
test_all_api.py：动态测试用例执行器
conftest.py：pytest夹具管理
assert_util.py：断言验证工具
支撑层：
db_util.py：数据库操作工具
readlog.py：日志系统管理
报告层：
Allure集成：可视化测试报告生成
run_tests.py：执行流水线控制


框架结构
text
project/
├── common/                    # 公共模块
│   ├── request_util.py       # 请求工具（支持多种HTTP方法 + 变量替换/提取）
│   ├── assert_util.py        # 断言工具（多种断言类型）
│   ├── callback_server.py    # 会控回调事件服务器（CALLBACK_WAIT/CLEAR）
│   ├── runner_util.py        # 两个入口共享：连通性/会控预检/Allure 报告
│   ├── db_util.py            # 数据库工具
│   ├── auth.py               # 认证模块（CES认证生成）
│   ├── excel_reader.py       # Excel读取工具
│   ├── config_util.py        # 全局配置管理
│   ├── random_util.py        # 随机数据生成
│   └── readlog.py            # 日志工具
├── testcases/                # 测试用例
│   ├── conftest.py           # pytest夹具与参数化
│   └── test_all_api.py       # 动态测试执行器
├── tools/                    # 用例生成工具（开发期，测试运行不依赖）
│   └── build_control_sheet_from_metersphere.py  # 生成「会控接口」sheet
├── data/                     # 测试数据
│   ├── test_data_v2.xlsx     # Excel测试数据（6 个 sheet）
│   ├── config.ini            # 全局配置
│   └── database_config.ini   # 数据库配置
├── logs/                     # 日志目录
├── reports/                  # 测试报告（全部 + 会控分目录）
├── run_tests.py              # 统一入口（--suite all/control）
├── run.py                    # 兼容入口（= --suite control）
└── requirements.txt          # 依赖包

依赖库：
text
pytest==7.4.0
pytest-allure-adaptor==1.7.0
allure-pytest==2.13.2
allure-python-commons==2.13.2
requests==2.31.0
openpyxl==3.1.2
pymysql==1.1.0
jsonpath==0.82
allure-pytest-bdd==2.13.2

核心依赖说明：
pytest：主测试框架，提供用例发现和执行能力
requests：HTTP请求库，用于发送API请求
openpyxl：Excel文件读写，用于读取测试用例
pymysql：MySQL数据库连接，用于数据库断言
jsonpath：JSON数据提取，用于响应数据提取
allure-pytest：测试报告生成，生成美观的HTML报告


配置说明：
配置文件位置
config.ini：全局配置文件，包含API基础URL、认证信息等
database_config.ini：数据库连接配置

config.ini示例
ini
[api]
base_url = https://sztest.haoshitong.com:28443
timeout = 30

[database]
host = 192.168.6.140
port = 22007
user = dbadmin
password = <configure-locally>
database = fastmeeting

[auth]
key = bf4b8213
secret = <configure-locally>

[test]
retry_times = 3
wait_time = 1

使用方法
1. 环境准备
# 安装依赖
pip install -r requirements.txt

# 安装Allure命令行工具（需要单独安装）
# Windows：下载allure-commandline.zip并配置环境变量
# Mac：brew install allure
# Linux：apt-get install allure

2. 编写测试用例
Excel用例结构
在data/test_data.xlsx中添加用例，支持多个sheet：

用例ID	用例标题	请求方法	接口路径	请求头	请求数据	提取规则	响应断言	数据库断言	是否运行
dept_001	查询出定级组织id	POST	/api/v1/department/list	{}	{}	{"parentDepartId":"$.data.records[0].departId"}	{"code": "0"}	{}	是


请求数据格式
json
{
  "parentDepartId": "${parentDepartId}",
  "departName": "${name_mixed_10}12"
}

断言格式
json
{
  "code": "0",
  "msg": "SUCCESS",
  "$.data.records[0].departName": "contains:kk"
}

3. 支持的特殊语法
变量引用
${变量名}：引用之前提取的变量
${name_chinese_10}：生成10位随机中文名称
${name_mixed_128}：生成128位随机字符串

断言前缀
contains:：包含断言
regex:：正则匹配
int:：整数类型转换
>：大于比较

JSONPath提取
$.data.records[0].departId：提取响应中的departId

4. 执行测试

测试数据文件为 data/test_data_v2.xlsx，含 6 个 sheet：组织管理、会议室管理、录制管理、用户管理、录制水印、会控接口。

统一入口（推荐）：run_tests.py 一个入口，既能全量执行、也能只跑会控
# 全部用例（6 个 sheet 一起跑）
python run_tests.py
# 仅会控接口（带会控专属预检）
python run_tests.py --suite control        # 简写：python run_tests.py --control
# 常用可选项：跳过预检 / 不自动打开报告 / 指定报告端口
python run_tests.py --control --skip-preflight --no-open-report --port 18099

向后兼容：python run.py 等价于 python run_tests.py --suite control（旧的 --no-open 仍可用）。

直接用 pytest（按 sheet 过滤用环境变量 CES_TEST_SHEET）：
pytest testcases/test_all_api.py -v                          # 全部
CES_TEST_SHEET=会控接口 pytest testcases/test_all_api.py -v    # 仅会控

报告目录：
- 全部：allure-results / reports
- 会控：reports/control-allure-results / reports/control-allure-report

5. 查看报告（浏览器访问）
run_tests.py 跑完会自动 allure generate 并启动 allure open 本地服务，控制台打印形如：
  Allure report opening at: http://127.0.0.1:18099/
浏览器打开该地址即可。也可手动启动：
  allure open reports/control-allure-report -p 18099    # 会控
  allure open reports -p 18099                          # 全部

== 会控接口测试说明（重要）==
- 预检：--suite control 会先检查 API 连通、会议室(10000)是否开启、授权用户是否在线、H323（由 config.ini 的 h323_enabled 控制，默认 false 跳过）。任一不满足直接中止，避免级联失败。
- 匿名用户无需配置：匿名用户每次入会 ID 都变，框架按 userType=0 自动识别在线匿名用户并提取为变量 ${control_anonymous_user_id}。config.ini 不再需要 anonymous_user_1，只要会议里有一个匿名用户在线即可。
- 会议前置：会控套件需要会议室 10000 已开启，6 个授权用户(authorized_user_1~4 / 11 / 12) + 至少 1 个匿名用户已入会。套件结尾会执行“关闭会议”，因此每跑一轮需要重新开会再跑。
- H323 相关用例无环境时保持“否”不执行；生成器会自动保留这些人工禁用状态。

== 会控用例的生成与维护 ==
会控接口 sheet 由 tools/build_control_sheet_from_metersphere.py 生成（它是该 sheet 的“源代码”，用 Python 批量拼装用例后写回 Excel）。测试运行不依赖它，但要批量增改会控用例时改这个脚本再重跑：
  python tools/build_control_sheet_from_metersphere.py
脚本会保留人工设置的“否”（禁用）状态，不会把 H323/轮询等无环境用例重新打开。

维护指南：
新增模块
在test_data.xlsx中新增sheet页
按格式添加测试用例
无需修改代码，框架会自动识别并执行
扩展随机数据类型
修改common/random_util.py中的predefined_types字典：

python
predefined_types = {
    # 添加新的随机类型
    "new_type": lambda: 自定义生成函数(),
    # ...
}
新增断言类型
修改common/assert_util.py中的assert_condition方法：

elif assert_type == "new_type":
    # 自定义断言逻辑
    assert 条件, f"{field_info}自定义断言失败"
    logs.info(f"{field_info}自定义断言成功")

新增HTTP方法
在common/request_util.py中添加新方法：

def new_method(self, url, headers=None, indata=None):
    """新增的HTTP方法"""
    # 实现逻辑


常见问题
1. 变量未找到错误
问题：Variable not found: ${变量名}
解决：确保在前面的用例中正确提取了该变量

2. Excel解析错误
问题：JSON格式错误或空值处理问题
解决：检查Excel中的JSON格式是否正确，特别是引号和逗号

3. 数据库连接失败
问题：数据库断言失败
解决：检查database_config.ini配置是否正确，确保网络可通

4. Allure报告无法生成
问题：报告目录为空
解决：确认已安装Allure命令行工具并配置环境变量

框架优势：
零编码：测试人员只需维护Excel，无需Python编码
易维护：用例集中管理，修改方便
强扩展：模块化设计，便于添加新功能
专业报告：Allure报告直观展示测试结果
数据驱动：支持复杂参数化测试场景
持续集成友好：可轻松集成到CI/CD流水线
