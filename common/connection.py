#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:08
# @Author  : hzk
# @File    : connection.py.py
# @Software: PyCharm
import pymysql
import configparser


class ConnectMysql:
    def __init__(self, config_file='data/database_config.ini'):
        self.config_file = config_file
        self.connection = None

    def get_connection(self):
        """获取数据库连接"""
        if not self.connection:
            config = configparser.ConfigParser()
            config.read(self.config_file, encoding='utf-8')

            self.connection = pymysql.connect(
                host=config.get('database', 'host'),
                port=config.getint('database', 'port'),
                user=config.get('database', 'user'),
                password=config.get('database', 'password'),
                database=config.get('database', 'database'),
                charset='utf8mb4',
                autocommit=True
            )
        return self.connection

    def select_one(self, sql):
        """查询单条数据"""
        connection = self.get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                return cursor.fetchone()
        except Exception as e:
            print(f"数据库查询错误: {e}")
            return None

    def select_all(self, sql):
        """查询所有数据"""
        connection = self.get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                return cursor.fetchall()
        except Exception as e:
            print(f"数据库查询错误: {e}")
            return None

    def execute_sql(self, sql):
        """执行SQL语句"""
        connection = self.get_connection()
        try:
            with connection.cursor() as cursor:
                result = cursor.execute(sql)
                connection.commit()
                return result
        except Exception as e:
            print(f"数据库执行错误: {e}")
            return None

    def close(self):
        """关闭连接"""
        if self.connection:
            self.connection.close()
            self.connection = None