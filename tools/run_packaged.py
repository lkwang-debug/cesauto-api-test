#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""在一份解压出来的打包目录里运行入口，用来做"换机"验证。

从 Git Bash 直接调 cmd 会因为中文路径的编码问题失败，所以用 Python 的
subprocess 带上 cwd 来跑 —— Python 传的是宽字符路径，不受控制台代码页影响。

    python tools/run_packaged.py <解压目录> exe           # 跑 启动测试.exe
    python tools/run_packaged.py <解压目录> bat           # 跑 启动测试.bat
    python tools/run_packaged.py <解压目录> exe --interrupt-after 6
                                                         # 跑 6 秒后发 Ctrl+Break

`--interrupt-after` 用来验证 Ctrl+C 中断时清理是否仍然执行：
子进程用 CREATE_NEW_PROCESS_GROUP 起，再发 CTRL_BREAK_EVENT，
Python 会把它转成 KeyboardInterrupt。
"""
import argparse
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# 模拟"干净机器"：清掉 JAVA_HOME，PATH 只留系统目录，让打包目录自带的
# Java / Allure / Python 成为唯一可用来源。
CLEAN_ENV = {"JAVA_HOME": "", "PATH": r"C:\Windows\system32;C:\Windows",
             "SYSTEMROOT": r"C:\Windows", "TEMP": __import__("os").environ.get("TEMP", ""),
             "TMP": __import__("os").environ.get("TMP", ""),
             "USERPROFILE": __import__("os").environ.get("USERPROFILE", ""),
             "APPDATA": __import__("os").environ.get("APPDATA", ""),
             "LOCALAPPDATA": __import__("os").environ.get("LOCALAPPDATA", ""),
             "COMSPEC": __import__("os").environ.get("COMSPEC", r"C:\Windows\system32\cmd.exe"),
             "PATHEXT": ".COM;.EXE;.BAT;.CMD", "NUMBER_OF_PROCESSORS": "1"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("app_dir")
    parser.add_argument("entry", choices=["exe", "bat"])
    parser.add_argument("--interrupt-after", type=float, default=0,
                        help="秒；到点后给子进程发 Ctrl+Break")
    parser.add_argument("--log", default=None)
    args = parser.parse_args()

    app_dir = Path(args.app_dir).resolve()
    if not app_dir.is_dir():
        print(f"目录不存在：{app_dir}")
        return 2
    entry = app_dir / ("启动测试.exe" if args.entry == "exe" else "启动测试.bat")
    if not entry.exists():
        print(f"入口不存在：{entry}")
        return 2

    command = [str(entry)] if args.entry == "exe" else [
        CLEAN_ENV["COMSPEC"], "/c", str(entry)]
    print(f"运行：{entry}")
    print(f"环境：JAVA_HOME=（空）  PATH={CLEAN_ENV['PATH']}")
    print("")

    log_path = Path(args.log) if args.log else app_dir / f"_run_{args.entry}.log"
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        process = subprocess.Popen(
            command, cwd=str(app_dir), env=CLEAN_ENV, stdout=log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if args.interrupt_after else 0)

        if args.interrupt_after:
            deadline = time.time() + args.interrupt_after
            while process.poll() is None and time.time() < deadline:
                time.sleep(0.2)
            if process.poll() is None:
                print(f"--- 运行 {args.interrupt_after} 秒后发送 Ctrl+Break ---")
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                print(f"--- 进程在 {args.interrupt_after} 秒内已自行结束，未发送中断 ---")

        try:
            code = process.wait(timeout=1800)
        except subprocess.TimeoutExpired:
            process.kill()
            code = -9

    print("")
    print(f"退出码：{code}")
    print(f"输出已写入：{log_path}")
    return code


if __name__ == "__main__":
    sys.exit(main())
