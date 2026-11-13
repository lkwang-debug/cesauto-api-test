#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""CES regression 打包版启动器。

双击 exe 后依次做四件事：

    1. 自检（配置、认证字段、接口连通性、端口、运行时完整性）
    2. 运行前快照  -> reports/cleanup-snapshot.json
    3. 跑 regression 用例（埋点全程写 reports/cleanup-ledger.jsonl）
    4. 清理本轮数据 -> reports/清理报告.md，然后打开 Allure 报告

只用标准库，不 import 框架 —— 自检必须在框架能跑起来之前就能给出人话错误。

关键点：`os.chdir(APP_DIR)`。框架里 `logs/`、`data/test_data_v2.xlsx`、
`data/watermark_test_logo.png`、`testcases/test_all_api.py` 全是相对 CWD 的路径，
不切目录会全线找不到文件。
"""

import configparser
import os
import signal
import socket
import subprocess
import sys
from urllib.parse import urlsplit

# 冻结成 exe 后 __file__ 指向临时解包目录，必须用 sys.executable 定位真实安装位置。
# 未冻结时本文件被放在包根目录（启动测试.bat 直接调它），所以取所在目录。
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG = os.path.join(APP_DIR, "config.ini")
PYTHON = os.path.join(APP_DIR, "_runtime", "python.exe")
JAVA_HOME = os.path.join(APP_DIR, "_jre")
ALLURE_HOME = os.path.join(APP_DIR, "_tools", "allure-2.18.1")
LEDGER = os.path.join(APP_DIR, "reports", "cleanup-ledger.jsonl")
SNAPSHOT = os.path.join(APP_DIR, "reports", "cleanup-snapshot.json")
REPORT_DIR = os.path.join(APP_DIR, "reports", "regression-allure-report")
CLEANUP_REPORT = os.path.join(APP_DIR, "reports", "清理报告.md")

PLACEHOLDERS = {"", "please_fill", "your_key", "changeme", "xxx"}


def _treat_break_as_interrupt():
    """让 Ctrl+Break 和 Ctrl+C 一样抛 KeyboardInterrupt。

    Windows 上 Ctrl+C 发的是 CTRL_C_EVENT，Python 转成 SIGINT 并抛 KeyboardInterrupt；
    而 Ctrl+Break 发的是 CTRL_BREAK_EVENT，对应 SIGBREAK —— 它的默认处置是**直接结束进程**，
    根本不进 Python 的异常处理。结果是用户按了 Ctrl+Break 时这个脚本被立刻杀掉，
    `finally` 里的清理一步都没跑，本轮建出来的测试数据全留在环境里。

    实测确认过这个差别：同一份代码，发 CTRL_BREAK 时进程以 0xC000013A 退出且没有任何清理输出。
    两个键用户都可能按，所以统一成同一种行为。
    """
    handler = getattr(signal, "SIGBREAK", None)
    if handler is None:
        return
    try:
        signal.signal(handler, signal.default_int_handler)
    except Exception:
        pass


# ------------------------------------------------------------------ 输出
def say(text=""):
    print(text, flush=True)


def title(text):
    say("")
    say("=" * 66)
    say(f"  {text}")
    say("=" * 66)


def fail(text):
    say("")
    say("[×] " + text)


# ------------------------------------------------------------------ 自检
def check_files():
    missing = []
    for path, label in [(PYTHON, "内置 Python 运行时 _runtime/python.exe"),
                        (JAVA_HOME, "内置 Java 运行时 _jre"),
                        (ALLURE_HOME, "Allure 工具 _tools/allure-2.18.1"),
                        (os.path.join(APP_DIR, "run_tests.py"), "run_tests.py"),
                        (os.path.join(APP_DIR, "data", "test_data_v2.xlsx"), "用例数据 data/test_data_v2.xlsx"),
                        (os.path.join(APP_DIR, "data", "cleanup_rules.json"), "清理规则 data/cleanup_rules.json"),
                        (CONFIG, "config.ini")]:
        if not os.path.exists(path):
            missing.append(f"    - {label}  (期望位置: {path})")
    if missing:
        fail("压缩包不完整，以下内容缺失：")
        say("\n".join(missing))
        say("")
        say("请重新解压完整的压缩包；不要只拷贝 exe 一个文件。")
        return False
    return True


def check_writable():
    probe = os.path.join(APP_DIR, ".write_probe")
    try:
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("ok")
        os.remove(probe)
        return True
    except Exception as exc:
        fail("当前目录不可写，无法生成日志和报告。")
        say(f"    位置: {APP_DIR}")
        say(f"    原因: {exc}")
        say("")
        say("请把压缩包解压到桌面、D 盘等可写目录后重试；")
        say("不要解压到 C:\\Program Files 这类需要管理员权限的目录。")
        return False


def check_config():
    parser = configparser.ConfigParser()
    try:
        parser.read(CONFIG, encoding="utf-8")
    except Exception as exc:
        fail(f"config.ini 解析失败：{exc}")
        say("    请检查是否有中文全角符号、缺等号等问题。")
        return None

    problems = []
    base_url = parser.get("api", "base_url", fallback="").strip()
    if not base_url:
        problems.append("    - [api] base_url 未填写")
    else:
        parts = urlsplit(base_url)
        if not parts.hostname:
            problems.append(f"    - [api] base_url 格式不对：{base_url}（应形如 https://主机:端口）")
        elif not parts.port:
            problems.append(f"    - [api] base_url 缺少端口：{base_url}")

    for field in ("key", "secret"):
        value = parser.get("auth", field, fallback="").strip()
        if value.lower() in PLACEHOLDERS:
            problems.append(f"    - [auth] {field} 未填写")

    user = parser.get("control", "authorized_user_1", fallback="").strip()
    if not user:
        problems.append("    - [control] authorized_user_1 未填写（会议纪要/录制任务查询需要）")
    elif not user.isdigit():
        problems.append(f"    - [control] authorized_user_1 应为纯数字用户 id，当前是：{user}")

    port = parser.get("control", "callback_port", fallback="10000").strip()
    if not port.isdigit():
        problems.append(f"    - [control] callback_port 应为数字，当前是：{port}")

    if problems:
        fail("config.ini 有配置问题：")
        say("\n".join(problems))
        say("")
        say(f"配置文件位置：{CONFIG}")
        return None

    return {"base_url": base_url,
            "callback_port": int(port),
            "cleanup_enabled": parser.getboolean("cleanup", "enabled", fallback=True)}


def check_port_free(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def check_api(base_url):
    parts = urlsplit(base_url)
    host, port = parts.hostname, parts.port or 443
    try:
        conn = socket.create_connection((host, port), timeout=8)
        conn.close()
        return True, ""
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def preflight():
    title("第 1 步 / 共 4 步：环境自检")
    say(f"安装目录：{APP_DIR}")
    say("")

    if not check_files():
        return None
    if not check_writable():
        return None

    cfg = check_config()
    if cfg is None:
        return None

    say(f"[√] config.ini 格式正确，目标环境 {cfg['base_url']}")

    ok, message = check_api(cfg["base_url"])
    if not ok:
        fail(f"无法连接被测环境：{cfg['base_url']}")
        say(f"    {message}")
        say("")
        say("请确认：① 本机网络能访问该地址；② 服务已启动；③ base_url 填对了。")
        return None
    say("[√] 被测环境网络可达")

    if not check_port_free(cfg["callback_port"]):
        fail(f"端口 {cfg['callback_port']} 已被占用。")
        say("    该端口用于接收回调，被占用会导致所有用例报错。")
        say(f"    请修改 config.ini 里 [control] callback_port 为本机空闲端口。")
        return None
    say(f"[√] 回调端口 {cfg['callback_port']} 空闲")

    return cfg


# ------------------------------------------------------------------ 执行
def env_for_child():
    env = dict(os.environ)
    env["CESAUTO_CONFIG_PATH"] = CONFIG
    env["JAVA_HOME"] = JAVA_HOME
    env["PATH"] = os.pathsep.join([
        os.path.join(JAVA_HOME, "bin"),
        os.path.join(ALLURE_HOME, "bin"),
        env.get("PATH", ""),
    ])
    env["CES_CLEANUP_LEDGER"] = LEDGER
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # 目标机上如果装过 Python 3.10，%APPDATA%\Python\Python310\site-packages 会出现在
    # 搜索路径末尾。虽然排在包内依赖之后不会覆盖，但关掉更干净、行为更可预期。
    env["PYTHONNOUSERSITE"] = "1"
    # 框架统一 verify=False，每个请求都会打一条 InsecureRequestWarning。
    # 575 条用例下来会把控制台刷得完全看不清，这里只屏蔽这一类，其他警告照旧。
    env["PYTHONWARNINGS"] = "ignore::urllib3.exceptions.InsecureRequestWarning"
    return env


def run(args, label):
    say("")
    say(f">>> {label}")
    say("    " + " ".join(args))
    say("")
    try:
        return subprocess.call(args, cwd=APP_DIR, env=env_for_child())
    except Exception as exc:
        fail(f"{label} 启动失败：{exc}")
        return -1


def cleanup_step(cfg):
    title("第 4 步 / 共 4 步：清理本轮测试数据")
    if not cfg["cleanup_enabled"]:
        say("[cleanup] enabled = false，跳过实际删除。")
        say("仍会生成待删除清单，可手动执行：")
        say(f'    cd /d "{APP_DIR}" && _runtime\\python.exe -m common.cleanup --mode apply')
        return
    say("只删除本轮用例创建的对象，环境里原有的数据不会被动。")
    say("清理失败不影响用例结果，失败项会列在报告里。")
    code = run([PYTHON, "-m", "common.cleanup", "--mode", "apply",
                "--ledger", LEDGER, "--snapshot", SNAPSHOT,
                "--report", CLEANUP_REPORT],
               "清理数据")
    if code:
        say("")
        say(f"[!] 清理未完全成功（退出码 {code}）：可能有残留项，或误删了运行前就存在的数据。")
        say(f"    请打开清理报告核对「残留项」和「误删告警」两节：{CLEANUP_REPORT}")


def open_report():
    """复用框架自己的打开逻辑（会挑一个空闲端口避免冲突）。"""
    code = ("import sys;"
            "from common.runner_util import open_allure_report;"
            "sys.exit(0 if open_allure_report(sys.argv[1]) else 1)")
    return run([PYTHON, "-c", code, REPORT_DIR], "打开 Allure 报告")


def main():
    _treat_break_as_interrupt()
    title("CES 自动化测试（regression 套件）")
    say("本程序会自动完成：环境自检 -> 运行前快照 -> 执行用例 -> 清理数据 -> 打开报告")

    # 框架内部大量使用相对 CWD 的路径，统一切到安装目录再往下走。
    try:
        os.chdir(APP_DIR)
    except Exception as exc:
        fail(f"无法切换到安装目录 {APP_DIR}：{exc}")
        return 2

    cfg = preflight()
    if cfg is None:
        say("")
        say("自检未通过，已停止。修正后重新双击运行即可。")
        return 2

    # 每次运行都清掉上一轮的埋点，避免把上次的目标算进本次清理
    try:
        if os.path.exists(LEDGER):
            os.remove(LEDGER)
    except Exception as exc:
        say(f"[!] 无法清理上一轮的埋点文件（{exc}），本次埋点仍会追加写入")

    title("第 2 步 / 共 4 步：运行前快照")
    say("目的：记录清理前环境里已有的数据，跑完后用它对账，确认没有误删。")
    if run([PYTHON, "-m", "common.cleanup", "--mode", "snapshot", "--snapshot", SNAPSHOT],
           "采集运行前快照") != 0:
        say("")
        say("[!] 快照失败。用例仍会继续执行，但跑完将无法对账确认是否有误删。")

    title("第 3 步 / 共 4 步：执行用例")
    say("这一步最耗时。用例执行期间的日志写入 logs\\ 目录。")
    test_code = None
    try:
        test_code = run([PYTHON, "run_tests.py", "--suite", "regression", "--no-open-report"],
                        "运行 regression 用例")
    except KeyboardInterrupt:
        # Ctrl+C 会同时打断子进程。用例虽然中断了，但这轮已经建出来的数据必须清掉，
        # 否则环境里会一直堆着没人管的测试数据。
        say("")
        say("[!] 已中断用例执行（Ctrl+C）。仍然会清理本次已创建的数据。")
        test_code = -2
    finally:
        # 放在 finally 里：用例失败、抛异常、被 Ctrl+C 打断，清理都不会被跳过。
        try:
            cleanup_step(cfg)
        except KeyboardInterrupt:
            say("")
            say("[!] 清理被中断，可能仍有残留。")
            say(f'    可手动重跑：cd /d "{APP_DIR}" && _runtime\\python.exe -m common.cleanup --mode apply')

    title("完成")
    say(f"用例退出码：{test_code}" + ("（0 表示全部通过）" if test_code == 0 else "（非 0 表示有用例失败）"))
    say(f"Allure 报告目录：{REPORT_DIR}")
    say(f"清理报告：{CLEANUP_REPORT}")
    say(f"执行日志：{os.path.join(APP_DIR, 'logs')}")
    say("")

    if not os.path.exists(os.path.join(REPORT_DIR, "index.html")):
        fail("Allure 报告未生成，无法打开。请查看上方输出里的错误信息。")
        return 1

    say("正在打开 Allure 报告（浏览器会自动弹出，稍等几秒）...")
    open_report()

    say("")
    say("全部完成。按回车键关闭本窗口。")
    try:
        input()
    except EOFError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
