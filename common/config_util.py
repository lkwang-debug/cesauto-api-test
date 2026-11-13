#!/usr/bin/env python
# -*- coding: utf-8 -*-

import configparser
import os
import hashlib
from pathlib import Path

from common.readlog import logs


class ConfigUtil:
    def __init__(self, config_file=None):
        self.config_file = config_file or self._resolve_config_file()
        self.config = configparser.ConfigParser(interpolation=None)
        self._load_config()

    @staticmethod
    def _resolve_config_file():
        candidates = [
            os.environ.get("CESAUTO_CONFIG_PATH"),
            "data/config.dat",
            "data/config.ini",
        ]
        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                return candidate
        raise FileNotFoundError("No config file found. Checked CESAUTO_CONFIG_PATH, data/config.dat, data/config.ini")

    def _load_config(self):
        self.config.read(self.config_file, encoding="utf-8")
        logs.info(f"loaded config file: {self.config_file}")

    def get(self, section, key, default=None):
        try:
            return self.config.get(section, key)
        except Exception:
            logs.warning(f"missing config: [{section}] {key}, default={default}")
            return default

    def getint(self, section, key, default=0):
        try:
            return self.config.getint(section, key)
        except Exception:
            logs.warning(f"invalid int config: [{section}] {key}, default={default}")
            return default

    def getfloat(self, section, key, default=0.0):
        try:
            return self.config.getfloat(section, key)
        except Exception:
            logs.warning(f"invalid float config: [{section}] {key}, default={default}")
            return default

    def getboolean(self, section, key, default=False):
        try:
            return self.config.getboolean(section, key, fallback=default)
        except Exception:
            logs.warning(f"invalid bool config: [{section}] {key}, default={default}")
            return default

    def items(self, section):
        try:
            return dict(self.config.items(section))
        except Exception:
            logs.warning(f"missing config section: [{section}]")
            return {}


def environment_key(config):
    """Bind generated state to the actual API address."""
    url=str(config.get('api','base_url','')).rstrip('/')
    return hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]


def deployment_evidence_path(config):
    override=config.items('api_coverage').get('server_version_evidence','').strip()
    return Path(override) if override else Path('reports/environment-state')/environment_key(config)/'server-version.json'


def online_state_path(config):
    return Path('reports/environment-state')/environment_key(config)/'online-fixture.json'


config_util = ConfigUtil()
