#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:09
# @Author  : hzk
# @File    : readlog.py.py
# @Software: PyCharm
import logging
import os
import time
from logging.handlers import TimedRotatingFileHandler


# 创建logs目录
if not os.path.exists('logs'):
    os.makedirs('logs')

# 设置日志格式
log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
formatter = logging.Formatter(log_format)

# 创建logger
logs = logging.getLogger('APITest')
logs.setLevel(logging.INFO)

# 文件处理器 - 按日期分割（避免Windows文件占���问题）
log_file = f'logs/api_test_{time.strftime("%Y%m%d")}.log'
file_handler = TimedRotatingFileHandler(
    log_file,
    when='midnight',
    interval=1,
    backupCount=30,
    encoding='utf-8'
)
file_handler.setFormatter(formatter)

# 控制台处理器
console_handler = logging.StreamHandler()
console_handler.setFormatter(formatter)

# 添加处理器
logs.addHandler(file_handler)
logs.addHandler(console_handler)

# 防止日志重复
logs.propagate = False