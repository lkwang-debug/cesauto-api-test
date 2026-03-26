
框架介绍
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
│   ├── __init__.py
│   ├── request_util.py       # 请求工具（支持8种HTTP方法）
│   ├── assert_util.py        # 断言工具（多种断言类型）
│   ├── connection.py         # 数据库连接
│   ├── db_util.py           # 数据库工具
│   ├── auth.py              # 认证模块（CES认证生成）
│   ├── excel_reader.py      # Excel读取工具
│   └── readlog.py           # 日志工具
├── testcases/               # 测试用例
│   ├── __init__.py
│   ├── conftest.py          # pytest配置
│   └── test_all_api.py      # 统一测试入口
├── data/                    # 测试数据
│   ├── test_data.xlsx       # Excel测试数据
│   ├── config.ini          # 全局配置
│   └── database_config.ini  # 数据库配置
├── logs/                    # 日志目录
├── reports/                 # 测试报告
├── run_tests.py            # 运行脚本
└── requirements.txt        # 依赖包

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
password = NBizKKuQ6o4s_H8t
database = fastmeeting

[auth]
key = bf4b8213
secret = d68e19f5de264110a1466b7d00462ecf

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
# 方式1：使用运行脚本（推荐）
python run_tests.py
# 方式2：直接使用pytest
pytest testcases/test_all_api.py -v
# 方式3：生成Allure报告
pytest testcases/test_all_api.py --alluredir=allure-results
# 方式4：查看报告
allure generate allure-results -o reports --clean
allure open reports

5. 查看结果
控制台输出
testcases/test_all_api.py::TestAllAPI::test_dynamic_cases[dept_001] PASSED
testcases/test_all_api.py::TestAllAPI::test_dynamic_cases[dept_002] PASSED
Allure报告
打开reports/index.html查看详细测试报告

包含请求/响应详情、断言结果、日志信息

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