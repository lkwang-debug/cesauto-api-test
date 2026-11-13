#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import allure

from common.config_util import config_util
from common.readlog import logs


class ClientEventStore:
    def __init__(self):
        self._events = {}
        self._lock = threading.Lock()

    def add(self, room_id, event):
        room_key = str(room_id or "unknown")
        with self._lock:
            self._events.setdefault(room_key, []).append(event)
        logs.info(f"client event received: room_id={room_key}, event={event}")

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
            if expected is None:
                continue

            actual = _extract_event_value(event, key)
            if actual is None and key == "roomId":
                actual = _extract_event_value(event, "data.roomId")

            if isinstance(expected, list):
                if str(actual) not in {str(item) for item in expected}:
                    return False
                continue

            if str(actual) != str(expected):
                return False
        return True


client_event_store = ClientEventStore()


def _extract_event_value(event, key):
    if key.startswith("$."):
        parts = key[2:].split(".")
    else:
        parts = key.split(".")

    current = event
    for index, part in enumerate(parts):
        if isinstance(current, dict):
            if part in current:
                current = current.get(part)
                continue

            dotted_key = ".".join(parts[index:])
            if dotted_key in current:
                return current.get(dotted_key)
            return None
        else:
            return None
    return current


class ClientEventRequestHandler(BaseHTTPRequestHandler):
    server_version = "CesautoClientEvent/1.0"

    def log_message(self, fmt, *args):
        logs.info("client event server: " + fmt % args)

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

        room_id = self._room_id_from_request() or _extract_event_value(event, "roomId")
        client_event_store.add(room_id, event)
        self._send_json(200, {"code": "0", "msg": "SUCCESS", "data": None})

    def do_GET(self):
        room_id = self._room_id_from_request()
        self._send_json(200, {"code": "0", "msg": "SUCCESS", "data": client_event_store.snapshot(room_id)})

    def do_DELETE(self):
        room_id = self._room_id_from_request()
        client_event_store.clear(room_id)
        self._send_json(200, {"code": "0", "msg": "SUCCESS", "data": None})

    def _room_id_from_request(self):
        parsed = urlparse(self.path)
        query_room_id = parse_qs(parsed.query).get("roomId") or parse_qs(parsed.query).get("room_id")
        if query_room_id:
            return query_room_id[0]

        match = re.search(r"/client/events/([^/?]+)", parsed.path)
        return match.group(1) if match else None


class ClientEventServer:
    def __init__(self, host="0.0.0.0", port=None):
        self.host = host
        self.port = int(port or config_util.getint("client_event", "port", 10001))
        self._server = None
        self._thread = None

    def start(self):
        if self._server:
            return
        self._server = ThreadingHTTPServer((self.host, self.port), ClientEventRequestHandler)
        self._thread = threading.Thread(target=self._server.serve_forever, name="client-event-server", daemon=True)
        self._thread.start()
        logs.info(f"client event server started: {self.host}:{self.port}")

    def stop(self):
        if not self._server:
            return
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3)
        self._server = None
        self._thread = None
        logs.info("client event server stopped")


def clear_client_events(indata=None):
    indata = indata or {}
    room_id = indata.get("roomId") or indata.get("room_id")
    client_event_store.clear(room_id)
    result = {"code": "0", "msg": "SUCCESS", "data": client_event_store.snapshot(room_id)}
    allure.attach(json.dumps(result, ensure_ascii=False, indent=2), "client_event_clear", allure.attachment_type.JSON)
    return result


def wait_client_event(indata=None):
    indata = indata or {}
    timeout = float(indata.get("timeout", config_util.getint("client_event", "default_timeout", 10)))
    interval = float(indata.get("interval", 0.5))
    event = client_event_store.wait(indata, timeout=timeout, interval=interval)
    if event is None:
        snapshot = client_event_store.snapshot(indata.get("roomId") or indata.get("room_id"))
        result = {"code": "1", "msg": "CLIENT_EVENT_TIMEOUT", "data": {"filters": indata, "events": snapshot}}
    else:
        result = {"code": "0", "msg": "SUCCESS", "data": event}
    allure.attach(json.dumps(result, ensure_ascii=False, indent=2), "client_event_wait", allure.attachment_type.JSON)
    return result
