"""4.40 department response IDs and guarded hierarchy changes."""
import json
import sys
from contextlib import contextmanager

import allure
import pytest

from common.ces440 import assertions, resolve
from common.excel_reader import REQ_DATA, EXTRACT_RULES, RESP_ASSERT

PATH = '/api/v1/departments/third'
FIELDS = ('departId', 'departName', 'code', 'parentCode', 'parentDepartId')


def success(body, *, created=False):
    assert str(body.get('code')) == '0', '部门接口未成功'
    assert isinstance(body.get('msg'), str) and body['msg'].casefold() == 'success', '成功文案不是SUCCESS/success'
    if created:
        assert type(body.get('data')) is int and body['data'] > 0, '创建响应data必须为正整数departId'
    else:
        assert 'data' in body and body['data'] is None, '修改响应data必须为null'


class DepartmentContract:
    def __init__(self, engine):
        self.e = engine
        if not hasattr(engine, '_department_owned_codes'):
            engine._department_owned_codes = set()
            engine._department_ids = {}

    def attach(self, value, title):
        allure.attach(json.dumps(value, ensure_ascii=False, indent=2), title, allure.attachment_type.JSON)

    def call(self, method, data):
        body = self.e.send(method, PATH, data)
        assert self.e.last_http_status == 200, f'部门接口HTTP {self.e.last_http_status}'
        return body

    def write_root(self, code, name):
        if getattr(self.e,'protocol_version','4.40.1') == '4.40.0':
            response=self.e.send('PUT', PATH+'/root', {'code':code,'departName':name})
        else:
            response=self.e.send('PUT', PATH, {'$request':True,'query':{'code':code},'body':{'departName':name}})
        assert self.e.last_http_status==200
        success(response)
        return response

    def all(self):
        body = self.e.pages('POST', '/api/v1/department/list', {})
        assert self.e.last_http_status == 200
        assertions(body, {'$.code': '0'})
        return body['data']['records']

    def root(self, *, initialize_missing_code=False):
        before = self.all()
        roots = [r for r in before if r.get('parentDepartId') == 0]
        assert len(roots) == 1, '前置失败：需要唯一根部门；未初始化环境的根创建用例需单独启用'
        row = roots[0]
        if not row.get('code'):
            assert initialize_missing_code, '前置失败：根编码为空，应先执行根部门接口初始化前置'
            try:
                row = self.initialize_root_code(before, row)
            except Exception:
                self.e.root_restore_failed = True
                raise
        self.e.values.update(v440_root_id=row['departId'], v440_root_code=row['code'], v440_root_name=row['departName'])
        self.attach(row, '实际根部门（复用已有编码，缺失时由接口前置初始化）')
        return row

    def initialize_root_code(self, before, root):
        """Initialize an existing root through its API; never recreate or rename it."""
        occupied = {r.get('code') for r in before}
        base = 'auto_root_' + self.e.values['v440_run']
        code = base
        suffix = 0
        while code in occupied:
            suffix += 1
            code = f'{base}_{suffix}'
        assert len(code) <= 32 and isinstance(root.get('departName'), str) and root['departName'], \
            '前置失败：根组织名称或待初始化编码无效'
        self.attach(before, '根编码初始化前的完整组织快照')
        with allure.step('接口前置：已有根部门缺少编码，保留名称和ID初始化编码'):
            # 4.40.1 merges root updates into the same endpoint. With no
            # parentCode, Query.code initializes/updates the existing root code.
            request = {'$request': True, 'query': {'code': code},
                       'body': {'departName': root['departName']}}
            response = self.write_root(code,root['departName'])
            self.attach({'method': 'PUT', 'path': PATH,
                         'request': request, 'response': response}, '根编码初始化请求和响应')
            assert self.e.last_http_status == 200, f'根初始化HTTP {self.e.last_http_status}'
            success(response)
            after = self.all()
            self.attach(after, '根编码初始化后的完整组织快照')
            expected = self.shape(before)
            for item in expected.values():
                if item['departId'] == root['departId']:
                    item['code'] = code
                elif item['parentDepartId'] == root['departId']:
                    item['parentCode'] = code
            assert self.shape(after) == expected, '初始化根编码后ID、名称、其他编码或组织关系发生异常变化'
            actual = next(r for r in after if r['departId'] == root['departId'])
            self.verify(code, {'departId': root['departId'], 'departName': root['departName'],
                               'parentDepartId': 0, 'code': code})
            return actual

    def query(self, code):
        body = self.e.pages('POST', '/api/v1/department/list', {'code': code})
        assert self.e.last_http_status == 200
        assertions(body, {'$.code': '0'})
        rows = body['data']['records']
        assert body['data']['total'] == 1 and len(rows) == 1, '按code查询必须仅返回目标部门'
        assert rows[0].get('code') == code, '服务端code筛选无效'
        return rows[0], body

    def verify(self, code, expected):
        row, _ = self.query(code)
        assert type(row.get('departId')) is int and row['departId'] > 0, '组织列表departId必须为正整数'
        for key, value in expected.items():
            assert row.get(key) == value, f'{code}.{key}: expected {value!r}, actual {row.get(key)!r}'
        got = self.call('GET', {'code': code})
        assert str(got.get('code')) == '0' and type(got.get('data')) is int
        assert got['data'] == row['departId'], 'GET返回departId与组织列表不一致'
        self.attach(row, '部门结果及返回ID交叉验证')
        return row

    def create(self, body):
        before = self.all()
        assert not any(r.get('code') == body['code'] for r in before), '前置编码已存在'
        response = self.call('POST', body)
        self.e._department_owned_codes.add(body['code'])
        if getattr(self.e,'protocol_version','4.40.1') == '4.40.1':
            success(response, created=True)
            did=response['data']
        else:
            assert str(response.get('code'))=='0'
            queried=self.call('GET',{'code':body['code']})
            assert str(queried.get('code'))=='0' and type(queried.get('data')) is int
            did=queried['data']
            response={**response,'data':did}
            self.attach({'departId':did,'source':'旧版GET按code查询；非新版主响应提取'},'旧版部门ID参数来源')
        expected = {'departId': did, 'departName': body['departName'], 'code': body['code']}
        if 'parentCode' in body:
            parents = [r for r in before if r.get('code') == body['parentCode']]
            assert len(parents) == 1, '父组织不唯一'
            expected.update(parentCode=body['parentCode'], parentDepartId=parents[0]['departId'])
        else:
            expected['parentDepartId'] = 0
        self.verify(body['code'], expected)
        self.e._department_ids[body['code']] = response['data']
        self.attach({'request': body, 'departId':response['data'],
                     'source':'主请求data' if getattr(self.e,'protocol_version','4.40.1')=='4.40.1' else '旧版按code查询'}, '创建部门ID及参数来源')
        return response

    @staticmethod
    def shape(rows):
        codes = {r['departId']: r.get('code') for r in rows}
        result = {}
        for row in rows:
            item = {k: row.get(k) for k in FIELDS}
            parent = row.get('parentDepartId')
            if parent in codes:
                expected = codes[parent]
                reported = row.get('parentCode')
                assert reported is None or reported == expected, 'parentCode与parentDepartId对应的父组织编码不一致'
                # Optional parentCode may be populated by a later server query.
                # Compare the real parent relationship rather than null vs filled metadata.
                item['parentCode'] = expected
            result[row['departId']] = item
        return result

    @contextmanager
    def guard(self, before, always_restore=True):
        try:
            yield
        finally:
            primary = sys.exc_info()[1]
            if always_restore or primary is not None:
                try:
                    self.restore(before)
                except Exception as exc:
                    self.e.root_restore_failed = True
                    recovery = None
                    try:
                        recovery = self.emergency_restore_root(before)
                    except Exception as repair_error:
                        recovery = {'error': str(repair_error)}
                    self.attach({'error': str(exc), 'original_error': str(primary), 'emergency_root_recovery': recovery},
                                '组织恢复失败，停止后续写操作')
                    if primary is None:
                        raise

    def emergency_restore_root(self, before):
        """Repair only unexpected root changes; never turn the original test green."""
        roots = [r for r in before if r.get('parentDepartId') == 0]
        assert len(roots) == 1 and roots[0].get('code'), '缺少可恢复根快照'
        root = roots[0]
        current = next(r for r in self.all() if r['departId'] == root['departId'])
        if all(current.get(k) == root.get(k) for k in ('departName', 'code', 'parentDepartId')):
            return {'required': False}
        assert current['parentDepartId'] == root['parentDepartId'], '根组织层级异常，不能仅通过改名/编码恢复'
        body = {'departName': root['departName'], 'code': root['code']}
        with allure.step('紧急恢复被异常请求改动的根名称和编码（原用例仍失败）'):
            response = self.write_root(body['code'],body['departName'])
            assert self.e.last_http_status == 200 and str(response.get('code')) == '0'
            assert self.shape(self.all()) == self.shape(before), '紧急恢复后组织快照不一致'
            self.attach({'request': body, 'response': response, 'restored': True}, '根组织紧急恢复证据')
        return {'required': True, 'restored': True}

    def restore(self, before):
        old = self.shape(before)
        current = self.shape(self.all())
        for did, row in old.items():
            now = current.get(did)
            assert now, f'部门{did}被删除，无法通过改名/换父恢复'
            if now == row:
                continue
            assert row['code'] == now['code'], '编码被意外修改，停止后续组织操作'
            assert row['parentDepartId'] == 0 or row['code'] in self.e._department_owned_codes, '非测试部门被意外修改'
            body = {'departName': row['departName']}
            if row['parentDepartId'] != 0:
                body['parentCode'] = row['parentCode']
            with allure.step('恢复部门原名称和父组织：' + str(row['code'])):
                success(self.call('PUT', {'$request': True, 'query': {'code': row['code']}, 'body': body}))
        restored = self.shape(self.all())
        assert restored == old, '组织恢复后完整快照不一致'
        self.attach({'before': list(old.values()), 'restored': list(restored.values())}, '组织快照及恢复反查')

    def fixture(self):
        if hasattr(self.e, '_department_tree'):
            return self.e._department_tree
        root = self.root()
        tree = {}
        for tag, parent in [('a', root['code']), ('b', root['code']), ('c', None), ('d', None)]:
            code = 'dc' + tag + self.e.values['v440_run']
            parent = parent or tree['a' if tag == 'c' else 'c']['code']
            body = {'departName': '本轮组织' + tag + '_' + self.e.values['v440_run'], 'code': code, 'parentCode': parent}
            response = self.create(body)
            tree[tag] = {**body, 'departId': response['data']}
            self.e.values.update({f'v440_dept_tree_{tag}_code': code, f'v440_dept_tree_{tag}_id': response['data']})
        self.e._department_tree = tree
        return tree

    def reject(self, request, rules, before):
        response = self.call('PUT', request)
        self.attach(response, '参数拒绝实际响应（首次采集用于冻结code/msg）')
        assert isinstance(response.get('code'), str) and isinstance(response.get('msg'), str), '拒绝响应缺少code/msg'
        assert str(response.get('code')) not in ('0', '9999'), '非法部门修改被接受或返回通用业务异常'
        assertions(response, rules)
        assert self.shape(self.all()) == self.shape(before), '拒绝请求后组织数据发生变化'

    def run(self, case, spec):
        action = spec['department_action']
        if action == 'root_code_update':
            before=self.all();root=next(r for r in before if r.get('parentDepartId')==0)
            payload=resolve(case[REQ_DATA],self.e.values)
            if payload.get('$request'):
                payload={'code':payload['query']['code'],'departName':payload['body']['departName']}
            try:
                self.write_root(payload['code'],payload['departName'])
                self.verify(payload['code'],{'departId':root['departId'],'departName':payload['departName'],'parentDepartId':0})
            finally:
                primary=sys.exc_info()[1]
                try:
                    self.write_root(root['code'],root['departName'])
                    assert self.shape(self.all())==self.shape(before),'根名称编码恢复后组织关系不同'
                except Exception as exc:
                    self.e.root_restore_failed=True
                    self.attach({'error':str(exc)},'根恢复失败，停止后续写操作')
                    if primary is None:raise
            return
        if action == 'root_read':
            self.root(initialize_missing_code=spec.get('initialize_missing_root_code', False))
            return
        if action == 'root_create':
            assert not self.all(), '前置失败：根创建仅限未初始化独立环境，绝不删除现有根部门'
            body = resolve(case[REQ_DATA], self.e.values)
            response = self.create(body)
            roots = self.all()
            assert len(roots) == 1 and roots[0]['departId'] == response['data'] and roots[0]['parentDepartId'] == 0
            return
        if action.startswith('tree_'):
            self.fixture()
        elif action == 'root_rename' or action == 'create':
            self.root()
        payload = resolve(case[REQ_DATA], self.e.values)
        if action == 'create':
            response = self.create(payload)
            outputs = self.e.extract(case.get(EXTRACT_RULES, {}), response)
            self.e.values.update(outputs)
            return
        if action in ('query', 'get_id'):
            code = payload['code']
            row = self.verify(code, {'departId': self.e._department_ids[code]})
            if action == 'query':
                _, response = self.query(code)
                assertions(response, resolve(case[RESP_ASSERT], self.e.values))
                self.e.values.update(self.e.extract(case.get(EXTRACT_RULES, {}), response))
            self.attach(row, '查询后部门记录')
            return
        before = self.all()
        self.attach(before, '修改前完整组织快照')
        with self.guard(before, always_restore=action != 'edit_combined'):
            if action == 'create_reject':
                response = self.call('POST', payload)
                assert str(response.get('code')) not in ('0', '9999')
                assertions(response, case[RESP_ASSERT])
                assert self.shape(self.all()) == self.shape(before), '失败创建产生部门或覆盖原部门'
                return
            if action == 'tree_reject':
                self.reject(payload, case[RESP_ASSERT], before)
                return
            query, body = payload['query'], payload['body']
            code = query['code']
            previous = next(r for r in before if r.get('code') == code)
            if spec.get('department_rename_only'):
                assert body.get('parentCode') == previous.get('parentCode'), '仅改名必须显式传当前parentCode'
            expected = {k: previous.get(k) for k in FIELDS}
            if 'departName' in body:
                expected['departName'] = body['departName']
            if 'parentCode' in body:
                parent = next(r for r in before if r.get('code') == body['parentCode'])
                expected.update(parentCode=parent['code'], parentDepartId=parent['departId'])
            success(self.call('PUT', payload))
            self.verify(code, expected)
            after = self.shape(self.all())
            original = self.shape(before)
            assert after.keys() == original.keys(), '修改产生重复部门或丢失部门'
            assert after[previous['departId']] == expected
            for did in original.keys() - {previous['departId']}:
                assert after[did] == original[did], '修改影响其他部门或子部门关系'
