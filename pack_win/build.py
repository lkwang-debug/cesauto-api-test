#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""构建 CES regression 免安装压缩包（Win10/Win11 x64）。

    python pack_win/build.py            # 全量构建
    python pack_win/build.py --keep-stage-only   # 只准备 stage，不压 zip

产物：
    pack_win/build/stage/CES-Regression-Win64/   # 未压缩目录，便于本机先验证
    pack_win/dist/CES-Regression-Win64-<ver>-<date>.zip

设计要点：
  * 幂等。下载物缓存到 pack_win/build/cache/，重复构建不重新下载。
  * 只读复制源码，绝不修改仓库里的任何源文件。
  * stage 里已存在的 config.ini 不覆盖 —— 重新构建不会冲掉你改好的配置。
  * 运行时固定为 CPython 3.10.5 embed 版，与开发机版本一致，
    保证 requirements.lock 里的 cp310/win_amd64 wheel 能对上。
"""

import argparse
import configparser
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "pack_win"
BUILD = PACK / "build"
CACHE = BUILD / "cache"
STAGE = BUILD / "stage"
DIST = PACK / "dist"

APP_NAME = "CES-Regression-Win64"
VERSION = "1.0.0"

PY_VER = "3.10.5"
PY_ZIP = f"python-{PY_VER}-embed-amd64.zip"
# 按顺序尝试。国内网络直连 python.org 会 SSL 握手超时，所以镜像排在前面。
PY_URLS = [
    f"https://registry.npmmirror.com/-/binary/python/{PY_VER}/{PY_ZIP}",
    f"https://mirrors.huaweicloud.com/python/{PY_VER}/{PY_ZIP}",
    f"https://www.python.org/ftp/python/{PY_VER}/{PY_ZIP}",
]

# Adoptium 官方 API 在部分网络下不可达，改用清华的 Adoptium 镜像。
# 该目录下通常只有一个版本，文件名里的版本号会随上游更新变化，
# 所以先抓目录列表拿到实际文件名，抓不到再退回写死的名字。
JRE_ZIP = "OpenJDK8U-jre_x64_windows_hotspot_8u504b01.zip"
JRE_INDEX_URLS = [
    "https://mirrors.tuna.tsinghua.edu.cn/Adoptium/8/jre/x64/windows/",
]
JRE_FALLBACK_URLS = [
    f"https://mirrors.tuna.tsinghua.edu.cn/Adoptium/8/jre/x64/windows/{JRE_ZIP}",
    "https://api.adoptium.net/v3/binary/latest/8/ga/windows/x64/jre"
    "/hotspot/normal/eclipse",
]

# 构建机访问 pypi.org 受限，默认走国内镜像。可用环境变量覆盖。
PIP_INDEX = os.environ.get("CES_PIP_INDEX",
                           "https://pypi.tuna.tsinghua.edu.cn/simple")

ALLURE_LOCAL = Path(r"E:\allure-2.18.1")
ALLURE_NAME = "allure-2.18.1"

APP_DIR = STAGE / APP_NAME

# 只复制这些源码进包。刻意不含 test_ces440_runtime.py / test_allure_cn.py，
# run_tests.py 只显式跑 testcases/test_all_api.py，带进去只会让人误以为能跑。
SOURCES = ["run.py", "run_tests.py", "pytest.ini"]
DATA_FILES = [
    "test_data_v2.xlsx",
    "watermark_test_logo.png",
    "ces440_manifest.json",
    "ces440_error_baselines.json",
    "cleanup_rules.json",
]
TESTCASE_FILES = ["__init__.py", "conftest.py", "test_all_api.py"]

_step = 0
TOTAL_STEPS = 9


def banner(text):
    global _step
    _step += 1
    print("")
    print("=" * 70)
    print(f"  [{_step}/{TOTAL_STEPS}] {text}")
    print("=" * 70)


def run(args, cwd=None, env=None):
    print("    $ " + " ".join(str(a) for a in args))
    result = subprocess.run([str(a) for a in args], cwd=str(cwd) if cwd else None, env=env)
    return result.returncode


def human(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


# ------------------------------------------------------------------ 下载
def download(urls, target):
    """带缓存与多源重试的下载。urls 可以是单个字符串或候选列表，按顺序尝试。"""
    if target.exists() and target.stat().st_size > 0:
        print(f"    缓存命中: {target.name} ({human(target.stat().st_size)})")
        return target
    if isinstance(urls, str):
        urls = [urls]
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    errors = []
    for url in urls:
        try:
            print(f"    下载 {url}")
            with urllib.request.urlopen(url, timeout=90) as response, \
                    open(partial, "wb") as handle:
                shutil.copyfileobj(response, handle)
            os.replace(partial, target)
            print(f"    完成: {human(target.stat().st_size)}")
            return target
        except Exception as exc:
            print(f"    失败: {type(exc).__name__}: {exc}")
            errors.append(f"{url} -> {type(exc).__name__}: {exc}")
    if partial.exists():
        partial.unlink()
    raise RuntimeError("所有下载源都失败：\n      " + "\n      ".join(errors))


def extract_zip(archive, target):
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(target)


def jre_archive():
    """取 Temurin JRE 8 的 zip（缓存在本地，返回缓存路径）。

    镜像目录里的版本号会随上游更新变化，所以先抓一次目录列表拿真实文件名；
    抓不到就退回写死的文件名与候选地址。
    """
    cached = sorted(CACHE.glob("OpenJDK8U-jre_x64_windows_hotspot*.zip"))
    if cached:
        print(f"    缓存命中: {cached[0].name} ({human(cached[0].stat().st_size)})")
        return cached[0]

    candidates = []
    for index in JRE_INDEX_URLS:
        try:
            print(f"    读取镜像目录 {index}")
            html = urllib.request.urlopen(index, timeout=30).read().decode("utf-8", "replace")
            names = [n for n in re.findall(r'href="([^"]+)"', html)
                     if n.endswith(".zip") and "jre_x64_windows" in n]
            if names:
                print(f"    镜像上有: {', '.join(names)}")
                candidates.extend(index + n for n in sorted(names, reverse=True))
        except Exception as exc:
            print(f"    目录读取失败: {type(exc).__name__}: {exc}")
    candidates.extend(JRE_FALLBACK_URLS)

    archive = download(candidates, CACHE / JRE_ZIP)
    return archive


# ------------------------------------------------------------------ 各步骤
def prepare_stage():
    banner("准备 stage 目录")
    # 刻意不整个 rmtree：_runtime/_jre/_tools 是体积最大、重建最慢的部分，
    # 各自的重建步骤内部会判断是否需要重做。这里只清掉要重新复制的部分。
    APP_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("common", "testcases", "data", "logs", "reports", ".pytest_cache"):
        path = APP_DIR / name
        if path.exists():
            shutil.rmtree(path)
        if name != ".pytest_cache":
            path.mkdir(parents=True)

    for name in SOURCES:
        src = ROOT / name
        if not src.exists():
            raise FileNotFoundError(f"缺少源文件: {src}")
        shutil.copy2(src, APP_DIR / name)

    common_dir = APP_DIR / "common"
    for src in sorted((ROOT / "common").glob("*.py")):
        shutil.copy2(src, common_dir / src.name)

    for name in TESTCASE_FILES:
        src = ROOT / "testcases" / name
        if not src.exists():
            raise FileNotFoundError(f"缺少测试文件: {src}")
        shutil.copy2(src, APP_DIR / "testcases" / name)

    for name in DATA_FILES:
        src = ROOT / "data" / name
        if not src.exists():
            raise FileNotFoundError(f"缺少数据文件: {src}")
        shutil.copy2(src, APP_DIR / "data" / name)

    print(f"    源码 {len(SOURCES)} 个 / common {len(list((APP_DIR / 'common').glob('*.py')))} 个"
          f" / testcases {len(TESTCASE_FILES)} 个 / data {len(DATA_FILES)} 个")

    # logs/ 和 reports/ 需要能被 git 之外的流程识别为空目录，放个占位说明
    (APP_DIR / "logs" / "说明.txt").write_text(
        "用例执行日志输出目录，按日期命名，如 api_test_2026-09-21.log。\n", encoding="utf-8")
    (APP_DIR / "reports" / "说明.txt").write_text(
        "每次运行会在这里生成 Allure 报告、清理报告和运行前快照。\n", encoding="utf-8")


def write_config():
    banner("写入 config.ini")
    target = APP_DIR / "config.ini"
    if target.exists():
        print("    已存在，保留现有配置（不覆盖）")
        return

    text = (PACK / "config.template.ini").read_text(encoding="utf-8")

    # 模板里 [auth] 是空的：认证信息属于环境机密，不该写进仓库里的模板文件
    # （模板会跟着源码走，很容易被一起提交或外发）。
    # 这里在构建时从开发机的 data/config.ini 直接搬过来，只打印指纹不打印明文。
    dev = ROOT / "data" / "config.ini"
    if dev.exists():
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(dev, encoding="utf-8")
        fields = {}
        for name in ("key", "secret"):
            value = parser.get("auth", name, fallback="").strip()
            if value:
                fields[name] = value
        if fields:
            for name, value in fields.items():
                text = re.sub(rf"(?m)^{name}\s*=.*$", f"{name} = {value}", text, count=1)
            shown = ", ".join(f"{n}(指纹 {hashlib.sha256(v.encode()).hexdigest()[:8]})"
                              for n, v in fields.items())
            print(f"    已从 data/config.ini 带入认证信息: {shown}")
        else:
            print("    [!] data/config.ini 里没有认证信息，请手工填写")
    else:
        print("    [!] 未找到 data/config.ini，请手工填写 [auth] key/secret")

    target.write_text(text, encoding="utf-8")
    print("    已从 config.template.ini 生成")


def write_docs():
    banner("写入使用说明、兜底入口与启动器源码")
    # launcher.py 既编译成 exe，也作为源码放进包里：
    # 启动测试.bat 直接调它，两条入口共用同一份逻辑，不会出现"exe 修了 bat 没修"。
    for name in ("使用说明.txt", "启动测试.bat", "launcher.py"):
        src = PACK / name
        if not src.exists():
            raise FileNotFoundError(f"缺少 {src}")
        shutil.copy2(src, APP_DIR / name)
    print("    已写入 使用说明.txt / 启动测试.bat / launcher.py")


def prepare_runtime():
    banner(f"准备内置 Python 运行时 _runtime/ (CPython {PY_VER} embed)")
    runtime = APP_DIR / "_runtime"
    site_packages = runtime / "Lib" / "site-packages"

    if not (runtime / "python.exe").exists():
        archive = download(PY_URLS, CACHE / PY_ZIP)
        extract_zip(archive, runtime)
        print("    已解压 embed 发行版")
    else:
        print("    运行时已存在，跳过解压")

    # 改写 ._pth 是必须的一步，三处都不能少：
    #   1. Lib\site-packages —— 默认不在搜索路径里，不写进去 pip 装的包全部 import 不到；
    #   2. import site      —— 默认被注释掉了，不打开连上面那行也不生效；
    #   3. ..（即包根目录）  —— 有 ._pth 时 Python 进入 isolated 模式：
    #                          脚本所在目录不进 sys.path、CWD 不进 sys.path、PYTHONPATH 被忽略。
    #                          不写这一行，run_tests.py 会在 import common 时直接
    #                          ModuleNotFoundError。用相对路径是为了压缩包能解压到任意位置。
    pth = runtime / f"python{PY_VER.replace('.', '')[:3]}._pth"
    pth.write_text(
        f"python{PY_VER.replace('.', '')[:3]}.zip\n"
        ".\n"
        "..\n"
        "Lib\\site-packages\n"
        "import site\n",
        encoding="ascii")
    print(f"    已改写 {pth.name}")

    lock = PACK / "requirements.lock"
    print(f"    pip 源: {PIP_INDEX}")
    # 依赖安装是整个构建里最慢的一步（几分钟）。用 lock 文件的内容指纹做标记，
    # lock 没变就跳过，重复构建能快很多；改了依赖会自动重装。
    stamp = hashlib.sha256(lock.read_bytes()).hexdigest()[:16]
    marker = runtime / ".deps-sha256"

    def pip_install(extra):
        if site_packages.exists():
            shutil.rmtree(site_packages)
        site_packages.mkdir(parents=True)
        return run([sys.executable, "-m", "pip", "install",
                    "--target", site_packages,
                    "--index-url", PIP_INDEX,
                    "--no-warn-script-location",
                    "--disable-pip-version-check"] + extra + ["-r", lock])

    if marker.exists() and marker.read_text(encoding="ascii").strip() == stamp \
            and (site_packages / "pytest").exists():
        print(f"    依赖已是最新（lock 指纹 {stamp}），跳过安装")
    else:
        # 优先只装预编译 wheel。jsonpath 0.82 等纯 Python 包在 PyPI 上可能只有 sdist，
        # 那种情况下退回到允许源码构建（纯 Python，无需编译器）。
        if pip_install(["--only-binary=:all:"]) != 0:
            print("")
            print("    [!] 仅 wheel 安装失败，退回到允许 sdist 构建（纯 Python 包，无需编译器）")
            if pip_install([]) != 0:
                raise RuntimeError("依赖安装失败")
        marker.write_text(stamp, encoding="ascii")

    # 留着 dist-info：allure-pytest 的 pytest11 入口点就是从这里被 pytest 发现的。
    # 只清掉 __pycache__ 减小体积。
    for cache in site_packages.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    print(f"    site-packages: {human(dir_size(site_packages))}")

    # 冒烟按"能不能真的跑"逐层加压。这里踩过两个坑，都靠这几步卡住：
    #   1. 第三方依赖 import —— 依赖没装全；
    #   2. 框架模块 import   —— ._pth 少写了 ..，isolated 模式下找不到 common；
    #   3. -m 调清理模块     —— 同上，且验证 cleanup 的 CLI 本身可用。
    # 第 2/3 步必须带上 CESAUTO_CONFIG_PATH，因为框架在 import 期就会去解析配置
    # （common/config_util.py 的模块级单例），这也是启动器必须注入该变量的原因。
    env = dict(os.environ)
    env["CESAUTO_CONFIG_PATH"] = str(APP_DIR / "config.ini")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    checks = [
        ("第三方依赖", [runtime / "python.exe", "-c",
                    "import pytest, allure, openpyxl, requests, jsonpath, pymysql;"
                    "print('    pytest', pytest.__version__)"]),
        ("框架模块", [runtime / "python.exe", "-c",
                   "import common.cleanup, common.request_util, common.runner_util,"
                   " common.assert_util, common.excel_reader, common.ces440;"
                   "print('    common.* 可导入')"]),
        ("-m 方式调用清理模块", [runtime / "python.exe", "-m", "common.cleanup", "--help"]),
    ]
    for label, args in checks:
        print(f"    -- 冒烟: {label}")
        if run(args, cwd=APP_DIR, env=env) != 0:
            raise RuntimeError(f"运行时冒烟测试失败: {label}")


def prepare_allure():
    banner("准备 Allure 工具 _tools/")
    target = APP_DIR / "_tools" / ALLURE_NAME
    if not ALLURE_LOCAL.exists():
        raise FileNotFoundError(
            f"本机未找到 {ALLURE_LOCAL}。请手动下载 allure {ALLURE_NAME} "
            f"解压到该路径，或修改 build.py 里的 ALLURE_LOCAL。")
    if (target / "bin" / "allure").exists() or (target / "bin" / "allure.bat").exists():
        print(f"    {ALLURE_NAME} 已存在，跳过复制")
        return
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(ALLURE_LOCAL, target)
    print(f"    已复制 {ALLURE_LOCAL} -> {target.name} ({human(dir_size(target))})")


def prepare_jre():
    banner("准备内置 Java 运行时 _jre/ (Temurin JRE 8)")
    jre = APP_DIR / "_jre"
    if (jre / "bin" / "java.exe").exists():
        print(f"    _jre 已存在，跳过解压 ({human(dir_size(jre))})")
        return
    archive = jre_archive()
    # Adoptium 的 zip 会多套一层 OpenJDK8U-jre_x64_windows_hotspot_8uXXX/ 目录，
    # 要把它压平，让 java.exe 直接落在 _jre\bin\ 下。
    extract_zip(archive, jre)
    if not (jre / "bin" / "java.exe").exists():
        candidates = [p for p in jre.iterdir()
                      if p.is_dir() and (p / "bin" / "java.exe").exists()]
        if not candidates:
            raise RuntimeError(f"JRE 解压后找不到 bin/java.exe，请检查 {jre}")
        inner = candidates[0]
        print(f"    压平内层目录 {inner.name}")
        temp = jre.parent / "_jre_tmp"
        if temp.exists():
            shutil.rmtree(temp)
        shutil.move(str(inner), str(temp))
        shutil.rmtree(jre)
        shutil.move(str(temp), str(jre))

    if run([jre / "bin" / "java.exe", "-version"]) != 0:
        raise RuntimeError("JRE 不可用")
    print(f"    _jre: {human(dir_size(jre))}")


def build_exe():
    banner("编译启动器 启动测试.exe")
    target = APP_DIR / "启动测试.exe"
    if target.exists():
        target.unlink()

    work = BUILD / "_pyinstaller"
    dist = BUILD / "_pyinstaller_dist"
    for path in (work, dist):
        if path.exists():
            shutil.rmtree(path)

    code = run([sys.executable, "-m", "PyInstaller",
                "--onefile", "--console",
                "--name", "启动测试",
                "--distpath", dist,
                "--workpath", work,
                "--specpath", work,
                "--clean", "--noconfirm",
                PACK / "launcher.py"])
    if code != 0:
        raise RuntimeError("PyInstaller 编译失败")

    built = next(dist.glob("启动测试*"), None)
    if built is None:
        raise RuntimeError(f"未找到编译产物，请检查 {dist}")
    shutil.copy2(built, target)
    print(f"    已生成 {target.name} ({human(target.stat().st_size)})")


def make_zip():
    banner("打包 zip")
    # 清掉可能由构建期冒烟测试产生的字节码缓存，别把 .pyc 打进包
    for cache in APP_DIR.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    DIST.mkdir(parents=True, exist_ok=True)
    stamp = date.today().strftime("%Y%m%d")
    archive = DIST / f"{APP_NAME}-{VERSION}-{stamp}.zip"
    if archive.exists():
        archive.unlink()

    # 构建期跑过用例会留下 .pytest_cache / __pycache__ 之类的残渣，
    # 它们不属于交付内容（.pytest_cache 里还带着上一次的失败用例名单），在这一层再挡一遍。
    def skip(relative):
        parts = set(relative.parts)
        return bool(parts & {".pytest_cache", "__pycache__"}) or relative.suffix == ".pyc"

    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(APP_DIR.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(APP_DIR)
            if skip(relative):
                print(f"    [跳过] {relative}")
                continue
            zf.write(path, Path(APP_NAME) / relative)

    print(f"    {archive.name}  {human(archive.stat().st_size)}")
    return archive


def report(archive=None):
    banner("产物清单")
    width = max(len(name) for name in
                ["启动测试.exe", "启动测试.bat", "config.ini", "使用说明.txt",
                 "_runtime/", "_jre/", "_tools/", "common/", "testcases/", "data/"])
    for name in ["启动测试.exe", "启动测试.bat", "config.ini", "使用说明.txt",
                 "_runtime/", "_jre/", "_tools/", "common/", "testcases/", "data/"]:
        path = APP_DIR / name.rstrip("/")
        size = human(dir_size(path)) if path.is_dir() else human(path.stat().st_size)
        print(f"    {name:<{width}}  {size:>12}")
    print("    " + "-" * (width + 14))
    print(f"    {'合计':<{width}}  {human(dir_size(APP_DIR)):>12}")
    print("")
    print(f"    未压缩目录: {APP_DIR}")
    if archive:
        print(f"    压缩包    : {archive}")
    print("")
    print("    下一步：在本机模拟干净机器验证 ——")
    print("      set JAVA_HOME=")
    print("      set PATH=C:\\Windows\\system32;C:\\Windows")
    print(f"      双击 {APP_DIR / '启动测试.exe'}")


def main():
    parser = argparse.ArgumentParser(description="构建 CES regression 免安装压缩包")
    parser.add_argument("--keep-stage-only", action="store_true",
                        help="只准备 stage 目录，不打 zip")
    args = parser.parse_args()

    started = time.time()
    try:
        prepare_stage()
        write_config()
        write_docs()
        prepare_runtime()
        prepare_allure()
        prepare_jre()
        build_exe()
        archive = None if args.keep_stage_only else make_zip()
        report(archive)
    except Exception as exc:
        print("")
        print("=" * 70)
        print(f"  构建失败: {type(exc).__name__}: {exc}")
        print("=" * 70)
        return 1

    print(f"    耗时 {time.time() - started:.0f} 秒")
    return 0


if __name__ == "__main__":
    sys.exit(main())
