import requests
import json
import allure
import jsonpath
import re
from common.auth import create_auth
from common.config_util import config_util
from common.random_util import random_util
from common.readlog import logs


class RequestUtil:
    def __init__(self):
        self.session = requests.Session()
        self.base_url = config_util.get('api', 'base_url')
        self.extract_dict = {}  # 存储提取的变量

    def _fix_request_data(self, data):
        """修复请求数据，区分整个请求体和字段值的null"""
        # 如果整个请求数据是None、空字符串或"null"字符串，转为空字典
        if data is None:
            return {}
        elif isinstance(data, str):
            data_lower = data.lower().strip()
            if data_lower in ['', 'null', 'none']:
                return {}
            else:
                # 尝试解析JSON字符串
                try:
                    return json.loads(data)
                except:
                    return data
        elif data == "":
            return {}
        # 其他情况保持原样（包括字段值为null的情况）
        return data

    def get(self, url, headers=None, indata=None):
        """GET请求 - 使用params参数"""
        try:
            # 设置默认headers
            if headers is None:
                headers = {}

            # 确保headers是字典类型
            if isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际请求数据
            actual_indata = self.replace_data(indata) if indata else None

            # 记录请求信息 - 使用替换后的数据
            logs.info(f"发送GET请求: {url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")
            if actual_indata:
                logs.info(f"实际请求参数: {json.dumps(actual_indata, indent=2, ensure_ascii=False)}")

            # Allure报告记录请求 - 使用替换后的数据
            allure.attach(
                f"请求方法: GET\n请求URL: {url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\n实际请求参数:\n{json.dumps(actual_indata, indent=2, ensure_ascii=False)}",
                "GET请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求 - 使用替换后的数据
            res = self.session.get(url, params=actual_indata, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"GET请求发送失败: {e}")
            raise e

    def get2(self, url, headers=None, indata=None):
        """GET请求 - URL路径参数"""
        try:
            # 设置默认headers
            if headers is None:
                headers = {}

            # 确保headers是字典类型
            if isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际路径参数
            actual_indata = self.replace_data(indata) if indata else None

            # 构建带路径参数的URL
            full_url = f'{url}/{actual_indata}' if actual_indata else url

            # 记录请求信息
            logs.info(f"发送GET2请求: {full_url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")

            # Allure报告记录请求
            allure.attach(
                f"请求方法: GET2\n请求URL: {full_url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}",
                "GET2请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求
            res = self.session.get(full_url, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"GET2请求发送失败: {e}")
            raise e

    def post(self, url, headers=None, indata=None):
        try:
            # 处理headers
            if headers is None:
                headers = {}
            elif isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际请求数据
            actual_indata = self.replace_data(indata) if indata else None

            if actual_indata is None:
                actual_indata = {}
            elif isinstance(actual_indata, str):
                actual_indata = self._fix_request_data(actual_indata)

            # 记录请求信息 - 使用替换后的数据
            logs.info(f"发送POST请求: {url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")
            if actual_indata:
                logs.info(f"实际请求体: {json.dumps(actual_indata, indent=2, ensure_ascii=False)}")

            # Allure报告记录请求 - 使用替换后的数据
            allure.attach(
                f"请求方法: POST\n请求URL: {url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\n实际请求体:\n{json.dumps(actual_indata, indent=2, ensure_ascii=False)}",
                "POST请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求 - 使用替换后的数据
            res = self.session.post(url, json=actual_indata, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"POST请求发送失败: {e}")
            raise e

    def post2(self, url, headers=None, indata=None):
        """POST请求 - 使用data参数（表单格式）"""
        try:
            # 处理headers
            if headers is None:
                headers = {}
            elif isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            # 对于表单提交，Content-Type通常是 application/x-www-form-urlencoded
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/x-www-form-urlencoded'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际请求数据
            actual_indata = self.replace_data(indata) if indata else None

            # 记录请求信息 - 使用替换后的数据
            logs.info(f"发送POST2请求: {url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")
            if actual_indata:
                logs.info(f"实际请求数据: {actual_indata}")

            # Allure报告记录请求 - 使用替换后的数据
            allure.attach(
                f"请求方法: POST2\n请求URL: {url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\n实际请求数据:\n{actual_indata}",
                "POST2请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求 - 使用替换后的数据
            res = self.session.post(url, data=actual_indata, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"POST2请求发送失败: {e}")
            raise e

    def put(self, url, headers=None, indata=None):
        """PUT请求"""
        try:
            # 设置默认headers
            if headers is None:
                headers = {}

            # 确保headers是字典类型
            if isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际请求数据
            actual_indata = self.replace_data(indata) if indata else None

            # 记录请求信息 - 使用替换后的数据
            logs.info(f"发送PUT请求: {url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")
            if actual_indata:
                logs.info(f"实际请求体: {json.dumps(actual_indata, indent=2, ensure_ascii=False)}")

            # Allure报告记录请求 - 使用替换后的数据
            allure.attach(
                f"请求方法: PUT\n请求URL: {url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\n实际请求体:\n{json.dumps(actual_indata, indent=2, ensure_ascii=False)}",
                "PUT请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求 - 使用替换后的数据
            res = self.session.put(url, json=actual_indata, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"PUT请求发送失败: {e}")
            raise e

    def delete(self, url, headers=None, indata=None):
        """DELETE请求"""
        try:
            # 设置默认headers
            if headers is None:
                headers = {}

            # 确保headers是字典类型
            if isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际请求数据
            actual_indata = self.replace_data(indata) if indata else None

            # 记录请求信息 - 使用替换后的数据
            logs.info(f"发送DELETE请求: {url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")
            if actual_indata:
                logs.info(f"实际请求数据: {json.dumps(actual_indata, indent=2, ensure_ascii=False)}")

            # Allure报告记录请求 - 使用替换后的数据
            allure.attach(
                f"请求方法: DELETE\n请求URL: {url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\n实际请求数据:\n{json.dumps(actual_indata, indent=2, ensure_ascii=False)}",
                "DELETE请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求 - 使用替换后的数据
            res = self.session.delete(url, data=json.dumps(actual_indata) if actual_indata else None, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"DELETE请求发送失败: {e}")
            raise e

    def patch(self, url, headers=None, indata=None):
        """PATCH请求"""
        try:
            # 设置默认headers
            if headers is None:
                headers = {}

            # 确保headers是字典类型
            if isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际请求数据
            actual_indata = self.replace_data(indata) if indata else None

            # 记录请求信息 - 使用替换后的数据
            logs.info(f"发送PATCH请求: {url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")
            if actual_indata:
                logs.info(f"实际请求数据: {json.dumps(actual_indata, indent=2, ensure_ascii=False)}")

            # Allure报告记录请求 - 使用替换后的数据
            allure.attach(
                f"请求方法: PATCH\n请求URL: {url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\n实际请求数据:\n{json.dumps(actual_indata, indent=2, ensure_ascii=False)}",
                "PATCH请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求 - 使用替换后的数据
            res = self.session.patch(url, data=json.dumps(actual_indata) if actual_indata else None, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"PATCH请求发送失败: {e}")
            raise e

    def options(self, url, headers=None, indata=None):
        """OPTIONS请求"""
        try:
            # 设置默认headers
            if headers is None:
                headers = {}

            # 确保headers是字典类型
            if isinstance(headers, str):
                headers = eval(headers) if headers.strip() else {}

            # 添加认证头
            headers['Authorization'] = create_auth()
            # 添加语言头
            headers['Accept-Language'] = 'zh-CN,zh;q=0.9'
            headers['Content-Language'] = 'zh-CN'
            if 'Content-Type' not in headers:
                headers['Content-Type'] = 'application/json'

            # 处理URL
            if not url.startswith('http'):
                url = self.base_url + url

            # 先替换变量，获取实际请求数据
            actual_indata = self.replace_data(indata) if indata else None

            # 记录请求信息 - 使用替换后的数据
            logs.info(f"发送OPTIONS请求: {url}")
            logs.info(f"请求头: {json.dumps(headers, indent=2, ensure_ascii=False)}")
            if actual_indata:
                logs.info(f"实际请求数据: {json.dumps(actual_indata, indent=2, ensure_ascii=False)}")

            # Allure报告记录请求 - 使用替换后的数据
            allure.attach(
                f"请求方法: OPTIONS\n请求URL: {url}\n\n请求头:\n{json.dumps(headers, indent=2, ensure_ascii=False)}\n\n实际请求数据:\n{json.dumps(actual_indata, indent=2, ensure_ascii=False)}",
                "OPTIONS请求信息",
                allure.attachment_type.TEXT
            )

            # 发送请求 - 使用替换后的数据
            res = self.session.options(url, data=json.dumps(actual_indata) if actual_indata else None, headers=headers, verify=False)
            self._log_response(res)
            return res

        except Exception as e:
            logs.error(f"OPTIONS请求发送失败: {e}")
            raise e

    def _log_response(self, response):
        """记录响应信息"""
        logs.info(f"响应状态码: {response.status_code}")
        try:
            # 尝试解析JSON响应
            response_json = response.json()
            logs.info(f"响应内容: {json.dumps(response_json, indent=2, ensure_ascii=False)}")
            # Allure报告记录响应
            allure.attach(
                f"状态码: {response.status_code}\n\n响应体:\n{json.dumps(response_json, indent=2, ensure_ascii=False)}",
                "响应信息",
                allure.attachment_type.TEXT
            )
        except:
            # 非JSON响应
            logs.info(f"响应内容: {response.text}")
            allure.attach(
                f"状态码: {response.status_code}\n\n响应体:\n{response.text}",
                "响应信息",
                allure.attachment_type.TEXT
            )

    def save_extract_data(self, extract_rules, response_data):
        """保存提取的数据"""
        if extract_rules:
            logs.info("开始提取响应数据")
            for key, json_path in extract_rules.items():
                value = self.extract_by_jsonpath(response_data, json_path)
                if value is not None and value is not False:
                    # 确保提取的值有效
                    if isinstance(value, list):
                        if len(value) == 1:
                            extracted_value = value[0]
                        else:
                            extracted_value = value
                    else:
                        extracted_value = value

                    # 检查提取的值是否有效
                    if extracted_value not in [None, False, '', []]:
                        self.extract_dict[key] = extracted_value
                        logs.info(f"提取变量成功: {key} = {self.extract_dict[key]}")
                        allure.attach(f"提取变量: {key} = {self.extract_dict[key]}", "变量提取",
                                      allure.attachment_type.TEXT)
                    else:
                        logs.warning(f"提取变量值为空或无效: {key}, 值: {extracted_value}")
                else:
                    logs.warning(f"提取变量失败: {key}, JSON路径: {json_path}, 响应数据: {response_data}")

    def extract_by_jsonpath(self, data, json_path):
        """使用JSONPath提取数据"""
        try:
            result = jsonpath.jsonpath(data, json_path)
            return result
        except Exception as e:
            logs.error(f"JSONPath提取失败: {json_path}, 错误: {e}")
            return None

    def replace_data(self, data):
        """替换数据中的变量，支持随机数据生成"""

        def replace_match(match):
            key = match.group(1)
            logs.debug(f"尝试替换变量: {key}")

            # 预定义的随机数据类型
            predefined_types = [
                'name_chinese_10','name_chinese_32', 'name_letters_10', 'name_letters_32','name_digits_10',
                'name_mixed_10', 'name_full_10', 'name_mixed_128', 'name_mixed_129',
                'email', 'mobile', 'password', 'number', 'timestamp',
                'username', 'departname'
            ]

            # 检查是否是预定义的随机数据类型
            if key in predefined_types:
                value = random_util.get_predefined_type(key)
                logs.info(f"生成随机数据: {key} -> {value}")
                return value
            elif key.startswith('random'):
                # 处理 random type 格式
                random_type = key.replace('random', '').strip('_ ')
                value = random_util.get_predefined_type(random_type) if random_type else random_util.random_name()
                logs.info(f"生成随机数据: {key} -> {value}")
                return value
            else:
                # 普通变量替换
                replaced_value = self.extract_dict.get(key)
                if replaced_value is not None:
                    logs.info(f"替换变量: {key} -> {replaced_value}")
                    return str(replaced_value)
                else:
                    logs.warning(f"变量未找到: {key}, 可用变量: {list(self.extract_dict.keys())}")
                    return match.group(0)  # 保持原样

        def process_value(value):
            if isinstance(value, str):
                # 使用单个模式匹配所有 ${} 格式
                pattern = r'\$\{([^}]+)\}'
                # 递归替换，直到没有更多的变量
                new_value = value
                while True:
                    old_value = new_value
                    new_value = re.sub(pattern, replace_match, new_value)
                    if new_value == old_value:  # 没有更多替换
                        break
                return new_value
            elif isinstance(value, dict):
                return {k: process_value(v) for k, v in value.items()}
            elif isinstance(value, list):
                return [process_value(item) for item in value]
            else:
                return value

        result = process_value(data)
        logs.info(f"替换前后对比 - 原始: {data}, 替换后: {result}")
        return result

    def clear_extract_dict(self):
        """清空提取的变量字典"""
        self.extract_dict.clear()
        logs.info("已清空变量字典")