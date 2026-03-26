#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 下午3:16
# @Author  : hzk
# @File    : test_random.py.py
# @Software: PyCharm


# test_random.py
from common.random_util import random_util


def test_random_generation():
    print("测试随机数据生成:")
    print(f"name_chinese_10: {random_util.get_predefined_type('name_chinese_10')}")
    print(f"name_mixed_10: {random_util.get_predefined_type('name_mixed_10')}")
    print(f"email: {random_util.get_predefined_type('email')}")

    # 测试直接调用
    print(f"直接调用中文名: {random_util.random_name('chinese', 10)}")


if __name__ == "__main__":
    test_random_generation()