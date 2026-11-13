#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Shared helpers for the test entry points (run_tests.py / run.py).

Holds everything that used to be copy-pasted between the two runners:
output config, API connectivity probe, control-suite preflight checks, and
Allure report generation/opening. Maintain once here.
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

import requests

from common.auth import create_auth
from common.config_util import config_util


def configure_output():
    os.environ["PYTHONUTF8"] = "1"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def cleanup_path(path):
    if os.path.exists(path):
        shutil.rmtree(path)


# ---------------------------------------------------------------- connectivity
def check_api_connectivity(timeout=3):
    base_url = config_util.get("api", "base_url", "")
    parsed = urlparse(base_url)
    if not parsed.scheme or not parsed.hostname or not parsed.port:
        return False, f"invalid api.base_url: {base_url}"
    try:
        with socket.create_connection((parsed.hostname, parsed.port), timeout=timeout):
            return True, f"API reachable: {parsed.hostname}:{parsed.port}"
    except OSError as exc:
        return False, f"cannot connect to API endpoint {parsed.hostname}:{parsed.port}: {exc}"


# ------------------------------------------------------------- control helpers
def control_callback_url():
    host = config_util.get("control", "callback_host", "")
    port = config_util.get("control", "callback_port", "")
    room_id = config_util.get("control", "room_id", "")
    return f"http://{host}:{port}/callbackApi/meetingControl/{room_id}"


def control_request(operate, param=None):
    base_url = config_util.get("api", "base_url", "").rstrip("/")
    room_id = config_util.get("control", "room_id", "")
    url = f"{base_url}/api/v1/control/{room_id}"
    headers = {
        "Authorization": create_auth(),
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Content-Language": "zh-CN",
        "Content-Type": "application/json",
    }
    response = requests.post(
        url,
        headers=headers,
        json={"operate": operate, "param": param or {}},
        timeout=config_util.getint("api", "timeout", 30),
        verify=False,
    )
    content_type = response.headers.get('Content-Type', 'unknown')
    raw = response.content.decode('utf-8', errors='replace')
    prefix = re.sub(r'\s+', ' ', raw[:600]).strip()
    prefix = re.sub(r'(?i)("(?:password|secret|token|authorization)"\s*:\s*)"[^"]*"', r'\1"[redacted]"', prefix)
    details = f'POST {url}, HTTP {response.status_code}, Content-Type={content_type}, response={prefix or "<empty>"}'
    if response.status_code != 200:
        raise RuntimeError(f'会控接口HTTP请求失败（尚不能判断会议室开启状态）: {details}')
    try:
        body = response.json()
    except ValueError as exc:
        raise RuntimeError(f'会控接口返回非JSON响应（尚不能判断会议室开启状态）: {details}') from exc
    if not isinstance(body, dict):
        raise RuntimeError(f'会控接口JSON顶层不是对象: {details}')
    return body


def _users_from_user_list(body):
    data = body.get("data") if isinstance(body, dict) else {}
    return data.get("userInfo", []) if isinstance(data, dict) else []


def check_control_room_ready():
    room_id = config_util.get("control", "room_id", "")
    if not room_id:
        return False, "invalid control.room_id: empty"
    try:
        body = control_request("MEETING_INFO", {})
    except Exception as exc:
        return False, f"cannot query control room {room_id}: {exc}"
    code = str(body.get("code"))
    result = body.get("data", {}).get("result") if isinstance(body.get("data"), dict) else None
    if code == "0" and type(result) is int and result == 0:
        return True, f"control room ready: room_id={room_id}"
    if code == '4014':
        return False, f"control room is not open: room_id={room_id}, code={code}, msg={body.get('msg')}"
    return False, f"control room is not ready: room_id={room_id}, response={body}"


def check_control_users_ready():
    """Authorized users must be online by exact id; the anonymous user is
    discovered dynamically (userType==0) so its rotating id never needs to be
    hand-maintained in config.ini."""
    required_keys = [
        "authorized_user_1",
        "authorized_user_2",
        "authorized_user_3",
        "authorized_user_4",
        "authorized_user_11",
        "authorized_user_12",
    ]
    missing_config = [key for key in required_keys if not config_util.get("control", key)]
    if missing_config:
        return False, f"missing control user config: {', '.join(missing_config)}"

    try:
        body = control_request("USER_LIST", {"callback": control_callback_url()})
    except Exception as exc:
        return False, f"cannot query USER_LIST for control preflight: {exc}"

    if str(body.get("code")) != "0" or body.get("data", {}).get("result") != 0:
        return False, f"USER_LIST preflight failed: response={body}"

    users = _users_from_user_list(body)
    online_ids = {str(u.get("userId")) for u in users if isinstance(u, dict) and u.get("userId") is not None}
    expected_ids = {str(config_util.get("control", key)) for key in required_keys}
    missing_users = sorted(expected_ids - online_ids)
    if missing_users:
        return False, f"authorized control users not online: {missing_users}; online={sorted(online_ids)}"

    anonymous_online = [
        str(u.get("userId")) for u in users if isinstance(u, dict) and str(u.get("userType")) == "0"
    ]
    if not anonymous_online:
        return False, "no anonymous user (userType=0) online; please join at least one anonymous user"

    return True, f"control users ready: authorized={sorted(expected_ids)}, anonymous online={anonymous_online}"


def check_h323_ready():
    if not config_util.getboolean("control", "h323_enabled", True):
        return True, "H323 preflight disabled by control.h323_enabled=false"

    number = config_util.get("control", "h323_number")
    nickname = config_util.get("control", "h323_nickname", "huawei323端")
    call_type = config_util.get("control", "h323_call_type", "2")
    if not number:
        return False, "missing control.h323_number"

    try:
        body = control_request(
            "INVITE_TERMINAL",
            {
                "callback": control_callback_url(),
                "callType": call_type,
                "callInfo": [{"calleeNumber": number, "calleeUserId": "0", "calleeNickname": nickname}],
            },
        )
    except Exception as exc:
        return False, f"H323 preflight INVITE_TERMINAL failed: {exc}"

    if str(body.get("code")) != "0":
        return False, f"H323 preflight INVITE_TERMINAL response not success: {body}"

    try:
        user_list = control_request("USER_LIST", {"callback": control_callback_url()})
    except Exception as exc:
        return False, f"H323 preflight USER_LIST failed: {exc}"

    users = _users_from_user_list(user_list)
    h323_users = [u for u in users if isinstance(u, dict) and str(u.get("terminalType")) == "14"]
    if not h323_users:
        return False, f"H323 terminal not found in USER_LIST after invite: response={user_list}"
    return True, f"H323 ready: userId={h323_users[0].get('userId')}, terminalType=14"


# --------------------------------------------------------------------- allure
def find_allure_command():
    for candidate in ("allure", "allure.bat", "allure.cmd", "allure.exe"):
        resolved = shutil.which(candidate)
        if not resolved:
            continue
        suffix = os.path.splitext(resolved)[1].lower()
        if suffix in {".bat", ".cmd"}:
            return [os.environ.get("COMSPEC", "cmd.exe"), "/c", resolved]
        return [resolved]
    return None


def generate_allure_report(results_dir, report_dir):
    if not os.path.exists(results_dir):
        return False
    allure_command = find_allure_command()
    if not allure_command:
        print("warning: allure command not found, skip report generation.")
        return False
    from common.allure_cn import build_presentation, normalize_behavior_features
    # Normalize only the disposable report input, preserving the raw run.
    with tempfile.TemporaryDirectory(prefix="ces-allure-view-") as directory:
        if os.path.basename(os.path.normpath(results_dir)).startswith("ces440"):
            build_presentation(results_dir, directory)
        else:
            shutil.copytree(results_dir, directory, dirs_exist_ok=True)
        normalize_behavior_features(directory)
        result = subprocess.run(allure_command + ["generate", directory, "-o", report_dir, "--clean"], check=False)
    return result.returncode == 0 and os.path.exists(report_dir)


def find_free_port(start=18080, end=18150):
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"no free port found in range {start}-{end}")


def open_allure_report(report_dir, port=None):
    if not os.path.exists(report_dir):
        return None
    allure_command = find_allure_command()
    if not allure_command:
        print("warning: allure command not found, skip opening report.")
        return None
    actual_port = int(port or find_free_port())
    popen_kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    subprocess.Popen(allure_command + ["open", report_dir, "-p", str(actual_port)], **popen_kwargs)
    return actual_port
