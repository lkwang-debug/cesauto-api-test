
#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/11/13 上午10:08
# @Author  : hzk
# @File    : db_util.py
# @Software: PyCharm


import pymysql
from common.config_util import config_util
from common.readlog import logs


class DBUtil:
    def __init__(self):
        self.connection = None

    def get_connection(self):
        """获取数据库连接"""
        if not self.connection:
            try:
                self.connection = pymysql.connect(
                    host=config_util.get('database', 'host'),
                    port=config_util.getint('database', 'port'),
                    user=config_util.get('database', 'user'),
                    password=config_util.get('database', 'password'),
                    database=config_util.get('database', 'database'),
                    charset='utf8mb4',
                    autocommit=True
                )
                logs.info("数据库连接成功")
            except Exception as e:
                logs.error(f"数据库连接失败: {e}")
                raise
        return self.connection

    def query_one(self, sql):
        """查询单条数据"""
        connection = self.get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                result = cursor.fetchone()
                logs.info(f"执行SQL: {sql}, 结果: {result}")
                return result
        except Exception as e:
            logs.error(f"数据库查询错误: {e}, SQL: {sql}")
            return None

    def query_all(self, sql):
        """查询所有数据"""
        connection = self.get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                result = cursor.fetchall()
                logs.info(f"执行SQL: {sql}, 结果数量: {len(result) if result else 0}")
                return result
        except Exception as e:
            logs.error(f"数据库查询错误: {e}, SQL: {sql}")
            return None

    def execute_sql(self, sql):
        """执行SQL语句"""
        connection = self.get_connection()
        try:
            with connection.cursor() as cursor:
                result = cursor.execute(sql)
                connection.commit()
                logs.info(f"执行SQL: {sql}, 影响行数: {result}")
                return result
        except Exception as e:
            logs.error(f"数据库执行错误: {e}, SQL: {sql}")
            return None

    def close(self):
        """关闭连接"""
        if self.connection:
            self.connection.close()
            self.connection = None
            logs.info("数据库连接已关闭")