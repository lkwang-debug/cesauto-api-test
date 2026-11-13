#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""验证启动器的"清理一定会执行"承诺。

承诺有两层，这里验的是第二层：

  1. Windows 把 Ctrl+C / Ctrl+Break 送到进程（平台行为，见 launcher._treat_break_as_interrupt
     和 tools/run_packaged.py --interrupt-after 的端到端验证）。
  2. 一旦中断在 Python 层变成了 KeyboardInterrupt，无论用例是失败、抛异常还是被中断，
     清理都不能被跳过，而且**必须在打开 Allure 报告之前**完成。

第二层是自家代码，不依赖控制台和信号，所以这里用替身把 run()/cleanup_step() 换掉直接驱动
main()，把每种结束方式都跑一遍。跑得快、结果确定，作为回归测试常驻。
"""
import builtins
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pack_win"))
sys.stdout.reconfigure(encoding="utf-8")

import launcher  # noqa: E402

failures = []


def expect(condition, message):
    if not condition:
        failures.append(message)
        print(f"   [FAIL] {message}")


def drive(behaviour, cleanup_enabled=True):
    """把 main() 跑一遍，返回 (退出码, 事件序列, 抛出的异常或 None)。

    behaviour(test_step) 决定用例那一步怎么结束：正常返回、返回非 0、抛 KeyboardInterrupt
    或抛别的异常。异常由本函数自己接住再随返回值交出 —— 让调用方 try/except 的话，
    events 是局部变量，异常一抛就再也看不到里面记了什么。
    """
    events = []
    error = None
    code = None
    tmp = Path(tempfile.mkdtemp(prefix="cleanup-verify-"))
    report_dir = tmp / "regression-allure-report"
    report_dir.mkdir()
    (report_dir / "index.html").write_text("ok", encoding="utf-8")

    original = {name: getattr(launcher, name) for name in
                ("preflight", "run", "cleanup_step", "open_report", "REPORT_DIR", "LEDGER")}
    original_input = builtins.input
    original_cwd = os.getcwd()
    original_stdout = sys.stdout

    def fake_run(args, label):
        if "run_tests.py" in args:
            events.append("tests")
            return behaviour()
        if "snapshot" in args:
            events.append("snapshot")
            return 0
        events.append(f"run:{label}")
        return 0

    def fake_cleanup(cfg):
        events.append("cleanup")
        if not cfg["cleanup_enabled"]:
            raise AssertionError("cleanup_step 不该在 enabled=false 时被调用")

    try:
        launcher.preflight = lambda: {"base_url": "https://example.invalid:1",
                                      "callback_port": 10000,
                                      "cleanup_enabled": cleanup_enabled}
        launcher.run = fake_run
        launcher.cleanup_step = fake_cleanup
        launcher.open_report = lambda: events.append("open_report")
        launcher.REPORT_DIR = str(report_dir)
        launcher.LEDGER = str(tmp / "ledger.jsonl")
        # main() 结尾会 input() 等一下；测试里直接当作遇到 EOF。
        builtins.input = lambda *a, **k: (_ for _ in ()).throw(EOFError())
        sys.stdout = io.StringIO()
        code = launcher.main()
    except BaseException as exc:  # noqa: BLE001 - 异常路径正是本用例要覆盖的
        error = exc
    finally:
        sys.stdout = original_stdout
        builtins.input = original_input
        os.chdir(original_cwd)
        for name, value in original.items():
            setattr(launcher, name, value)
        shutil.rmtree(tmp, ignore_errors=True)
    return code, events, error


print("场景 A：用例执行途中被 Ctrl+C 中断")
code, events, error = drive(lambda: (_ for _ in ()).throw(KeyboardInterrupt()))
expect(error is None, f"中断应被 main() 自己消化，不该往外抛：{error!r}")
expect("cleanup" in events, "中断后必须仍然执行清理")
expect(events.index("cleanup") < events.index("open_report"), "清理必须在打开报告之前完成")
expect(code == 0, f"退出码应为 0，实际 {code}")

print("场景 B：用例跑完但有失败（退出码非 0）")
code, events, error = drive(lambda: 1)
expect("cleanup" in events, "用例失败后必须仍然执行清理")
expect(events.index("cleanup") < events.index("open_report"), "清理必须在打开报告之前完成")

print("场景 C：用例那一步抛出意外异常")
code, events, error = drive(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
expect(isinstance(error, RuntimeError), "意外异常应当继续向上抛，而不是被吞掉")
expect("cleanup" in events, "异常路径也必须执行清理")

print("场景 D：正常全部通过")
code, events, error = drive(lambda: 0)
expect(events == ["snapshot", "tests", "cleanup", "open_report"],
       f"事件顺序应为 快照->用例->清理->开报告，实际 {events}")

print("")
if failures:
    print(f"有 {len(failures)} 项未通过：")
    for item in failures:
        print(f"  - {item}")
    sys.exit(1)
print("全部通过：用例无论通过、失败、抛异常还是被中断，清理都不会被跳过，且都在打开报告之前。")
