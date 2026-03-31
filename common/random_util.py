#!/usr/bin/env python
# -*- coding: utf-8 -*-

import random
import re
import string
import time


class RandomUtil:
    SPECIAL_CHARS = "!@#$%^&*"

    def random_name(self, name_type="default", length=10):
        generators = {
            "chinese": lambda: self._generate_chinese(length),
            "letters": lambda: "".join(random.choices(string.ascii_letters, k=length)),
            "digits": lambda: "".join(random.choices(string.digits, k=length)),
            "mixed": lambda: "".join(random.choices(string.ascii_letters + string.digits + "_", k=length)),
            "full": lambda: "".join(
                random.choices(string.ascii_letters + string.digits + self.SPECIAL_CHARS, k=length)
            ),
            "num_special": lambda: "".join(random.choices(string.digits + self.SPECIAL_CHARS, k=length)),
            "default": lambda: "".join(random.choices(string.ascii_letters + string.digits, k=length)),
        }
        return generators.get(name_type, generators["default"])()

    def _generate_chinese_fullwidth_num_special(self, length):
        chinese_chars = [bytes.fromhex(f"{h:x}{b:x}").decode("gb2312", errors="ignore")
                         for h in range(0xB0, 0xF7) for b in range(0xA1, 0xFE)]
        fullwidth_nums = [chr(c) for c in range(0xFF10, 0xFF1A)]
        special_chars = list("！＠＃＄％＾＆＊（）——＋…《》？、，。；：""''【】")
        pool = chinese_chars + fullwidth_nums + special_chars
        return "".join(random.choices(pool, k=length))

    def _generate_chinese(self, length):
        result = []
        for _ in range(length):
            head = random.randint(0xB0, 0xF7)
            body = random.randint(0xA1, 0xFE)
            result.append(bytes.fromhex(f"{head:x}{body:x}").decode("gb2312", errors="ignore"))
        return "".join(result)

    def email(self):
        username = self.random_name("mixed", random.randint(5, 10))
        domain = random.choice(["example.com", "test.com", "sample.cn"])
        return f"{username}@{domain}"

    def mobile(self):
        prefix = random.choice(["138", "139", "150", "151", "186", "187"])
        return prefix + "".join(random.choices(string.digits, k=8))

    def password(self, length=10):
        return self.random_name("full", max(8, min(32, length)))

    def number(self, min_val=1, max_val=100):
        return str(random.randint(min_val, max_val))

    def timestamp(self):
        # Keep a 10-digit timestamp-like value so existing username-length assumptions stay valid.
        return str(int(time.time() * 1000))[-10:]

    def get_predefined_type(self, type_name):
        predefined_types = {
            "name_chinese_10": lambda: self.random_name("chinese", 10),
            "name_chinese_32": lambda: self.random_name("chinese", 32),
            "name_letters_10": lambda: self.random_name("letters", 10),
            "name_letters_32": lambda: self.random_name("letters", 32),
            "name_digits_10": lambda: self.random_name("digits", 10),
            "name_mixed_10": lambda: self.random_name("mixed", 10),
            "name_full_10": lambda: self.random_name("full", 10),
            "name_mixed_128": lambda: self.random_name("mixed", 128),
            "name_mixed_129": lambda: self.random_name("mixed", 129),
            "english_string": lambda: self.random_name("letters", 32),
            "num_special_string": lambda: self.random_name("num_special", 32),
            "chinese_string": lambda: self.random_name("chinese", 10),
            "digits": lambda: self.random_name("digits", 10),
            "string": lambda: self.random_name("mixed", 10),
            "chinese_fullwidth_num_special_string": lambda: self._generate_chinese_fullwidth_num_special(10),
            "email": self.email,
            "mobile": self.mobile,
            "password": self.password,
            "number": self.number,
            "timestamp": self.timestamp,
            "username": lambda: self.random_name("mixed", random.randint(6, 12)),
            "departname": lambda: self.random_name("chinese", random.randint(3, 8)),
        }
        generator = predefined_types.get(type_name)
        if generator:
            return generator()
        base = re.sub(r"\d+$", "", type_name)
        generator = predefined_types.get(base)
        return generator() if generator else self.random_name()


random_util = RandomUtil()
