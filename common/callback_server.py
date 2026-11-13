#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import allure

from common.config_util import config_util
from common.readlog import logs


class CallbackStore:
    def __init__(self):
        self._events = {}
        self._lock = threading.Lock()

    def add(self, room_id, event):
        room_key = str(room_id)
        with self._lock:
            self._events.setdefault(room_key, []).append(event)
        logs.info(f"callback received: room_id={room_key}, event={event}")

    def clear(self, room_id=None):
        with self._lock:
            if room_id in [None, "", {}]:
                self._events.clear()
            else:
                self._events.pop(str(room_id), None)

    def snapshot(self, room_id=None):
        with self._lock:
            if room_id in [None, "", {}]:
                return {key: list(value) for key, value in self._events.items()}
            return list(self._events.get(str(room_id), []))

    def wait(self, filters, timeout=10, interval=0.5):
        deadline = time.time() + timeout
        room_id = filters.get("roomId") or filters.get("room_id")
        while time.time() <= deadline:
            for event in self.snapshot(room_id):
                if self._match_event(event, filters):
                    return event
            time.sleep(interval)
        return None

    @staticmethod
    def _match_event(event, filters):
        for key, expected in filters.items():
            if key in ["timeout", "interval", "room_id"]:
                continue
            if key == "roomId":
                actual = _extract_event_value(event, "roomId")
                if actual is None:
                    actual = _extract_event_value(event, "data.roomId")
            else:
                actual = _extract_event_value(event, key)
            if expected is None:
                continue
            if str(actual) != str(expected):
                return False
        return True


callback_store = CallbackStore()


def _extract_event_value(event, key):
    if key.startswith("$."):
        parts = key[2:].split(".")
    else:
        parts = key.split(".")

    current = event
    for part in parts:
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


class CallbackRequestHandler(BaseHTTPRequestHandler):
    server_version = "CesautoCallback/1.0"

    def log_message(self, fmt, *args):
        logs.info("callback server: " + fmt % args)

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw_body = self.rfile.read(length).decode("utf-8", errors="ignore") if length else "{}"
        try:
            event = json.loads(raw_body) if raw_body else {}
        except json.JSONDecodeError:
            event = {"raw": raw_body}

        room_id = self._room_id_from_path() or _extract_event_value(event, "data.roomId")
        callback_store.add(room_id or "unknown", event)
        self._send_json(200, {"code": "0", "msg": "SUCCESS", "data": None})

    def do_GET(self):
        room_id = self._room_id_from_path()
        self._send_json(200, {"code": "0", "msg": "SUCCESS", "data": callback_store.snapshot(room_id)})

    def do_DELETE(self):
        room_id = self._room_id_from_path()
        callback_store.clear(room_id)
        self._send_json(200, {"code": "0", "msg": "SUCCESS", "data": None})

    def _room_id_from_path(self):
        match = re.search(r"/callbackApi/meetingControl/([^/?]+)", self.path)
        return match.group(1) if match else None


class CallbackServer:
    def __init__(self, host="0.0.0.0", port=None):
        self.host = host
        self.port = int(port or config_util.getint("control", "callback_port", 10000))
        self._server = None
        self._thread = None

    def start(self):
        if self._server:
            return
        self._server = ThreadingHTTPServer((self.host, self.port), CallbackRequestHandler)
        self._thread = threading.Thread(target=self._server.serve_forever, name="callback-server", daemon=True)
        self._thread.start()
        logs.info(f"callback server started: {self.host}:{self.port}")

    def stop(self):
        if not self._server:
            return
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3)
        self._server = None
        self._thread = None
        logs.info("callback server stopped")


def clear_callbacks(indata=None):
    indata = indata or {}
    room_id = indata.get("roomId") or indata.get("room_id")
    callback_store.clear(room_id)
    result = {"code": "0", "msg": "SUCCESS", "data": callback_store.snapshot(room_id)}
    allure.attach(json.dumps(result, ensure_ascii=False, indent=2), "callback_clear", allure.attachment_type.JSON)
    return result


def wait_callback(indata=None):
    indata = indata or {}
    timeout = float(indata.get("timeout", 10))
    interval = float(indata.get("interval", 0.5))
    event = callback_store.wait(indata, timeout=timeout, interval=interval)
    if event is None:
        snapshot = callback_store.snapshot(indata.get("roomId") or indata.get("room_id"))
        result = {"code": "1", "msg": "CALLBACK_TIMEOUT", "data": {"filters": indata, "events": snapshot}}
    else:
        result = {"code": "0", "msg": "SUCCESS", "data": event}
    allure.attach(json.dumps(result, ensure_ascii=False, indent=2), "callback_wait", allure.attachment_type.JSON)
    return result
