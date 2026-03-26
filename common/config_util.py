#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午11:14
# @Author  : hzk
# @File    : config_util.py.py
# @Software: PyCharm

import configparser
import os
from common.readlog import logs


class ConfigUtil:
    def __init__(self, config_file='data/config.ini'):
        self.config_file = config_file
        self.config = configparser.ConfigParser()
        self._load_config()

    def _load_config(self):
        """加载配置文件"""
        if not os.path.exists(self.config_file):
            raise FileNotFoundError(f"配置文件不存在: {self.config_file}，请创建配置文件")

        self.config.read(self.config_file, encoding='utf-8')
        logs.info(f"配置文件加载成功: {self.config_file}")

    def get(self, section, key, default=None):
        """获取配置值"""
        try:
            return self.config.get(section, key)
        except:
            logs.warning(f"配置项不存在: [{section}] {key}，使用默认值: {default}")
            return default

    def getint(self, section, key, default=0):
        """获取整数配置值"""
        try:
            return self.config.getint(section, key)
        except:
            logs.warning(f"配置项不存在或不是整数: [{section}] {key}，使用默认值: {default}")
            return default

    def getfloat(self, section, key, default=0.0):
        """获取浮点数配置值"""
        try:
            return self.config.getfloat(section, key)
        except:
            logs.warning(f"配置项不存在或不是浮点数: [{section}] {key}，使用默认值: {default}")
            return default

    def getboolean(self, section, key, default=False):
        """获取布尔值配置值"""
        try:
            return self.config.getboolean(section, key)
        except:
            logs.warning(f"配置项不存在或不是布尔值: [{section}] {key}，使用默认值: {default}")
            return default


# 创建全局配置实例
config_util = ConfigUtil()