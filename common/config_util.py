#!/usr/bin/env python
# -*- coding: utf-8 -*-

import configparser
import os

from common.readlog import logs


class ConfigUtil:
    def __init__(self, config_file=None):
        self.config_file = config_file or self._resolve_config_file()
        self.config = configparser.ConfigParser()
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
            return self.config.getboolean(section, key)
        except Exception:
            logs.warning(f"invalid bool config: [{section}] {key}, default={default}")
            return default


config_util = ConfigUtil()
