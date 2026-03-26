#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:09
# @Author  : hzk
# @File    : auth.py.py
# @Software: PyCharm
import base64
import time
import hashlib

from common.config_util import config_util
from common.readlog import logs


def sha256(secret):
    """计算 SHA-256 哈希值"""
    s = hashlib.sha256()
    s.update(secret.encode('utf-8'))
    return s.hexdigest()


def create_auth():
    """生成认证信息"""
    try:
        # 获取当前时间戳，并转为字符串
        timestamp = str(round(time.time() * 1000))

        # 设置密钥
        secret = config_util.get('auth', 'secret')
        key = config_util.get('auth', 'key')

        # 编码头部和载荷数据
        header = base64.b64encode(b'{"alg": "SHA256"}').decode()
        payload = base64.b64encode(f'{{"key": "{key}", "timestamp": {timestamp}}}'.encode()).decode()

        # 计算签名并编码
        signature = sha256(header + payload + secret)

        # 组合成认证信息
        auth_info = f'{header}.{payload}.{signature}'

        logs.info(f"生成认证信息成功，时间戳: {timestamp}")
        return auth_info

    except Exception as e:
        logs.error(f"生成认证信息失败: {e}")
        raise