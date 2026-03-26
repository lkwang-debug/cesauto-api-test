#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:50
# @Author  : hzk
# @File    : random_util.py
# @Software: PyCharm

import random
import string
import time
from common.readlog import logs


class RandomUtil:
    def __init__(self):
        self.generated_values = {}

    def random_name(self, name_type="default", length=10):
        """生成随机名称"""
        generators = {
            "chinese": lambda: self._generate_chinese(length),
            "letters": lambda: ''.join(random.choices(string.ascii_letters, k=length)),
            "digits": lambda: ''.join(random.choices(string.digits, k=length)),
            "mixed": lambda: ''.join(random.choices(string.ascii_letters + string.digits + '_', k=length)),
            "full": lambda: ''.join(random.choices(string.ascii_letters + string.digits + '!@#$%^&*', k=length)),
            "default": lambda: ''.join(random.choices(string.ascii_letters + string.digits, k=length))
        }

        return generators.get(name_type, generators["default"])()

    def _generate_chinese(self, length):
        """生成随机中文字符串"""
        result = ""
        for _ in range(length):
            head = random.randint(0xb0, 0xf7)
            body = random.randint(0xa1, 0xfe)
            val = f'{head:x}{body:x}'
            result += bytes.fromhex(val).decode('gb2312', errors='ignore')
        return result

    def email(self):
        """生成邮箱"""
        username = self.random_name("mixed", random.randint(5, 10))
        domain = random.choice(["example.com", "test.com", "sample.cn"])
        return f"{username}@{domain}"

    def mobile(self):
        """生成手机号"""
        prefix = random.choice(["138", "139", "150", "151", "186", "187"])
        return prefix + ''.join(random.choices(string.digits, k=8))

    def password(self, length=10):
        """生成密码"""
        length = max(8, min(32, length))
        return self.random_name("full", length)

    def number(self, min_val=1, max_val=100):
        """生成数字"""
        return str(random.randint(min_val, max_val))

    def timestamp(self):
        """生成时间戳"""
        return str(int(time.time()))

    # 预定义类型（用于Excel中的${random type}）
    def get_predefined_type(self, type_name):
        """获取预定义类型的随机数据"""
        predefined_types = {
            # 名称类型  === 现有的类型 ===
            "name_chinese_10": lambda: self.random_name("chinese", 10),  # 10位中文名称
            "name_chinese_32": lambda: self.random_name("chinese", 32),  # 32位中文名称
            "name_letters_10": lambda: self.random_name("letters", 10),  # 10位字母名称
            "name_letters_32": lambda: self.random_name("letters", 32),
            "name_digits_10": lambda: self.random_name("digits", 10),    # 10位数字名称
            "name_mixed_10": lambda: self.random_name("mixed", 10),      # 10位混合名称含中文、英文大写和小写、数字和下划线
            "name_full_10": lambda: self.random_name("full", 10),        # 10位全字符名称
            "name_mixed_128": lambda: self.random_name("mixed", 128),    #128位字母+数字+下划线
            "name_mixed_129": lambda: self.random_name("mixed", 129),    #129位字母+数字+下划线

            # 其他类型
            "email": self.email,
            "mobile": self.mobile,
            "password": self.password,
            "number": self.number,
            "timestamp": self.timestamp,

            # 兼容旧版本
            "username": lambda: self.random_name("mixed", random.randint(6, 12)),
            "departname": lambda: self.random_name("chinese", random.randint(3, 8))
        }

        generator = predefined_types.get(type_name)
        return generator() if generator else self.random_name()


# 创建全局实例
random_util = RandomUtil()


# 便捷函数
def random_name(name_type="default", length=10):
    return random_util.random_name(name_type, length)


def random_email():
    return random_util.email()


def random_mobile():
    return random_util.mobile()


def random_password(length=10):
    return random_util.password(length)


def random_mixed_128():
    return random_util.random_name("mixed", 128)


def random_mixed_129():
    return random_util.random_name("mixed", 129)