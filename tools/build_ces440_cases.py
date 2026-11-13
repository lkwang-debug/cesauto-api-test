"""Generate reviewable cases/manifest, then append to the existing workbook."""
import copy
import hashlib
import json
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
BOOK = ROOT / "data/test_data_v2.xlsx"
SHEETS = {"dept_440": "组织管理", "U09": "用户管理", "U10": "用户管理", "R05": "录制管理", "MC09": "会控接口", "S28": "会议室管理", "S29": "会议室管理"}
ROWS, SPECS, COUNTERS = [], {}, {}
RETIRED_CASES = {
    "MC09_008": "clearAuthUsers参数已从CLOSE协议移除",
    "MC09_012": "clearAuthUsers=true清空授权功能已移除",
    "MC09_013": "clearAuthUsers参数已从CLOSE协议移除",
}
SUCCESS = {"$.code": "0", "$.msg": "contains:SUCCESS"}
TYPE = lambda t: {"op": "type", "value": t}
OMIT = object()


def var(key):
    return "${v440_" + key + "}"


def request(query=None, body=OMIT):
    value = {"$request": True}
    if query is not None:
        value["query"] = query
    if body is not OMIT:
        value["body"] = body
    return value


def add(prefix, title, method, path, data, *, assertions=None, extract=None, deps=(), seed=None,
        basis="协议明确", design="等价类划分", **options):
    COUNTERS[prefix] = COUNTERS.get(prefix, 0) + 1
    cid = f"{prefix}_{COUNTERS[prefix]:03d}"
    head = {"Content-Type": "application/json"} if method != "GET" else {}
    if method == "DELETE" and path == "/api/v1/departments/third":
        head = {"Content-Type": "application/x-www-form-urlencoded"}
    values = [cid, title, method, path, head, data, extract or {}, copy.deepcopy(SUCCESS if assertions is None else assertions), {}, "是"]
    ROWS.append((SHEETS[prefix], values))
    SPECS[cid] = {"depends": list(deps), "basis": basis, "design": design, "endpoint": method + " " + path,
                  "source": "4.40.0api.html / 4.40.0-对外接口改动内容.xlsx", **options}
    if seed:
        SPECS[cid]["seed"] = seed
    return cid


def observe(prefix, title, method, path, data, *, invalid=False, **kwargs):
    data = copy.deepcopy(data)
    serial = str(COUNTERS.get(prefix, 0) + 1)
    if isinstance(data, dict):
        if data.get("code") == "n" + var("run"):
            data["code"] = "n" + serial + var("run")
        for user in data.get("users", []) if isinstance(data.get("users"), list) else []:
            if isinstance(user, dict) and user.get("userName") == "batchneg" + var("run"):
                user["userName"] = "bn" + serial + var("run")
    return add(prefix, title, method, path, data,
               assertions={"$.code": {"op": "rejected"}} if invalid else {},
               basis="协议约束明确，精确错误码待确认" if invalid else "业务行为待确认",
               pending="核实精确 code/msg 或未明确的业务规则后冻结预期；本条不计为通过", **kwargs)


def user_data(name, count=1):
    return {"userName": name, "password": "Test440pass9", "passwordType": 0, "adminRole": 2,
            "publicData": {"userType": 1}, "privateData": {"streams": streams(count)}}


def streams(count):
    return [{"name": f"摄像头{i + 1}", "addr": f"rtsp://192.0.2.{i + 1}:554/live"} for i in range(count)]


def user_probe(name, expected=None, absent=False):
    rules = {**SUCCESS, "$.data.records": [] if absent else {"op": "includes", "match": {"$.userName": name}}}
    if expected:
        rules["$.data.records"] = {"op": "all", "nonempty": True, "rules": {"$.userName": name, **expected}}
    return {"method": "POST", "path": "/api/v1/user/list", "data": {"searchKey": name, "searchType": "1"}, "paginate": True, "assert": rules}


def auth_probe(name, room, present=True):
    return {"method": "GET", "path": "/api/v1/room/roomList/" + name, "data": {},
            "assert": {**SUCCESS, "$.data": {"op": "includes" if present else "excludes", "match": {"$.roomId": room}}}}


def departments():
    path = "/api/v1/departments/third"
    root = add("dept_440", "分页查询组织架构 | 获取现有根组织编码", "POST", "/api/v1/department/list", {},
               paginate=True, find={"parentDepartId": 0}, assertions=SUCCESS,
               extract={"v440_root_code": "$.data.records[0].code", "v440_root_id": "$.data.records[0].departId"})
    parents = []
    for tag in ("parent", "parent2"):
        cid = add("dept_440", "创建第三方部门 | 创建独立父部门" + tag, "POST", path,
                  {"departName": var(tag + "_name"), "code": var(tag + "_code"), "parentCode": var("root_code")},
                  deps=[root], seed={"v440_" + tag + "_code": tag + var("run"), "v440_" + tag + "_name": "440部门" + tag + var("run")})
        lookup = add("dept_440", "分页查询组织架构 | 按编码定位父部门并提取同条code与departId", "POST", "/api/v1/department/list",
                     {"code": var(tag + "_code")}, deps=[cid], paginate=True, find={"code": var(tag + "_code")},
                     extract={"v440_" + tag + "_id": "$.data.records[0].departId"})
        parents.append(lookup)
    leaf = add("dept_440", "创建第三方部门 | 创建待修改删除的叶子部门", "POST", path,
               {"departName": "440叶子", "code": var("leaf_code"), "parentCode": var("parent_code")}, deps=parents,
               seed={"v440_leaf_code": "leaf" + var("run")})
    query = add("dept_440", "分页查询组织架构 | 提取目标同条记录的code和departId", "POST", "/api/v1/department/list",
                {"code": var("leaf_code")}, deps=[leaf], paginate=True, find={"code": var("leaf_code")},
                extract={"v440_query_code": "$.data.records[0].code", "v440_query_depart_id": "$.data.records[0].departId"})
    get = add("dept_440", "查询第三方部门 ID | Query传提取code并核对departId", "GET", path, {"code": var("query_code")},
              deps=[query], assertions={**SUCCESS, "$.data": var("query_depart_id")}, design="场景法")
    edit = add("dept_440", "修改第三方部门 | 修改名称和父级", "PUT", path,
               request({"code": var("query_code")}, {"departName": "440修改后", "parentCode": var("parent2_code")}), deps=[get])
    verified = add("dept_440", "分页查询组织架构 | 修改后ID及编码不变且父级名称正确", "POST", "/api/v1/department/list",
                   {"code": var("query_code")}, deps=[edit], paginate=True, find={"code": var("query_code")},
                   assertions={**SUCCESS, "$.data.records[0].departId": var("query_depart_id"), "$.data.records[0].departName": "440修改后", "$.data.records[0].parentCode": var("parent2_code")})
    base = {"departName": "440边界", "code": "n" + var("run"), "parentCode": var("parent_code")}
    for field, lengths in (("departName", [0, 1, 127, 128, 129]), ("code", [0, 1, 31, 32, 33])):
        for size in lengths:
            body = copy.deepcopy(base)
            token = f"{field}{size}"
            body["code"] = token + var("run")
            body[field] = "测" * size if field == "departName" else "0" * max(0, size - 13) + "b" + var("run") if size >= 13 else "7" * size
            if size in (0, 129, 33):
                observe("dept_440", f"创建第三方部门 | {field}长度{size}拒绝", "POST", path, body, deps=parents, invalid=True, design="边界值分析")
            else:
                add("dept_440", f"创建第三方部门 | {field}长度{size}正确", "POST", path, body, deps=parents, design="边界值分析",
                    before=[{"method": "POST", "path": "/api/v1/department/list", "data": {"code": body["code"]}, "assert": {**SUCCESS, "$.data.records": []}}],
                    after=[{"method": "POST", "path": "/api/v1/department/list", "data": {"code": body["code"]}, "paginate": True,
                            "assert": {**SUCCESS, "$.data.records": {"op": "includes", "match": {"$.code": body["code"], "$.departName": body["departName"]}}}}])
    for field in base:
        for label, bad in (("缺失", OMIT), ("null", None), ("空字符串", ""), ("纯空格", "   "), ("对象类型", {})):
            body = copy.deepcopy(base)
            if bad is OMIT:body.pop(field)
            else:body[field] = bad
            observe("dept_440", f"创建第三方部门 | {field}{label}", "POST", path, body, deps=parents, invalid=True)
    for label, change in (("重复编码", {"code": var("query_code")}), ("不存在父级", {"parentCode": "missing" + var("run")}), ("多参", {"extra": "value"}), ("中文编码", {"code": "部门" + var("run")})):
        observe("dept_440", "创建第三方部门 | " + label, "POST", path, {**base, **change}, deps=[verified])
    for method in ("GET", "PUT", "DELETE"):
        for label, bad in (("缺code", OMIT), ("code为空", ""), ("code字面null", "null"), ("code不存在", "missing" + var("run"))):
            q = {} if bad is OMIT else {"code": bad}
            payload = request(q, {"departName": "修改", "parentCode": var("parent_code")}) if method == "PUT" else request(q)
            observe("dept_440", f"{'查询第三方部门 ID' if method == 'GET' else '修改第三方部门' if method == 'PUT' else '删除第三方部门'} | {label}", method, path, payload, deps=parents)
    for field in ("departName", "parentCode"):
        for label, bad in (("缺失", OMIT), ("null", None), ("空值", ""), ("错误类型", [])):
            body = {"departName": "440修改后", "parentCode": var("parent2_code")}
            if bad is OMIT:body.pop(field)
            else:body[field] = bad
            observe("dept_440", f"修改第三方部门 | {field}{label}", "PUT", path, request({"code": var("query_code")}, body), deps=[verified], invalid=True)
    for label, code in (("自身父级", var("query_code")), ("父级不存在", "missing" + var("run"))):
        observe("dept_440", "修改第三方部门 | " + label, "PUT", path, request({"code": var("query_code")}, {"departName": "440修改后", "parentCode": code}), deps=[verified],
                blocked="循环关系和错误父级变更需确认事务及恢复行为；不改动有效部门")
    deleted = add("dept_440", "删除第三方部门 | 删除专属叶子部门", "DELETE", path, request({"code": var("query_code")}), deps=[verified])
    add("dept_440", "分页查询组织架构 | 叶子删除后编码不再存在", "POST", "/api/v1/department/list", {"code": var("query_code")}, deps=[deleted], paginate=True,
        assertions={**SUCCESS, "$.data.records": {"op": "excludes", "match": {"$.code": var("query_code")}}})
    observe("dept_440", "删除第三方部门 | 已删除编码重复删除", "DELETE", path, request({"code": var("query_code")}), deps=[deleted])
    observe("dept_440", "删除第三方部门 | 存在子部门或关联用户", "DELETE", path, request({"code": var("parent_code")}), deps=parents,
            blocked="需要专门父子和关联用户删除样本及级联策略确认，不消耗普通用例父部门")
    return parents[0]


def rooms():
    result = []
    for tag in ("room", "other_room"):
        result.append(add("S28", "新增会议室 | 4.40.0独立授权会议室" + tag, "POST", "/api/v1/room/addRoomInfo",
                          {"roomName": "CES440-" + tag + var("run"), "verifyMode": "1", "maxUserCount": 30, "callBitrate": 4,
                           "meetingMinutes": True, "terminalReInvite": False, "autoRecord": 0, "roomMode": "standard"},
                          extract={"v440_" + tag + "_id": "$.data.roomId"}, design="场景法"))
    return result


def multi_stream():
    ids = []
    for count in (1, 2, 3):
        name = var(f"stream{count}_name")
        cid = add("U09", f"新增用户信息 | streams为{count}路并查询验证", "POST", "/api/v1/user/add", user_data(name, count),
                  seed={f"v440_stream{count}_name": f"s{count}" + var("run")},
                  after=[user_probe(name, {"$.privateData": TYPE("object"), "$.privateData.streams": {"op": "set_equals", "value": streams(count)}, "$.publicData.userType": 1})], design="场景法")
        ids.append(cid)
    previous = ids[0]
    for label, values in (("1变3", streams(3)), ("单改第二路", [streams(3)[0], {"name": "第二路已改", "addr": "rtsp://192.0.2.9/live"}, streams(3)[2]]),
                          ("单改第三路", [streams(3)[0], streams(3)[1], {"name": "第三路已改", "addr": "rtsp://192.0.2.10/live"}]), ("3变1无残留", streams(1))):
        body = {"userName": var("stream1_name"), "adminRole": "2", "privateData": {"streams": values}}
        previous = add("U09", "修改用户信息 | " + label, "POST", "/api/v1/user/edit", body, deps=[previous],
                       after=[user_probe(var("stream1_name"), {"$.privateData.streams": {"op": "set_equals", "value": values}, "$.publicData.userType": 1})], design="场景法")
    previous = add("U09", "修改用户信息 | 不传privateData保持流配置且修改publicData", "POST", "/api/v1/user/edit",
                   {"userName": var("stream1_name"), "adminRole": "2", "publicData": {"userType": 2}}, deps=[previous],
                   after=[user_probe(var("stream1_name"), {"$.privateData.streams": {"op": "set_equals", "value": streams(1)}, "$.publicData.userType": 2})])
    values = [("不传streams", OMIT, False), ("streams为null", None, False), ("streams空数组", [], False), ("streams对象", {}, True),
              ("streams字符串", "bad", True), ("streams四路", streams(4), True), ("元素非对象", [1], True),
              ("重复流", streams(1) * 2, False), ("非RTSP协议", [{"name": "摄像头", "addr": "https://example.invalid"}], False)]
    for field in ("name", "addr"):
        for label, value in (("缺失", OMIT), ("null", None), ("空值", ""), ("数字", 9), ("数组", [])):
            element = streams(1)[0]
            if value is OMIT:element.pop(field)
            else:element[field] = value
            values.append((field + label, [element], value is OMIT or label in ("数字", "数组")))
    for mode in ("add", "edit"):
        for index, (label, value, invalid) in enumerate(values):
            name = f"neg{index}" + var("run") if mode == "add" else var("stream1_name")
            body = user_data(name)
            body["privateData"] = {} if value is OMIT else {"streams": value}
            observe("U09", f"{'新增' if mode == 'add' else '修改'}用户信息 | {label}", "POST", "/api/v1/user/" + mode, body,
                    deps=[previous] if mode == "edit" else [], invalid=invalid,
                    after=[user_probe(name)] if mode == "edit" else [],
                    blocked="未明确清空/兼容策略，避免改变后续保留用户" if mode == "edit" and not invalid else "")
    boundary_name = 'limit4' + var('run')
    add('U09', '新增用户信息 | streams传4路，超过上限', 'POST', '/api/v1/user/add', user_data(boundary_name, 4),
        deps=[ids[2]], design='边界值分析：3路成功与4路拒绝对照',
        basis='文档最多3路；以同结构3路成功为对照，验证4路拒绝且不落用户数据；错误提示使用实际1027通用提示',
        assertions={'$.code': '1027', '$.msg': 'privateData或者publicData数据格式错误', '$.data': None},
        before=[{'method': 'POST', 'path': '/api/v1/user/list', 'data': {'searchKey': boundary_name, 'searchType': '1'},
                 'paginate': True, 'assert': {**SUCCESS, '$.data.records': []}}],
        after=[user_probe(boundary_name, absent=True)])
    return ids[1]


def batch_users(parent, roomids):
    path = "/api/v1/user/batch"
    for index, (role, count, room) in enumerate(((2, 1, True), (3, 2, True), (None, 1, False))):
        users = []
        probes = []
        for i in range(count):
            name = f"batch{index}{i}" + var("run")
            user = {"userName": name, "password": "Test440pass9", "userStatus": 1, "privateData": {"streams": streams(2)}}
            if role:user["meetingRole"] = role
            users.append(user)
            probes.append(user_probe(name, {"$.displayName": name, "$.publicData.userType": 1, "$.privateData.streams": {"op": "set_equals", "value": streams(2)}}))
            probes.append(auth_probe(name, var("room_id"), room))
        body = {"users": users}
        if room:body["roomId"] = var("room_id")
        add("U10", f"批量注册用户并授权会议室 | {count}用户角色{role}指定会议室{room}", "POST", path, body, deps=roomids, after=probes, design="场景法")
    base_user = {"userName": "batchneg" + var("run"), "password": "Test440pass9", "userStatus": 1, "meetingRole": 2}
    for field, limits in (("userName", [0, 1, 31, 32, 33]), ("nickName", [0, 1, 127, 128, 129]), ("password", [7, 8, 31, 32, 33])):
        for length in limits:
            user = {**base_user, "userName": field[:2] + str(length) + var("run")}
            if field == "userName":
                value = "z" * max(0, length - 13) + "u" + var("run") if length >= 13 else "q" * length
            elif field == "password":value = "Aa1" + "b" * (length - 3)
            else:value = "昵" * length
            user[field] = value
            invalid = length == 33 and field != "nickName" or length == 129 or field == "password" and length == 7 or field == "userName" and length == 0
            body = {"users": [user]}
            if invalid:
                observe("U10", f"批量注册用户并授权会议室 | {field}长度{length}", "POST", path, body, invalid=True, design="边界值分析")
            elif field == "nickName" and length == 0:
                observe("U10", "批量注册用户并授权会议室 | 空昵称默认行为", "POST", path, body)
            else:
                expect = {"$.displayName": user.get("nickName", user["userName"])}
                add("U10", f"批量注册用户并授权会议室 | {field}长度{length}", "POST", path, body, design="边界值分析",
                    before=[{"method": "POST", "path": "/api/v1/user/list", "data": {"searchKey": user["userName"], "searchType": "1"}, "assert": {**SUCCESS, "$.data.records": []}}], after=[user_probe(user["userName"], expect)])
    for field in ("userName", "password", "userStatus", "meetingRole"):
        for label, value in (("缺失", OMIT), ("null", None), ("空值", ""), ("对象", {})):
            user = {**base_user}
            if value is OMIT:user.pop(field)
            else:user[field] = value
            observe("U10", f"批量注册用户并授权会议室 | {field}{label}", "POST", path, {"roomId": var("room_id"), "users": [user]}, deps=roomids, invalid=True)
    for label, value in (("缺失", OMIT), ("null", None), ("空数组", []), ("对象", {}), ("字符串", "bad"), ("元素非对象", [1])):
        observe("U10", "批量注册用户并授权会议室 | users" + label, "POST", path, {} if value is OMIT else {"users": value}, invalid=True)
    for status in (-1, 2, "bad"):
        observe("U10", f"批量注册用户并授权会议室 | userStatus={status}", "POST", path, {"users": [{**base_user, "userStatus": status}]}, invalid=True)
    for role in (0, 1, 4, "bad"):
        observe("U10", f"批量注册用户并授权会议室 | meetingRole={role}", "POST", path, {"roomId": var("room_id"), "users": [{**base_user, "meetingRole": role}]}, deps=roomids, invalid=True)
    for kind in range(1, 5):
        user = {**base_user, "userName": f"kind{kind}" + var("run"), "departId": var("parent_id"), "nickName": "指定昵称", "publicData": {"userType": kind}}
        add("U10", f"批量注册用户并授权会议室 | userType={kind}指定部门昵称", "POST", path, {"users": [user]}, deps=[parent],
            after=[user_probe(user["userName"], {"$.publicData.userType": kind, "$.departId": var("parent_id"), "$.displayName": "指定昵称"})])
    for label, password, kind, invalid in (("正确MD5", hashlib.md5(b'Test440pass9').hexdigest(), 1, False), ("MD5长度31", "a" * 31, 1, True), ("MD5非十六进制", "z" * 32, 1, True), ("非法passwordType", "Test440pass9", 2, True)):
        user = {**base_user, "userName": "md5" + str(kind) + str(len(password)) + var("run"), "passwordType": kind, "password": password}
        if invalid:observe("U10", "批量注册用户并授权会议室 | " + label, "POST", path, {"users": [user]})
        else:add("U10", "批量注册用户并授权会议室 | " + label, "POST", path, {"users": [user]}, after=[user_probe(user["userName"])])
    deleted_name = "delete" + var("run")
    made = add("U10", "批量注册用户并授权会议室 | 创建专属删除用户", "POST", path, {"users": [{**base_user, "userName": deleted_name}]}, after=[user_probe(deleted_name)])
    delete = add("U10", "批量注册用户并授权会议室 | userStatus为0删除专属用户", "POST", path, {"users": [{**base_user, "userName": deleted_name, "userStatus": 0}]}, deps=[made], after=[user_probe(deleted_name, absent=True)])
    observe("U10", "批量注册用户并授权会议室 | 删除不存在用户", "POST", path, {"users": [{**base_user, "userName": deleted_name, "userStatus": 0}]}, deps=[delete])
    for label, changes in (("不存在会议室", {"roomId": -99999}), ("多参", {"extra": 1})):
        name = label[:2] + var("run")
        observe("U10", "批量注册用户并授权会议室 | " + label, "POST", path, {"users": [{**base_user, "userName": name}], **changes},
                after=[{"method": "POST", "path": "/api/v1/user/list", "data": {"searchKey": name, "searchType": "1"}}])
    for scenario, (label, entries) in enumerate((("同批重复用户名", [1, 1]), ("同用户混合增删", [1, 0]), ("有效项在前", [1, -1]), ("有效项在后", [-1, 1]))):
        users = [{**base_user, "userName": "mix" + str(scenario) + var("run") + (str(i) if -1 in entries else ""), "userStatus": status} for i, status in enumerate(entries)]
        observe("U10", "批量注册用户并授权会议室 | " + label, "POST", path, {"roomId": var("room_id"), "users": users}, deps=roomids,
                after=[p for u in users for p in ({"method": "POST", "path": "/api/v1/user/list", "data": {"searchKey": u["userName"], "searchType": "1"}}, {"method": "GET", "path": "/api/v1/room/roomList/" + u["userName"], "data": {}})])
    observe("U10", "批量注册用户并授权会议室 | 管理员与参会人权限区分", "POST", path, {},
            blocked="授权列表不返回meetingRole；需要终端用户身份权限探针，不能用服务端会控Token代替")
    combinations = [
        ('专家和监管各3路RTSP，分别授权管理员和参会人', [(1, 3, 0), (2, 2, 0)]),
        ('评标室管理员和投标人各3路RTSP，分别授权管理员和参会人', [(3, 3, 0), (4, 2, 0)]),
        ('批量创建10个用户，各3路RTSP，混合会议角色和密码类型并授权',
         [(i % 4 + 1, 3 if i % 2 == 0 else 2, (i // 2) % 2) for i in range(10)]),
    ]
    SPECS['S24_017'] = {'depends': [], 'request': {'searchKey': 'CES440-room', 'searchType': 0, 'pageNumber': 1, 'pageSize': 1},
                       'assertions': {**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': True, 'rules': {'$.roomId': {'op': 'gt', 'value': 0}, '$.roomName': 'contains:CES440-room'}}},
                       'extract': {'v440_batch_room_id': '$.data.records[0].roomId'},
                       'basis': '复用已有会议室名称查询，选择此前创建的CES440独立测试会议室', 'design': '场景前置',
                       'verification_limit': '仅复用名称查询作为新批量场景前置；不代表旧标题前缀的其他操作已执行'}
    for scenario, (title, combinations_for_case) in enumerate(combinations, 1):
        users, probes = [], []
        for index, (user_type, meeting_role, password_type) in enumerate(combinations_for_case, 1):
            username = f'multi{scenario}_{index:02d}_' + var('run')
            password = f'Ces440Mix{scenario}{index:02d}Test'
            digest = hashlib.md5(password.encode('utf-8')).hexdigest()
            user_streams = [{'name': f'用户{index}-摄像头{camera}', 'addr': f'rtsp://192.0.2.{camera}:554/multi{scenario}/user{index}/live'} for camera in (1, 2, 3)]
            user = {'userName': username, 'nickName': f'批量场景{scenario}用户{index:02d}',
                    'password': password if password_type == 0 else digest, 'passwordType': password_type,
                    'userStatus': 1, 'meetingRole': meeting_role,
                    'publicData': {'userType': user_type}, 'privateData': {'streams': user_streams}}
            users.append(user)
            probes.append(user_probe(username, {'$.userId': {'op': 'gt', 'value': 0}, '$.displayName': user['nickName'],
                                               '$.publicData.userType': user_type,
                                               '$.privateData.streams': {'op': 'set_equals', 'value': user_streams},
                                               '$.password': digest.upper()}))
            probes.append(auth_probe(username, var('batch_room_id')))
        add('U10', '批量注册用户并授权会议室 | ' + title, 'POST', path, {'roomId': var('batch_room_id'), 'users': users},
            deps=['S24_017'], assertions={'$.code': '0', '$.msg': 'SUCCESS'}, after=probes,
            design='场景法/会议角色与密码类型组合覆盖', basis='用户指定3个多用户多流授权场景；用户类型1/2/3/4，会议角色3管理员、2参会人',
            verification_limit='逐用户验证类型、3路流、密码摘要和授权存在；查询接口不返回meetingRole，不把授权存在等同于角色行为验证')


def batch_user_updates(roomids):
    """U10 update and room-auth clearing coverage for the revised 4.40 API."""
    batch_path = "/api/v1/user/batch"
    auth_path = "/api/v1/room/authUser"
    setup_success = {"$.code": "0", "$.msg": "contains:SUCCESS"}
    exact_auth_success = {"$.code": "0", "$.msg": "SUCCESS", "$.data": None}
    original_streams = [{"name": "原始摄像头", "addr": "rtsp://192.0.2.20:554/original"}]

    def total_one_probe(name, expected=None, absent=False):
        probe = user_probe(name, expected, absent=absent)
        probe["assert"]["$.data.total"] = 1
        return probe

    def user_snapshot(name, prefix):
        return {
            "method": "POST", "path": "/api/v1/user/list",
            "data": {"searchKey": name, "searchType": "1"},
            "paginate": True,
            "extract": {
                prefix + "id": "$.data.records[0].userId",
                prefix + "password": "$.data.records[0].password",
                prefix + "display": "$.data.records[0].displayName",
                prefix + "depart": "$.data.records[0].departId",
                prefix + "private": "$.data.records[0].privateData",
                prefix + "public": "$.data.records[0].publicData",
            },
        }

    def auth_snapshot(name, room, key):
        return {"name": key, "room": room, "users": [name]}

    # U10_069: existing user update and authorization in one call.
    u69 = var("u10_update69")
    old_password = "U10OldPass9"
    new_password = "U10NewPass9"
    new_digest = hashlib.md5(new_password.encode("utf-8")).hexdigest().upper()
    setup69 = [
        {"title": "准备U10_069已有用户", "method": "POST", "path": batch_path,
         "data": {"users": [{"userName": u69, "nickName": "更新前昵称", "password": old_password,
                              "passwordType": 0, "userStatus": 1, "departId": 1,
                              "publicData": {"userType": 1}, "privateData": {"streams": original_streams}}]},
         "assert": setup_success},
        {"title": "准备U10_069对照会议授权", "method": "POST", "path": batch_path,
         "data": {"roomId": var("other_room_id"), "users": [{"userName": u69, "password": old_password,
                                                               "userStatus": 1, "meetingRole": 2}]},
         "assert": setup_success},
    ]
    add("U10", "批量注册用户并授权会议室 | 已存在用户更新信息并授权", "POST", batch_path,
        {"roomId": var("room_id"), "users": [{"userName": u69, "nickName": "更新后昵称",
            "password": new_password, "passwordType": 0, "userStatus": 1, "departId": 1,
            "meetingRole": 2, "publicData": {"userType": 4},
            "privateData": {"streams": [{"name": "更新后摄像头", "addr": "rtsp://192.0.2.30:554/updated"}]}}]},
        deps=roomids, setup=setup69, snapshots=[user_snapshot(u69, "v440_u10_069_")],
        auth_set_snapshots=[auth_snapshot(u69, var("other_room_id"), "v440_u10_069_other_before")],
        auth_set_checks=[{"label": "U10_069对照会议授权保持", "snapshot": "${v440_u10_069_other_before}",
                          "room": var("other_room_id"), "users": [u69], "added": [], "removed": []}],
        assertions=setup_success,
        after=[total_one_probe(u69, {"$.userId": "${v440_u10_069_id}", "$.displayName": "更新后昵称",
                                     "$.password": new_digest, "$.departId": 1,
                                     "$.publicData": {"op": "equals", "value": {"userType": 4}},
                                     "$.privateData": {"op": "equals", "value": {"streams": [{"name": "更新后摄像头", "addr": "rtsp://192.0.2.30:554/updated"}]}}}),
               auth_probe(u69, var("room_id")), auth_probe(u69, var("other_room_id"))],
        seed={"v440_u10_update69": "u10u69" + var("run")}, design="场景法/状态保持",
        basis="4.40变更：user/batch支持已有用户更新；验证ID不变、字段更新、授权和对照会议不受影响")

    # U10_070: two existing users, roles 3 and 2, updated in one batch.
    u70a, u70b = var("u10_update70_admin"), var("u10_update70_attendee")
    digest70a = hashlib.md5("U1070NewAdmin9".encode("utf-8")).hexdigest().upper()
    digest70b = hashlib.md5("U1070NewAttendee9".encode("utf-8")).hexdigest().upper()
    setup70 = [{"title": "准备U10_070两个已有用户", "method": "POST", "path": batch_path,
                "data": {"users": [
                    {"userName": u70a, "nickName": "70原管理员", "password": "U1070OldPass9", "userStatus": 1,
                     "departId": 1, "publicData": {"userType": 1}, "privateData": {"streams": original_streams}},
                    {"userName": u70b, "nickName": "70原参会人", "password": "U1070OldPass9", "userStatus": 1,
                     "departId": 1, "publicData": {"userType": 2}, "privateData": {"streams": original_streams}},
                ]}, "assert": setup_success}]
    snapshots70 = [user_snapshot(u70a, "v440_u10_070_a_"), user_snapshot(u70b, "v440_u10_070_b_")]
    add("U10", "批量注册用户并授权会议室 | 同批更新管理员和参会人", "POST", batch_path,
        {"roomId": var("room_id"), "users": [
            {"userName": u70a, "nickName": "70新管理员", "password": "U1070NewAdmin9", "userStatus": 1,
             "departId": 1, "meetingRole": 3, "publicData": {"userType": 3},
             "privateData": {"streams": [{"name": "70管理员流", "addr": "rtsp://192.0.2.31:554/u70a"}]}},
            {"userName": u70b, "nickName": "70新参会人", "password": "U1070NewAttendee9", "userStatus": 1,
             "departId": 1, "meetingRole": 2, "publicData": {"userType": 4},
             "privateData": {"streams": [{"name": "70参会人流", "addr": "rtsp://192.0.2.32:554/u70b"}]}},
        ]}, deps=roomids, setup=setup70, snapshots=snapshots70, assertions=setup_success,
        after=[total_one_probe(u70a, {"$.userId": "${v440_u10_070_a_id}", "$.displayName": "70新管理员",
                                      "$.password": digest70a, "$.departId": 1, "$.publicData.userType": 3,
                                      "$.privateData": {"op": "equals", "value": {"streams": [{"name": "70管理员流", "addr": "rtsp://192.0.2.31:554/u70a"}]} }}),
               total_one_probe(u70b, {"$.userId": "${v440_u10_070_b_id}", "$.displayName": "70新参会人",
                                      "$.password": digest70b, "$.departId": 1, "$.publicData.userType": 4,
                                      "$.privateData": {"op": "equals", "value": {"streams": [{"name": "70参会人流", "addr": "rtsp://192.0.2.32:554/u70b"}]} }}),
               auth_probe(u70a, var("room_id")), auth_probe(u70b, var("room_id"))],
        seed={"v440_u10_update70_admin": "u10u70a" + var("run"), "v440_u10_update70_attendee": "u10u70b" + var("run")},
        design="场景法/批量更新与角色覆盖", basis="4.40变更：同批更新已有用户；覆盖meetingRole=3和2，验证无重复账号")

    # U10_071: existing and new users in the same request.
    u71e, u71n = var("u10_update71_existing"), var("u10_update71_new")
    setup71 = [
        {"title": "准备U10_071已有用户", "method": "POST", "path": batch_path,
         "data": {"users": [{"userName": u71e, "nickName": "71原用户", "password": "U1071OldPass9",
                              "userStatus": 1, "departId": 1, "publicData": {"userType": 1},
                              "privateData": {"streams": original_streams}}]}, "assert": setup_success},
        {"title": "准备U10_071已有用户对照会议授权", "method": "POST", "path": batch_path,
         "data": {"roomId": var("other_room_id"), "users": [{"userName": u71e, "userStatus": 1, "meetingRole": 2}]},
         "assert": setup_success},
    ]
    new71_digest = hashlib.md5("U1071NewPass9".encode("utf-8")).hexdigest().upper()
    add("U10", "批量注册用户并授权会议室 | 已存在用户与新用户混合更新创建", "POST", batch_path,
        {"roomId": var("room_id"), "users": [
            {"userName": u71e, "nickName": "71更新用户", "password": "U1071NewPass9", "userStatus": 1,
             "meetingRole": 3},
            {"userName": u71n, "nickName": "71新用户", "password": "U1071CreatePass9", "userStatus": 1,
             "departId": 1, "meetingRole": 2},
        ]}, deps=roomids, setup=setup71, snapshots=[user_snapshot(u71e, "v440_u10_071_")],
        auth_set_snapshots=[auth_snapshot(u71e, var("other_room_id"), "v440_u10_071_other_before")],
        auth_set_checks=[{"label": "U10_071已有用户对照会议授权保持", "snapshot": "${v440_u10_071_other_before}",
                          "room": var("other_room_id"), "users": [u71e], "added": [], "removed": []}],
        assertions=setup_success,
        after=[total_one_probe(u71e, {"$.userId": "${v440_u10_071_id}", "$.displayName": "71更新用户",
                                      "$.password": new71_digest, "$.departId": 1,
                                      "$.publicData": {"op": "equals", "value": {"userType": 1}},
                                      "$.privateData": {"op": "equals", "value": {"streams": original_streams}}}),
               total_one_probe(u71n, {"$.displayName": "71新用户"}), auth_probe(u71e, var("room_id")),
               auth_probe(u71n, var("room_id")), auth_probe(u71e, var("other_room_id"))],
        seed={"v440_u10_update71_existing": "u10u71e" + var("run"), "v440_u10_update71_new": "u10u71n" + var("run")},
        design="场景法/新增与更新混合", basis="4.40变更：同批区分已有用户更新和新用户创建")

    # U10_072: user-only update keeps both existing room permissions.
    u72 = var("u10_update72")
    setup72 = [
        {"title": "准备U10_072已有用户", "method": "POST", "path": batch_path,
         "data": {"users": [{"userName": u72, "nickName": "72原用户", "password": "U1072OldPass9", "userStatus": 1,
                              "departId": 1, "publicData": {"userType": 1}, "privateData": {"streams": original_streams}}]},
         "assert": setup_success},
        {"title": "准备U10_072目标会议授权", "method": "POST", "path": batch_path,
         "data": {"roomId": var("room_id"), "users": [{"userName": u72, "userStatus": 1, "meetingRole": 2}]},
         "assert": setup_success},
        {"title": "准备U10_072对照会议授权", "method": "POST", "path": batch_path,
         "data": {"roomId": var("other_room_id"), "users": [{"userName": u72, "userStatus": 1, "meetingRole": 2}]},
         "assert": setup_success},
    ]
    add("U10", "批量注册用户并授权会议室 | 不传roomId仅更新用户信息", "POST", batch_path,
        {"users": [{"userName": u72, "nickName": "72仅资料更新", "password": "U1072NewPass9",
                     "userStatus": 1, "publicData": {"userType": 2}}]},
        setup=setup72, snapshots=[user_snapshot(u72, "v440_u10_072_")],
        auth_set_snapshots=[auth_snapshot(u72, var("room_id"), "v440_u10_072_room_before"),
                            auth_snapshot(u72, var("other_room_id"), "v440_u10_072_other_before")],
        auth_set_checks=[{"label": "U10_072目标会议授权保持", "snapshot": "${v440_u10_072_room_before}", "room": var("room_id"), "users": [u72], "added": [], "removed": []},
                         {"label": "U10_072对照会议授权保持", "snapshot": "${v440_u10_072_other_before}", "room": var("other_room_id"), "users": [u72], "added": [], "removed": []}],
        assertions=setup_success, after=[total_one_probe(u72, {"$.userId": "${v440_u10_072_id}", "$.displayName": "72仅资料更新", "$.publicData.userType": 2}),
                                          auth_probe(u72, var("room_id")), auth_probe(u72, var("other_room_id"))],
        seed={"v440_u10_update72": "u10u72" + var("run")}, design="场景法/用户更新与授权解耦",
        basis="4.40变更：不传roomId只更新已有用户，原会议授权集合保持不变")

    # U10_073: observe actual batch-isolation semantics without assuming transaction behavior.
    u73e, u73bad = var("u10_update73_existing"), var("u10_update73_bad")
    setup73 = [{"title": "准备U10_073已有用户", "method": "POST", "path": batch_path,
                "data": {"users": [{"userName": u73e, "nickName": "73原用户", "password": "U1073OldPass9", "userStatus": 1,
                                     "departId": 1}]}, "assert": setup_success}]
    observe("U10", "批量注册用户并授权会议室 | 有效更新与非法用户混合，观察用户隔离结果", "POST", batch_path,
            {"roomId": var("room_id"), "users": [
                {"userName": u73e, "nickName": "73有效更新", "password": "U1073NewPass9", "userStatus": 1, "meetingRole": 2},
                {"userName": u73bad, "password": "bad", "userStatus": 1, "meetingRole": 2},
            ]}, deps=roomids, setup=setup73, invalid=True, verify_after_on_failure=True,
            after=[total_one_probe(u73e), total_one_probe(u73bad, absent=True), auth_probe(u73e, var("room_id"))],
            seed={"v440_u10_update73_existing": "u10u73e" + var("run"), "v440_u10_update73_bad": "u10u73b" + var("run")},
            design="场景法/部分失败与副作用观察")

    # U10_074/U10_075: room/authUser full clear, then idempotent repeat.
    clear_users = [var("u10_clear74_a"), var("u10_clear74_b")]
    setup_clear = [
        {"title": "准备U10_074清权用户", "method": "POST", "path": batch_path,
         "data": {"users": [{"userName": clear_users[0], "password": "U1074Pass9", "userStatus": 1},
                              {"userName": clear_users[1], "password": "U1074Pass9", "userStatus": 1}]}, "assert": setup_success},
        {"title": "建立U10_074目标会议授权", "method": "POST", "path": batch_path,
         "data": {"roomId": var("room_id"), "users": [{"userName": clear_users[0], "userStatus": 1, "meetingRole": 2},
                                                          {"userName": clear_users[1], "userStatus": 1, "meetingRole": 3}]}, "assert": setup_success},
        {"title": "建立U10_074对照会议授权", "method": "POST", "path": batch_path,
         "data": {"roomId": var("other_room_id"), "users": [{"userName": clear_users[0], "userStatus": 1, "meetingRole": 2}]}, "assert": setup_success},
    ]
    add("U10", "给会议室授权用户 | 清除会议室全部授权用户", "POST", auth_path,
        {"roomId": var("room_id"), "authType": "0", "roomUserStr": ""}, deps=roomids, setup=setup_clear,
        auth_set_snapshots=[{"name": "v440_u10_clear74_before", "room": var("room_id"), "users": clear_users},
                            {"name": "v440_u10_clear74_other_before", "room": var("other_room_id"), "users": clear_users}],
        auth_set_checks=[{"label": "U10_074目标会议授权全部清除", "snapshot": "${v440_u10_clear74_before}", "room": var("room_id"), "users": clear_users, "added": [], "removed": clear_users},
                         {"label": "U10_074对照会议授权保持", "snapshot": "${v440_u10_clear74_other_before}", "room": var("other_room_id"), "users": clear_users, "added": [], "removed": []}],
        assertions=exact_auth_success,
        after=[total_one_probe(clear_users[0]), total_one_probe(clear_users[1]), auth_probe(clear_users[0], var("room_id"), False), auth_probe(clear_users[1], var("room_id"), False), auth_probe(clear_users[0], var("other_room_id"))],
        seed={"v440_u10_clear74_a": "u10c74a" + var("run"), "v440_u10_clear74_b": "u10c74b" + var("run")},
        design="场景法/授权集合差异", basis="4.40变更：room/authUser支持authType=0且roomUserStr为空时清空整室授权")
    add("U10", "给会议室授权用户 | 重复清除及跨会议权限保持", "POST", auth_path,
        {"roomId": var("room_id"), "authType": "0", "roomUserStr": ""}, deps=["U10_074"],
        assertions=exact_auth_success,
        auth_set_snapshots=[{"name": "v440_u10_clear75_before", "room": var("room_id"), "users": clear_users},
                            {"name": "v440_u10_clear75_other_before", "room": var("other_room_id"), "users": clear_users}],
        auth_set_checks=[{"label": "U10_075目标会议仍为空", "snapshot": "${v440_u10_clear75_before}", "room": var("room_id"), "users": clear_users, "added": [], "removed": []},
                         {"label": "U10_075对照会议授权保持", "snapshot": "${v440_u10_clear75_other_before}", "room": var("other_room_id"), "users": clear_users, "added": [], "removed": []}],
        after=[total_one_probe(clear_users[0]), total_one_probe(clear_users[1]), auth_probe(clear_users[0], var("room_id"), False), auth_probe(clear_users[1], var("room_id"), False), auth_probe(clear_users[0], var("other_room_id"))],
        design="场景法/幂等性与隔离", basis="重复清除不删除用户且不影响其他会议授权")


def auth_user_batch(parent, roomids):
    """S29: focused /room/authUserBatch coverage approved for the 4.40 cycle."""
    path = "/api/v1/room/authUserBatch"
    success = {"$.code": "0", "$.msg": "SUCCESS", "$.data": None}
    partial = lambda names: {
        "$.code": "4021", "$.msg": "授权失败",
        "$.data": {"op": "key_set_equals", "key": "userName", "value": names, "detail": "error"},
    }
    invalid_fields = lambda fields: {
        "$.code": "9003", "$.msg": "非法的数据格式，参数没有经过校验",
        "$.data": {"op": "key_set_equals", "key": "field", "value": fields, "detail": "message"},
    }
    limitation = (
        "查询接口不返回meetingRole；自动化只证明meetingRole=2/3参数被接受且用户获得会议权限，"
        "不能据授权列表证明管理员与参会人的实际操作权限不同。"
    )
    setup_success = {"$.code": "0", "$.msg": "SUCCESS"}

    def new_user(name, role, **extra):
        return {"userName": name, "password": "S29ValidPass9", "userStatus": 1,
                "meetingRole": role, **extra}

    def created(name, **fields):
        return user_probe(name, {"$.userId": TYPE("integer"), "$.userName": name, **fields})

    # 1. Existing users: all creation-only fields in the main call must be ignored.
    existing_admin, existing_attendee = var("s29_existing_admin"), var("s29_existing_attendee")
    original_password = "S29OriginalPass9"
    original_digest = hashlib.md5(original_password.encode("utf-8")).hexdigest().upper()
    original_streams = [{"name": "原始摄像头", "addr": "rtsp://192.0.2.20:554/original"}]
    setup_existing = {
        "title": "准备两个已存在用户",
        "method": "POST", "path": "/api/v1/user/batch",
        "data": {"users": [
            {"userName": existing_admin, "nickName": "原管理员资料", "password": original_password,
             "passwordType": 0, "userStatus": 1, "departId": 1,
             "publicData": {"userType": 1}, "privateData": {"streams": original_streams}},
            {"userName": existing_attendee, "nickName": "原参会人资料", "password": original_password,
             "passwordType": 0, "userStatus": 1, "departId": 1,
             "publicData": {"userType": 2}, "privateData": {"streams": original_streams}},
        ]},
        "assert": setup_success,
    }
    snapshots = []
    unchanged = []
    for suffix, name in (("admin", existing_admin), ("attendee", existing_attendee)):
        prefix = "v440_s29_existing_" + suffix + "_"
        snapshots.append({"method": "POST", "path": "/api/v1/user/list",
                          "data": {"searchKey": name, "searchType": "1"}, "extract": {
                              prefix + "id": "$.data.records[0].userId",
                              prefix + "password": "$.data.records[0].password",
                              prefix + "display": "$.data.records[0].displayName",
                              prefix + "depart": "$.data.records[0].departId",
                              prefix + "private": "$.data.records[0].privateData",
                              prefix + "public": "$.data.records[0].publicData",
                          }})
        unchanged.append(user_probe(name, {
            "$.userId": "${" + prefix + "id}", "$.password": "${" + prefix + "password}",
            "$.displayName": "${" + prefix + "display}", "$.departId": "${" + prefix + "depart}",
            "$.privateData": {"op": "equals", "value": "${" + prefix + "private}"},
            "$.publicData": {"op": "equals", "value": "${" + prefix + "public}"},
        }))
        unchanged.append(auth_probe(name, var("room_id")))
    cid = add("S29", "authUserBatch | 已存在用户直接授权，创建参数被忽略", "POST", path,
              {"roomId": var("room_id"), "users": [
                  {**new_user(existing_admin, 3, departId=var("parent_id")), "password": "WrongAdminPass9",
                   "nickName": "不应覆盖管理员", "publicData": {"userType": 4},
                   "privateData": {"streams": [{"name": "不应覆盖", "addr": "rtsp://192.0.2.21:554/ignored"}]}},
                  {**new_user(existing_attendee, 2, departCode=var("parent_code")), "password": "WrongAttendee9",
                   "nickName": "不应覆盖参会人", "publicData": {"userType": 3},
                   "privateData": {"streams": [{"name": "不应覆盖", "addr": "rtsp://192.0.2.22:554/ignored"}]}},
              ]}, deps=[parent, *roomids], assertions=success, after=unchanged, snapshots=snapshots,
              seed={"v440_s29_existing_admin": "s29e1a" + var("run"),
                    "v440_s29_existing_attendee": "s29e1b" + var("run")},
              setup=[setup_existing], design="场景法/状态保持", basis="已批准S29方案：已存在用户只授权，不覆盖创建字段",
              verification_limit=limitation)
    assert cid == "S29_001"

    # 2. New users by departId.
    depart_admin, depart_attendee = var("s29_depart_admin"), var("s29_depart_attendee")
    password2 = "S29DepartPass9"
    digest2 = hashlib.md5(password2.encode("utf-8")).hexdigest().upper()
    add("S29", "authUserBatch | 不存在用户按departId创建并授权", "POST", path,
        {"roomId": var("room_id"), "users": [
            {**new_user(depart_admin, 3, departId=var("parent_id")), "password": password2, "nickName": "S29部门管理员"},
            {**new_user(depart_attendee, 2, departId=var("parent_id")), "password": password2, "nickName": "S29部门参会人"},
        ]}, deps=[parent, *roomids], assertions=success,
        seed={"v440_s29_depart_admin": "s29d2a" + var("run"),
              "v440_s29_depart_attendee": "s29d2b" + var("run")},
        after=[created(depart_admin, **{"$.displayName": "S29部门管理员", "$.departId": var("parent_id"), "$.password": digest2}),
               auth_probe(depart_admin, var("room_id")),
               created(depart_attendee, **{"$.displayName": "S29部门参会人", "$.departId": var("parent_id"), "$.password": digest2}),
               auth_probe(depart_attendee, var("room_id"))],
        design="场景法", basis="已批准S29方案：有效departId创建两种会议角色", verification_limit=limitation)

    # 3. New users by a code/id pair selected from one full-list record.
    code_admin, code_attendee = var("s29_code_admin"), var("s29_code_attendee")
    add("S29", "authUserBatch | 不存在用户按departCode创建并授权", "POST", path,
        {"roomId": var("room_id"), "users": [
            {"userName": code_admin, "userStatus": 1, "meetingRole": 3, "departCode": var("s29_depart_code")},
            {"userName": code_attendee, "userStatus": 1, "meetingRole": 2, "departCode": var("s29_depart_code")},
        ]}, deps=[parent, *roomids], assertions=success, select_department_pair=True,
        seed={"v440_s29_code_admin": "s29c3a" + var("run"),
              "v440_s29_code_attendee": "s29c3b" + var("run")},
        after=[created(code_admin, **{"$.displayName": code_admin, "$.departId": var("s29_depart_id"), "$.password": "regex:[0-9A-Fa-f]{32}"}),
               auth_probe(code_admin, var("room_id")),
               created(code_attendee, **{"$.displayName": code_attendee, "$.departId": var("s29_depart_id"), "$.password": "regex:[0-9A-Fa-f]{32}"}),
               auth_probe(code_attendee, var("room_id"))],
        design="场景法/同记录关联提取", basis="已批准S29方案：从组织全量列表同一记录提取code/departId",
        verification_limit=limitation + " 未声明随机密码明文组成。")

    # 4. Existing/new mixed batch covers departId/departCode, plain/MD5 and roles 2/3/4.
    mixed_existing, mixed_plain, mixed_md5 = var("s29_mixed_existing"), var("s29_mixed_plain"), var("s29_mixed_md5")
    mixed_original = "S29MixedOriginal9"
    mixed_plain_password = "S29MixedPlain9"
    mixed_plain_digest = hashlib.md5(mixed_plain_password.encode("utf-8")).hexdigest().upper()
    mixed_md5_digest = hashlib.md5(b"S29MixedMd5Pass9").hexdigest()
    mixed_setup = {"title": "准备混合批次中的已存在用户", "method": "POST", "path": "/api/v1/user/batch",
                   "data": {"users": [{"userName": mixed_existing, "nickName": "混合原用户", "password": mixed_original,
                                          "passwordType": 0, "userStatus": 1, "departId": 1,
                                          "publicData": {"userType": 2}, "privateData": {"streams": original_streams}}]},
                   "assert": setup_success}
    mixed_snapshots = [{"method": "POST", "path": "/api/v1/user/list",
                        "data": {"searchKey": mixed_existing, "searchType": "1"}, "extract": {
                            "v440_s29_mixed_existing_id": "$.data.records[0].userId",
                            "v440_s29_mixed_existing_password": "$.data.records[0].password",
                            "v440_s29_mixed_existing_display": "$.data.records[0].displayName",
                            "v440_s29_mixed_existing_depart": "$.data.records[0].departId",
                            "v440_s29_mixed_existing_private": "$.data.records[0].privateData",
                            "v440_s29_mixed_existing_public": "$.data.records[0].publicData",
                        }}]
    add("S29", "authUserBatch | 已存在用户与新用户混合，全部成功", "POST", path,
        {"roomId": var("room_id"), "users": [
            {**new_user(mixed_existing, 3, departId=var("parent_id")), "password": "WrongMixedPass9", "nickName": "不应覆盖混合用户"},
            {**new_user(mixed_plain, 2, departId=var("parent_id")), "password": mixed_plain_password, "nickName": "混合明文用户"},
            {**new_user(mixed_md5, 3, departCode=var("parent_code")), "password": mixed_md5_digest, "passwordType": 1, "nickName": "混合MD5用户"},
        ]}, deps=[parent, *roomids], assertions=success, setup=[mixed_setup], snapshots=mixed_snapshots,
        seed={"v440_s29_mixed_existing": "s29m4e" + var("run"), "v440_s29_mixed_plain": "s29m4p" + var("run"),
              "v440_s29_mixed_md5": "s29m4d" + var("run")},
        after=[user_probe(mixed_existing, {"$.userId": var("s29_mixed_existing_id"), "$.password": var("s29_mixed_existing_password"),
                    "$.displayName": var("s29_mixed_existing_display"), "$.departId": var("s29_mixed_existing_depart"),
                    "$.privateData": {"op": "equals", "value": var("s29_mixed_existing_private")},
                    "$.publicData": {"op": "equals", "value": var("s29_mixed_existing_public")}}),
               auth_probe(mixed_existing, var("room_id")),
               created(mixed_plain, **{"$.displayName": "混合明文用户", "$.departId": var("parent_id"), "$.password": mixed_plain_digest}),
               auth_probe(mixed_plain, var("room_id")),
               created(mixed_md5, **{"$.displayName": "混合MD5用户", "$.departId": var("parent_id"), "$.password": mixed_md5_digest.upper()}),
               auth_probe(mixed_md5, var("room_id"))],
        design="场景法/组合覆盖", basis="接口协议：meetingRole仅允许2/3；混合复用与创建覆盖组织、密码和两种有效会议角色",
        verification_limit=limitation)

    # 5. Default authType is incremental. The cohort is every S29 user known before this request.
    inc_admin, inc_attendee = var("s29_inc_admin"), var("s29_inc_attendee")
    primary_cohort = [existing_admin, existing_attendee, depart_admin, depart_attendee,
                      code_admin, code_attendee, mixed_existing, mixed_plain, mixed_md5,
                      inc_admin, inc_attendee]
    add("S29", "authUserBatch | 不传authType默认增量授权", "POST", path,
        {"roomId": var("room_id"), "users": [new_user(inc_admin, 3), new_user(inc_attendee, 2)]},
        deps=['S29_001', 'S29_002', 'S29_003', 'S29_004', *roomids], assertions=success,
        seed={"v440_s29_inc_admin": "s29i5a" + var("run"), "v440_s29_inc_attendee": "s29i5b" + var("run")},
        auth_set_snapshots=[{"name": "v440_s29_incremental_before", "room": var("room_id"), "users": primary_cohort}],
        auth_set_checks=[{"label": "默认增量授权集合", "snapshot": var("s29_incremental_before"),
                          "room": var("room_id"), "users": primary_cohort,
                          "added": [inc_admin, inc_attendee], "removed": []}],
        after=[created(inc_admin), auth_probe(inc_admin, var("room_id")),
               created(inc_attendee), auth_probe(inc_attendee, var("room_id"))],
        design="场景法/集合差异", basis="已批准S29方案：authType缺省为增量授权", verification_limit=limitation)

    # 6. Full replacement uses the second independently-created room.
    full_old, full_admin, full_attendee = var("s29_full_old"), var("s29_full_admin"), var("s29_full_attendee")
    setup_full = [
        {"title": "准备全量授权基线用户", "method": "POST", "path": "/api/v1/user/batch",
         "data": {"users": [{"userName": full_old, "password": "S29FullOldPass9", "userStatus": 1}]}, "assert": setup_success},
        {"title": "建立独立会议室授权基线及对照会议权限", "method": "POST", "path": path,
         "data": {"roomId": var("other_room_id"), "users": [new_user(full_old, 2)]}, "assert": success},
        {"title": "建立旧用户对照会议权限", "method": "POST", "path": path,
         "data": {"roomId": var("room_id"), "users": [new_user(full_old, 2)]}, "assert": success},
    ]
    add("S29", "authUserBatch | authType=0全量替换授权", "POST", path,
        {"roomId": var("other_room_id"), "authType": 0,
         "users": [new_user(full_admin, 3), new_user(full_attendee, 2)]},
        deps=[*roomids], assertions=success, setup=setup_full,
        seed={"v440_s29_full_old": "s29f6o" + var("run"), "v440_s29_full_admin": "s29f6a" + var("run"),
              "v440_s29_full_attendee": "s29f6b" + var("run")},
        auth_set_snapshots=[{"name": "v440_s29_full_before", "room": var("other_room_id"),
                             "users": [full_old, full_admin, full_attendee]}],
        auth_set_checks=[{"label": "全量替换授权集合", "snapshot": var("s29_full_before"),
                          "room": var("other_room_id"), "users": [full_old, full_admin, full_attendee],
                          "added": [full_admin, full_attendee], "removed": [full_old]}],
        after=[created(full_old), auth_probe(full_old, var("other_room_id"), False), auth_probe(full_old, var("room_id")),
               created(full_admin), auth_probe(full_admin, var("other_room_id")),
               created(full_attendee), auth_probe(full_attendee, var("other_room_id"))],
        design="场景法/集合差异", basis="已批准S29方案：独立会议室验证全量替换且不影响用户与对照会议",
        verification_limit=limitation)

    # 7. Business-level failures are isolated per user.
    p7_admin, p7_bad_id, p7_attendee, p7_bad_code = [var(x) for x in
        ("s29_p7_admin", "s29_p7_bad_id", "s29_p7_attendee", "s29_p7_bad_code")]
    add("S29", "authUserBatch | 组织错误用户与有效用户混合", "POST", path,
        {"roomId": var("room_id"), "users": [new_user(p7_admin, 3), new_user(p7_bad_id, 2, departId=2147483000),
         new_user(p7_attendee, 2), new_user(p7_bad_code, 3, departCode="missing" + var("run"))]},
        deps=[*roomids], assertions=partial([p7_bad_id, p7_bad_code]), verify_after_on_failure=True,
        seed={"v440_s29_p7_admin": "s29p7a" + var("run"), "v440_s29_p7_bad_id": "s29p7i" + var("run"),
              "v440_s29_p7_attendee": "s29p7b" + var("run"), "v440_s29_p7_bad_code": "s29p7c" + var("run")},
        after=[created(p7_admin), auth_probe(p7_admin, var("room_id")), user_probe(p7_bad_id, absent=True),
               created(p7_attendee), auth_probe(p7_attendee, var("room_id")), user_probe(p7_bad_code, absent=True)],
        design="场景法/用户隔离", basis="已批准S29方案：业务失败明细按用户名无序精确比较", verification_limit=limitation)

    p8_bad, p8_valid = var("s29_p8_bad"), var("s29_p8_valid")
    # 8-11. DTO/Bean Validation rejects the complete request before per-user processing.
    add("S29", "authUserBatch | departCode和departId同时传，整批参数校验失败", "POST", path,
        {"roomId": var("room_id"), "users": [new_user(p8_bad, 3, departId=var("parent_id"), departCode=var("parent_code")),
                                                new_user(p8_valid, 2)]},
        deps=[parent, *roomids], assertions=invalid_fields(["users[0].onlyOneDepartSpecified"]),
        seed={"v440_s29_p8_bad": "s29p8x" + var("run"), "v440_s29_p8_valid": "s29p8v" + var("run")},
        after=[user_probe(p8_bad, absent=True), user_probe(p8_valid, absent=True)],
        design="等价类划分/整批拒绝", basis="接口协议：departCode与departId二选一，同时传报参数错误，整批用户不处理")

    p9_short, p9_cn, p9_space, p9_valid = [var(x) for x in
        ("s29_p9_short", "s29_p9_cn", "s29_p9_space", "s29_p9_valid")]
    add("S29", "authUserBatch | 多个非法密码导致整批参数校验失败", "POST", path,
        {"roomId": var("room_id"), "users": [
            {**new_user(p9_short, 3), "password": "Abc1234"},
            {**new_user(p9_cn, 2), "password": "中文Test123"},
            {**new_user(p9_space, 3), "password": "Test 1234"}, new_user(p9_valid, 2)]},
        deps=[*roomids], assertions=invalid_fields(["users[0].password", "users[1].password", "users[2].password"]),
        seed={"v440_s29_p9_short": "s29p9s" + var("run"), "v440_s29_p9_cn": "s29p9c" + var("run"),
              "v440_s29_p9_space": "s29p9p" + var("run"), "v440_s29_p9_valid": "s29p9v" + var("run")},
        after=[user_probe(p9_short, absent=True), user_probe(p9_cn, absent=True),
               user_probe(p9_space, absent=True), user_probe(p9_valid, absent=True)],
        design="等价类划分/整批拒绝", basis="接口协议：密码8-32位、至少两类混合且不含中文和空格；任一项不合法则整批不处理")

    p10_bad, p10_valid = [var(x) for x in ("s29_p10_bad", "s29_p10_valid")]
    add("S29", "authUserBatch | meetingRole=4，按实际结果创建并授权成功", "POST", path,
        {"roomId": var("room_id"), "users": [
            new_user(p10_bad, 4), new_user(p10_valid, 2)]},
        deps=[*roomids], assertions=success,
        seed={"v440_s29_p10_bad": "s29p10x" + var("run"),
              "v440_s29_p10_valid": "s29p10v" + var("run")},
        after=[created(p10_bad), auth_probe(p10_bad, var("room_id")),
               created(p10_valid), auth_probe(p10_valid, var("room_id"))],
        design="兼容性场景/实际结果冻结", basis="用户确认按当前实际结果断言：meetingRole=4返回0/SUCCESS并创建、授权成功",
        verification_limit="查询接口不返回meetingRole；本用例只证明参数4被接受、用户创建且授权存在，不证明角色4的实际权限语义")

    p11_valid = "中@+" + "a" * 17 + var("run")
    p11_long = "b" * 21 + var("run")
    add("S29", "authUserBatch | 用户名32位与33位混合，整批参数校验失败", "POST", path,
        {"roomId": var("room_id"), "users": [new_user(p11_valid, 3), new_user(p11_long, 2)]},
        deps=[*roomids], assertions=invalid_fields(["users[1].userName"]),
        after=[user_probe(p11_valid, absent=True), user_probe(p11_long, absent=True)],
        design="边界值分析/整批拒绝", basis="接口协议：用户名最长32位；批次包含33位用户名时整批不处理")

    # 12-17. Request-level failures with explicit user/auth side-effect checks.
    r12_admin, r12_attendee = var("s29_r12_admin"), var("s29_r12_attendee")
    add("S29", "authUserBatch | 会议室不存在", "POST", path,
        {"roomId": 2147483000, "users": [new_user(r12_admin, 3), new_user(r12_attendee, 2)]},
        assertions={"$.code": "1021", "$.msg": "会议室不存在", "$.data": None},
        seed={"v440_s29_r12_admin": "s29r12a" + var("run"), "v440_s29_r12_attendee": "s29r12b" + var("run")},
        after=[user_probe(r12_admin, absent=True), user_probe(r12_attendee, absent=True)],
        design="等价类划分/副作用反查", basis="已批准S29方案：不存在会议室整请求失败且不产生用户")

    r13_admin, r13_attendee = var("s29_r13_admin"), var("s29_r13_attendee")
    add("S29", "authUserBatch | roomId缺失", "POST", path,
        {"users": [new_user(r13_admin, 3), new_user(r13_attendee, 2)]},
        assertions={"$.code": "9003", "$.msg": "非法的数据格式，参数没有经过校验",
                    "$.data": {"op": "key_set_equals", "key": "field", "value": ["roomId"], "detail": "message"}},
        seed={"v440_s29_r13_admin": "s29r13a" + var("run"), "v440_s29_r13_attendee": "s29r13b" + var("run")},
        after=[user_probe(r13_admin, absent=True), user_probe(r13_attendee, absent=True)],
        design="等价类划分/副作用反查", basis="当前环境精确响应：roomId缺失返回9003，所有用户均未处理")

    stable_users = [full_old, full_admin, full_attendee]
    common_stable_snapshot = lambda name: [{"name": name, "room": var("other_room_id"), "users": stable_users}]
    common_stable_check = lambda name, label: [{"label": label, "snapshot": "${" + name + "}",
        "room": var("other_room_id"), "users": stable_users, "added": [], "removed": []}]
    add("S29", "authUserBatch | users缺失", "POST", path, {"roomId": var("other_room_id")}, deps=["S29_006"],
        assertions={"$.code": "9003", "$.msg": "非法的数据格式，参数没有经过校验",
                    "$.data": {"op": "key_set_equals", "key": "field", "value": ["users"], "detail": "message"}},
        auth_set_snapshots=common_stable_snapshot("v440_s29_r14_before"),
        auth_set_checks=common_stable_check("v440_s29_r14_before", "users缺失后授权集合保持不变"),
        design="等价类划分/集合不变", basis="当前环境精确响应：用户列表不能为空")

    add("S29", "authUserBatch | users为空数组", "POST", path, {"roomId": var("other_room_id"), "users": []}, deps=["S29_006"],
        assertions={"$.code": "9003", "$.msg": "非法的数据格式，参数没有经过校验",
                    "$.data": {"op": "key_set_equals", "key": "field", "value": ["users"], "detail": "message"}},
        auth_set_snapshots=common_stable_snapshot("v440_s29_r15_before"),
        auth_set_checks=common_stable_check("v440_s29_r15_before", "users空数组后授权集合保持不变"),
        design="等价类划分/集合不变", basis="当前环境精确响应：空用户列表被拒绝")

    r16_user = var("s29_r16_user")
    add("S29", "authUserBatch | users传对象而非数组", "POST", path,
        {"roomId": var("other_room_id"), "users": new_user(r16_user, 2)}, deps=["S29_006"],
        assertions={"$.code": "9003", "$.msg": "非法的数据格式，参数没有经过校验", "$.data": None},
        seed={"v440_s29_r16_user": "s29r16" + var("run")},
        auth_set_snapshots=common_stable_snapshot("v440_s29_r16_before"),
        auth_set_checks=common_stable_check("v440_s29_r16_before", "users类型错误后授权集合保持不变"),
        after=[user_probe(r16_user, absent=True)], design="等价类划分/副作用反查",
        basis="当前环境精确响应：users对象类型错误返回9003/data=null")

    r17_user = var("s29_r17_user")
    add("S29", "authUserBatch | authType非法值字符串2", "POST", path,
        {"roomId": var("other_room_id"), "authType": "2", "users": [new_user(r17_user, 2)]}, deps=["S29_006"],
        assertions={"$.code": "9003", "$.msg": "非法的数据格式，参数没有经过校验",
                    "$.data": {"op": "key_set_equals", "key": "field", "value": ["authType"], "detail": "message"}},
        seed={"v440_s29_r17_user": "s29r17" + var("run")},
        auth_set_snapshots=common_stable_snapshot("v440_s29_r17_before"),
        auth_set_checks=common_stable_check("v440_s29_r17_before", "authType非法后授权集合保持不变"),
        after=[user_probe(r17_user, absent=True)], design="等价类划分/集合不变",
        basis="当前环境精确响应：authType仅允许0/1；失败后原授权集合不变")


def recordings():
    source = add("R05", "根据userid或用户名获取有权限查看的会议纪要列表 | 440分页获取候选数据", "GET", "/api/v1/room/record-summaries",
                 {"userId": var("record_user_id")}, paginate=True, need_records=True,
                 extract={"v440_record_candidates": "$.data.records"})
    baseline = add("R05", "根据录制与纪要ID查询录制列表 | 选择混合录制样本并保存完整基线", "GET", "/api/v1/room/record-summaries/${v440_record_group}/records", {},
                   deps=[source], record_baseline=True, paginate=True, need_records=True,
                   assertions={**SUCCESS, "$.data.records": {"op": "record_fields"}}, extract={"v440_record_baseline": "$.data.records"})
    l9 = [(a, b, (a + b) % 3) for a in range(3) for b in range(3)]
    for index, (a, b, c) in enumerate(l9, 1):
        scope, status, size = [0, 1, 2][a], [3, 4, 6][b], [1, 5, 10][c]
        rules = {"$.status": status}
        if scope:rules["$.recordScope"] = scope
        add("R05", f"根据录制与纪要ID查询录制列表 | 正交L9-{index}范围{scope}状态{status}每页{size}", "GET", "/api/v1/room/record-summaries/${v440_record_group}/records",
            {"recordScope": scope, "status": status, "pageNumber": 1, "pageSize": size}, deps=[baseline], design="正交试验L9",
            record_filter=True, assertions={**SUCCESS, "$.data.records": {"op": "all", "nonempty": True, "rules": rules}, "$.data.size": size})
    for label, query in (("默认全部", {}), ("仅全局", {"recordScope": 1}), ("仅单用户", {"recordScope": 2}), ("仅完成", {"status": 6})):
        add("R05", "根据录制与纪要ID查询录制列表 | " + label, "GET", "/api/v1/room/record-summaries/${v440_record_group}/records", {"pageNumber": 1, "pageSize": 100, **query},
            deps=[baseline], record_filter=True)
    for field, values in (("recordScope", [-1, 3, 1.5, "bad", "", "null"]), ("status", [-1, 0, 5, 7, 1.5, "bad", "", "null"])):
        for value in values:
            observe("R05", f"根据录制与纪要ID查询录制列表 | {field}={value!r}", "GET", "/api/v1/room/record-summaries/${v440_record_group}/records",
                    {"pageNumber": 1, "pageSize": 10, field: value}, deps=[baseline])
    for field in ("pageNumber", "pageSize"):
        observe("R05", "根据录制与纪要ID查询录制列表 | 缺" + field, "GET", "/api/v1/room/record-summaries/${v440_record_group}/records",
                {k: 1 if k == "pageNumber" else 10 for k in ("pageNumber", "pageSize") if k != field}, deps=[baseline], invalid=True)
    for field, path in (("groupIds", "/api/v1/room/record-summaries"), ("recordIds", "/api/v1/room/record-summaries/records")):
        for label, value in (("缺失", OMIT), ("null", None), ("空数组", [])):
            observe("R05", f"{'根据录制与纪要ID批量删除' if field == 'groupIds' else '根据录制任务ID批量删除'} | {field}{label}", "DELETE", path,
                    {} if value is OMIT else {field: value}, invalid=True)
    for label, body in (("JSON null", None), ("JSON空字符串", ""), ("JSON数组", [])):
        observe("R05", "根据录制与纪要ID批量删除 | " + label, "DELETE", "/api/v1/room/record-summaries", request(body=body), invalid=True)


def control():
    path = "/api/v1/control/" + var("control_room_id")
    online = {"method": "POST", "path": "/api/v1/room/userInRoom", "data": {"roomId": var("control_room_id"), "userName": var("control_user_name")}, "assert": {**SUCCESS, "$.data.flag": True}}
    before = [online, auth_probe(var("control_user_name"), var("control_room_id")), auth_probe(var("control_other_user_name"), var("control_room_id")), auth_probe(var("control_user_name"), var("control_other_room_id"))]
    offline = copy.deepcopy(online);offline["assert"]["$.data.flag"] = False
    removed = add("MC09", "会中控制USER_REMOVE | 请出参会人并解除当前会议授权", "POST", path,
                  {"operate": "USER_REMOVE", "param": {"userId": var("control_user_id"), "removeRoomAuth": True}},
                  control_guard=True, before=before, assertions={**SUCCESS, "$.data.result": 0},
                  after=[offline, auth_probe(var("control_user_name"), var("control_room_id"), False), auth_probe(var("control_other_user_name"), var("control_room_id")), auth_probe(var("control_user_name"), var("control_other_room_id"))], design="场景法")
    for operation, flag in (("USER_REMOVE", "removeRoomAuth"),):
        for label, value in (("省略", OMIT), ("false", False), ("null", None), ("字符串", "bad"), ("数字", 1)):
            param = {"userId": var("control_user_id")} if operation == "USER_REMOVE" else {}
            if value is not OMIT:param[flag] = value
            observe("MC09", f"会中控制{operation} | {flag}{label}", "POST", path, {"operate": operation, "param": param},
                    blocked="开关默认语义未冻结，每条需要独立在线会议/用户样本；不连续消费同一入会状态")
    COUNTERS["MC09"] = 6
    add("MC09", "会中控制CLOSE | 不传clearAuthUsers，关闭会议且保留授权用户", "POST", path,
        {"operate": "CLOSE", "param": {}},
        control_guard=True, before=before, assertions={"$.code": "0", "$.msg": "SUCCESS", "$.data.result": 0},
        after=[auth_probe(var("control_user_name"), var("control_room_id")),
               auth_probe(var("control_other_user_name"), var("control_room_id")),
               auth_probe(var("control_user_name"), var("control_other_room_id"))],
        manual=True, design="场景法/授权集合保持",
        basis="4.40变更：CLOSE移除clearAuthUsers参数；关闭会议不再承担清空授权职责",
        precondition="会议室已开启，关闭前已记录授权用户集合",
        business_expected="关闭成功，授权用户集合与关闭前一致")
    COUNTERS["MC09"] = 13
    add("MC09", "会中控制USER_REMOVE | 会议室不存在，removeRoomAuth为true，不解除用户会议权限", "POST", "/api/v1/control/2147483000",
        {"operate": "USER_REMOVE", "param": {"userId": var("control_user_id"), "removeRoomAuth": True}},
        assertions={'$.code': '0', '$.msg': 'SUCCESS', '$.data.result': 0}, design="场景法")


def roots():
    path = "/api/v1/departments/third/root"
    add("dept_440", "初始化或更新顶级组织的名称和编码 | 未初始化状态", "PUT", path,
        {"departName": "440根组织", "code": "root" + var("run")}, blocked="当前共享环境已有根组织；初始化需未初始化专属环境")
    for field, sizes in (("departName", [1, 127, 128]), ("code", [1, 31, 32])):
        for size in sizes:
            body = {"departName": "440根组织" + var("run"), "code": "r" + var("run")}
            body[field] = "根" * size if field == "departName" else "0" * max(0, size - 13) + "r" + var("run") if size >= 13 else "9"
            add("dept_440", f"初始化或更新顶级组织的名称和编码 | {field}长度{size}并恢复", "PUT", path, body, root_update=True, design="边界值分析/场景法")
    for field in ("departName", "code"):
        for label, value in (("缺失", OMIT), ("null", None), ("空值", ""), ("空白", "   "), ("错误类型", []), ("超长", "a" * (129 if field == "departName" else 33))):
            body = {"departName": "440根组织", "code": "r" + var("run")}
            if value is OMIT:body.pop(field)
            else:body[field] = value
            observe("dept_440", f"初始化或更新顶级组织的名称和编码 | {field}{label}", "PUT", path, body, invalid=True, root_update=True)


def build():
    parent = departments()
    roomids = rooms()
    user = multi_stream()
    batch_users(parent, roomids)
    batch_user_updates(roomids)
    auth_user_batch(parent, roomids)
    recordings()
    control()
    SPECS['S01_005'] = {"depends": [user, *roomids], "basis": "既有授权用例复用，隔离输入", "design": "场景法", "source": "改动清单第15行",
                         "request": {"roomId": var("room_id"), "roomUserStr": var("stream2_name") + ",2", "authType": "1"},
                         "after": [auth_probe(var("stream2_name"), var("room_id"))]}
    roots()


def compact():
    """Retain representative scenarios and reconnect their actual prerequisites."""
    keep = {
        'dept_440': [1, 2, 3, 6, 7, 8, 9, 10, 14, 15, 19, 20, 21, 26, 36, 37, 62, 63, 66, 69],
        'U09': [3, 4, 7, 8, 12, 14, 21, 26, 40, 45, 47],
        'U10': [1, 2, 3, 27, 28, 29, 31, 35, 37, 38, 46, 52, 56, 57, 59, 63, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75],
        'R05': [2, 3, 4, 5, 8, 11, 13, 14, 17, 27, 32, 35],
        'MC09': [1, 2, 3, 7, 14],
        'S28': [1, 2],
        'S29': list(range(1, 18)),
    }
    ids = {f'{prefix}_{n:03d}' for prefix, numbers in keep.items() for n in numbers}
    ROWS[:] = [(sheet, row) for sheet, row in ROWS if row[0] in ids]
    for cid in list(SPECS):
        if cid not in ids and cid not in ('S01_005', 'S24_017'):del SPECS[cid]
    rows = {row[0]: row for _, row in ROWS}
    rows['dept_440_001'][1] = '分页查询组织架构 | 查询根组织，提取名称和departId'
    rows['dept_440_001'][6] = {'v440_root_name': '$.data.records[0].departName', 'v440_root_id': '$.data.records[0].departId'}
    rows['dept_440_066'][1] = '初始化或更新顶级组织的名称和编码 | 保留根组织名称，设置code为1'
    rows['dept_440_066'][5] = {'departName': var('root_name'), 'code': '1'}
    rows['dept_440_066'][6] = {'v440_root_code': '1'}
    SPECS['dept_440_066'].pop('blocked', None)
    SPECS['dept_440_066']['depends'] = ['dept_440_001']
    SPECS['dept_440_066']['basis'] = '用户确认先初始化根编码1，并用于后续parentCode；保留现有根组织名称和ID'
    SPECS['dept_440_066']['after'] = [{'method': 'POST', 'path': '/api/v1/department/list', 'data': {'departId': var('root_id')}, 'paginate': True,
        'assert': {**SUCCESS, '$.data.records': {'op': 'includes', 'match': {'$.departId': var('root_id'), '$.departName': var('root_name'), '$.code': '1'}}}}]
    SPECS['dept_440_002']['depends'] = ['dept_440_066']
    rows['dept_440_002'][1] = '创建第三方部门 | 正确传参，创建父部门'
    rows['dept_440_003'][1] = '分页查询组织架构 | 按code精确筛选，仅返回目标部门并提取departId'
    SPECS['dept_440_003']['basis'] = '用户确认服务端code筛选必须生效；直接校验完整返回集合，不使用本地筛选掩盖服务端问题'
    SPECS['dept_440_003'].pop('find', None)
    rows['dept_440_003'][7].update({'$.data.total': 1, '$.data.records': {
        'op': 'all', 'nonempty': True, 'rules': {'$.code': var('parent_code'),
            '$.departName': var('parent_name'), '$.parentCode': var('root_code'), '$.departId': TYPE('integer')}}})
    rows['dept_440_006'][1] = '创建第三方部门 | 正确传参，创建待修改的部门'
    rows['dept_440_007'][1] = '分页查询组织架构 | 查询目标部门，提取同条code和departId'
    rows['dept_440_008'][1] = '查询第三方部门 ID | 传入提取的code，返回对应departId'
    for cid, spec in SPECS.items():
        if cid.startswith('dept_440_') and cid not in ('dept_440_001', 'dept_440_066', 'dept_440_069'):
            spec['depends'] = ['dept_440_003' if dep == 'dept_440_005' else dep for dep in spec['depends']]
            spec['depends'] = list(dict.fromkeys(spec['depends']))
    rows['dept_440_006'][5]['parentCode'] = var('root_code')
    rows['dept_440_009'][5]['body']['parentCode'] = var('parent_code')
    rows['dept_440_010'][7]['$.data.records[0].parentCode'] = var('parent_code')
    rows['dept_440_009'][1] = '修改第三方部门 | 修改部门名称和父部门，修改成功'
    rows['dept_440_069'][1] = '初始化或更新顶级组织的名称和编码 | 修改根组织后恢复原名称和编码'
    rows['dept_440_069'][5] = {'departName': '自动化根组织' + var('run'), 'code': 'root' + var('run')}
    for cid in ('dept_440_014', 'dept_440_019'):
        for probe in SPECS[cid].get('before', []):
            probe['paginate'] = True
            probe['assert']['$.data.records'] = {'op': 'excludes', 'match': {'$.code': rows[cid][5]['code']}}
    for cid, code, msg in [('dept_440_015', '9003', '非法的数据格式，参数没有经过校验'),
                           ('dept_440_020', '9003', '非法的数据格式，参数没有经过校验'),
                           ('dept_440_021', '9003', '非法的数据格式，参数没有经过校验'),
                           ('dept_440_026', '9003', '非法的数据格式，参数没有经过校验'),
                           ('dept_440_036', '3007', '部门编码已存在'),
                           ('dept_440_037', '3009', 'parent department code does not exist')]:
        rows[cid][7] = {'$.code': code, '$.msg': msg}
        SPECS[cid].pop('pending', None)
        SPECS[cid]['basis'] = '部门约束及6.170首次有效父编码链路实测错误码'

    rows['U09_003'][5] = user_data(var('stream1_name'), 3)
    SPECS['U09_003']['seed'] = {'v440_stream1_name': 'streams' + var('run')}
    SPECS['U09_003']['after'] = [user_probe(var('stream1_name'), {'$.privateData.streams': {'op': 'set_equals', 'value': streams(3)}, '$.publicData.userType': 1})]
    rows['U09_003'][1] = '新增用户信息 | 添加3个RTSP地址，查询返回全部流信息'
    SPECS['U09_004']['depends'] = ['U09_003']
    rows['U09_004'][5]['privateData']['streams'] = streams(2)
    rows['U09_004'][1] = '修改用户信息 | 3个RTSP地址修改为2个，查询无旧数据残留'
    SPECS['U09_004']['after'] = [user_probe(var('stream1_name'), {'$.privateData.streams': {'op': 'set_equals', 'value': streams(2)}, '$.publicData.userType': 1})]
    SPECS['U09_007']['depends'] = ['U09_004']
    rows['U09_007'][1] = '修改用户信息 | 2个RTSP地址修改为1个，查询无旧数据残留'
    SPECS['S01_005']['depends'] = ['U09_003', 'S28_001', 'S28_002']
    SPECS['S01_005']['request']['roomUserStr'] = var('stream1_name') + ',2'
    SPECS['S01_005']['after'] = [auth_probe(var('stream1_name'), var('room_id'))]

    rows['U10_001'][1] = '批量注册用户并授权会议室 | 注册1个用户并授权为参会人'
    rows['U10_002'][1] = '批量注册用户并授权会议室 | 注册多个用户，分别授权参会人和管理员'
    rows['U10_002'][5]['users'][0]['meetingRole'] = 2
    rows['U10_002'][5]['users'][0]['publicData'] = {'userType': 1}
    rows['U10_002'][5]['users'][1]['publicData'] = {'userType': 4}
    SPECS['U10_002']['after'][2]['assert']['$.data.records']['rules']['$.publicData.userType'] = 4
    rows['U10_003'][1] = '批量注册用户并授权会议室 | 不传roomId，只注册用户'
    rows['U10_052'][1] = '批量注册用户并授权会议室 | 不传roomId，使用MD5密码注册用户'
    rows['U10_052'][5]['users'][0].pop('meetingRole', None)
    SPECS['U10_052']['basis'] = '用户确认：不传roomId，仅验证MD5密码格式注册及用户创建，不包含会议室授权'
    rows['U10_063'][1] = '批量注册用户并授权会议室 | 包含非法用户状态，整批拒绝'
    rows['U10_063'][7] = {'$.code': '9003', '$.msg': '非法的数据格式，参数没有经过校验', '$.data[0].field': 'users[1].userStatus'}
    SPECS['U10_063'].pop('pending', None)
    SPECS['U10_063']['basis'] = '用户确认：批次存在非法userStatus时参数校验整批拒绝，两名用户均不创建'
    SPECS['U10_063']['after'] = [user_probe(user['userName'], absent=True) for user in rows['U10_063'][5]['users']]
    rows['U10_059'][5]['roomId'] = 2147483000
    SPECS['U10_059']['before'] = [{'method': 'POST', 'path': '/api/v1/room/roomList', 'data': {'roomId': 2147483000}, 'assert': {**SUCCESS, '$.data.records': []}}]
    rows['U10_059'][1] = '批量注册用户并授权会议室 | 会议室不存在，返回失败且用户未创建'
    rows['U10_059'][7] = {'$.code': '1021', '$.msg': '会议室不存在', '$.data': None}
    SPECS['U10_059'].pop('pending', None)
    SPECS['U10_059']['basis'] = '用户数据库结果、用户查询及原Allure后置查询共同确认：1021/会议室不存在，用户未保留；insert result不等于事务已提交'
    SPECS['U10_059']['after'] = [user_probe(user['userName'], absent=True) for user in rows['U10_059'][5]['users']]

    SPECS['R05_002']['depends'] = ['R04_003']
    rows['R05_002'][1] = '根据录制与纪要ID查询录制列表 | 不传筛选参数，查询全部并核对新增返回字段'
    for cid, status in [('R05_003', 1), ('R05_004', 2), ('R05_005', 6)]:
        rows[cid][5] = {'status': status, 'pageNumber': 1, 'pageSize': 10}
        rows[cid][1] = '根据录制与纪要ID查询录制列表 | ' + {1: 'status为1，查询排队中的录制', 2: 'status为2，查询编码中的录制', 6: 'status为6，查询编码完成的录制'}[status]
        rows[cid][7] = {**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': True, 'rules': {'$.status': status}}}
        SPECS[cid]['design'] = '等价类划分'
        if status in (1, 2):
            rows[cid][7] = copy.deepcopy(SUCCESS)
            rows[cid][1] += '，断言请求成功'
            SPECS[cid].pop('record_filter', None)
            SPECS[cid]['http_status'] = 200
            SPECS[cid]['basis'] = '用户确认：排队/编码中只断言HTTP200和业务code成功，不要求非空样本'
    for cid, scope in [('R05_008', 1), ('R05_011', 2)]:
        rows[cid][5] = {'recordScope': scope, 'status': 6, 'pageNumber': 1, 'pageSize': 10}
        rows[cid][1] = '根据录制与纪要ID查询录制列表 | ' + ('全局' if scope == 1 else '单用户') + '录制与已完成状态组合查询'
        rows[cid][7].pop('$.data.size', None)
        SPECS[cid]['design'] = '组合场景法'
    for cid, row in rows.items():
        row[1] = row[1].replace('streams对象', 'streams传对象，格式错误').replace('streams四路', 'streams传4路，超过上限')
        row[1] = row[1].replace('name数字', 'name传数字，类型错误').replace('addr数字', 'addr传数字，类型错误')
        row[1] = row[1].replace('userStatusnull', 'userStatus为null').replace('usersnull', 'users为null')
    close_scenarios = {
        'MC09_007': ('会议室已开启，不传clearAuthUsers，关闭会议且保留授权用户', {}, True, False),
    }
    for cid, (title, param, opened, cleared) in close_scenarios.items():
        row = rows[cid]
        row[1] = '会中控制CLOSE | ' + title
        row[3] = '/api/v1/control/' + var('control_room_id')
        row[5] = {'operate': 'CLOSE', 'param': param}
        row[7] = {'$.code': '0', '$.msg': 'SUCCESS', '$.data.result': 0}
        row[9] = '否'
        spec = SPECS[cid]
        spec.pop('blocked', None)
        spec.pop('pending', None)
        spec.update(manual=True, basis='4.40变更：CLOSE移除clearAuthUsers参数，关闭会议保留授权集合',
                    endpoint='POST ' + row[3],
                    precondition=('会议室已开启' if opened else '会议室未开启') + '，已记录现有授权用户',
                    business_expected='授权用户清空' if cleared else '授权用户与操作前一致')
    for cid in RETIRED_CASES:
        SPECS.pop(cid, None)
    remove_scenarios = {
        'MC09_002': ('会议室已开启，不传removeRoomAuth，请出参会人且保留会议权限', {}, False),
        'MC09_003': ('会议室已开启，removeRoomAuth为false，请出参会人且保留会议权限', {'removeRoomAuth': False}, False),
        'MC09_001': ('会议室已开启，removeRoomAuth为true，请出参会人并解除会议权限', {'removeRoomAuth': True}, True),
        'MC09_014': ('会议室不存在，removeRoomAuth为true，不解除用户会议权限', {'removeRoomAuth': True}, False),
    }
    for cid, (title, params, revoked) in remove_scenarios.items():
        row = rows[cid]
        row[1] = '会中控制USER_REMOVE | ' + title
        row[5] = {'operate': 'USER_REMOVE', 'param': {'userId': var('control_user_id'), **params}}
        row[7] = {'$.code': '4014', '$.msg': 'room is not open', '$.data': None} if cid == 'MC09_014' else {'$.code': '0', '$.msg': 'SUCCESS', '$.data.result': 0}
        row[9] = '否'
        spec = SPECS[cid]
        for flag in ('pending', 'blocked', 'control_guard'):
            spec.pop(flag, None)
        spec.update(manual=True, basis='用户确认removeRoomAuth业务规则；第4条按6.170实际4014响应精确断言',
                    endpoint='POST ' + row[3],
                    precondition='确认2147483000不存在，记录目标用户现有会议权限' if cid == 'MC09_014' else '会议已开启，参会人已授权且在线；每条独立准备入会状态',
                    business_expected='参会人离会且当前会议权限解除；其他会议与对照用户权限保留' if revoked else '用户原有会议权限保留' if cid == 'MC09_014' else '参会人离会且当前会议权限保留')
        if cid in ('MC09_002', 'MC09_003'):
            spec['before'] = copy.deepcopy(SPECS['MC09_001']['before'])
            spec['after'] = copy.deepcopy(SPECS['MC09_001']['after'])
            spec['after'][1] = auth_probe(var('control_user_name'), var('control_room_id'))
        if cid == 'MC09_014':
            spec['before'] = [{'method': 'POST', 'path': '/api/v1/room/roomList', 'data': {'roomId': 2147483000}, 'assert': {**SUCCESS, '$.data.records': []}}]
    rows['U09_014'][1] = '新增用户信息 | streams传4路，返回数据格式错误'
    SPECS['U09_014']['basis'] = '仅校验此4路请求实际返回的1027数据格式错误；数量边界及未创建用户由U09_047验证'
    assert len(ROWS) == 93
    for cid in ('U09_021', 'U09_026', 'U09_040', 'U09_045'):
        rows[cid][1] = rows[cid][1].replace('传数字，类型错误', '传数字，正常处理')
        rows[cid][7] = {'$.code': '0', '$.msg': 'SUCCESS'}
        SPECS[cid].pop('pending', None)
        SPECS[cid]['basis'] = '用户确认：streams的name/addr数字值允许正常处理，精确断言0/SUCCESS；不推断响应值一定转为字符串'
    for cid in ('U10_027', 'U10_028', 'U10_029'):
        rows[cid][7] = {'$.code': '9003', '$.msg': '非法的数据格式，参数没有经过校验', '$.data[0].field': 'users[0].userStatus'}
        SPECS[cid].pop('pending', None)
        SPECS[cid]['basis'] = '用户确认服务器已修复userStatus校验，按6.170实际响应精确断言'
    rows['U10_046'][1] = '批量注册用户并授权会议室 | meetingRole=4，按实际结果创建成功'
    rows['U10_046'][7] = {'$.code': '0', '$.msg': 'SUCCESS'}
    SPECS['U10_046'].pop('pending', None)
    SPECS['U10_046']['basis'] = '用户确认按6.170实际响应精确断言0/SUCCESS；当前接口接受meetingRole=4'
    rows['R05_027'][7] = {'$.code': '9003', '$.msg': '非法的数据格式，参数没有经过校验'}
    SPECS['R05_027'].pop('pending', None)
    SPECS['R05_027']['basis'] = 'status整数类型约束及6.170实测参数转换错误'
    rows['R05_017'][1] = '根据录制与纪要ID查询录制列表 | recordScope传3，超出取值范围，查询失败'
    rows['R05_017'][7] = {'$.code': '9003', '$.msg': '非法的数据格式，参数没有经过校验',
                         '$.data': [{'field': 'recordScope', 'message': '必须为指定值:[0, 1, 2]'}]}
    SPECS['R05_017'].pop('pending', None)
    SPECS['R05_017']['basis'] = '用户要求按2026-10-12实际结果断言9003及完整错误明细；recordScope仅允许0/1/2'
    SPECS['R05_017']['assertions'] = copy.deepcopy(rows['R05_017'][7])


def strengthen_assertions(workbook):
    """Check business fields in the same case; keep manually accepted exceptions."""
    rows = {row[0]: row for _, row in ROWS}
    # Server-filter tests must validate the original response, not a local subset.
    for cid, code in [('dept_440_007', var('leaf_code')), ('dept_440_010', var('query_code'))]:
        SPECS[cid].pop('find', None)
        rows[cid][7].update({'$.data.total': 1, '$.data.records': {'op': 'all', 'nonempty': True, 'rules': {'$.code': code}}})
        SPECS[cid]['basis'] = '服务端code精确筛选；完整响应全部记录必须匹配，不先本地过滤'
    rows['dept_440_007'][1] = '分页查询组织架构 | 按code精确筛选目标部门，提取code和departId'
    rows['dept_440_010'][1] = '分页查询组织架构 | 按code精确查询修改后的部门，核对名称和父级'
    rows['dept_440_063'][7].update({'$.data.total': 0, '$.data.records': []})
    for cid in ('U09_012', 'U09_014'):
        rows[cid][7]['$.data'] = None
        SPECS[cid]['after'] = [user_probe(rows[cid][5]['userName'], absent=True)]
    for cid in ('dept_440_015', 'dept_440_020', 'dept_440_021', 'dept_440_037'):
        code = rows[cid][5]['code']
        SPECS[cid]['after'] = [{'method': 'POST', 'path': '/api/v1/department/list', 'data': {}, 'paginate': True,
            'assert': {**SUCCESS, '$.data.records': {'op': 'excludes', 'match': {'$.code': code}}}}]
    # No roomId means no authorization anywhere, not merely no authorization to our room.
    for probe in SPECS['U10_003']['after']:
        if probe['path'].startswith('/api/v1/room/roomList/'):
            probe['assert']['$.data'] = []
    def dept_probe(code, fields):
        return {'method': 'POST', 'path': '/api/v1/department/list', 'data': {'code': code}, 'paginate': True,
                'assert': {**SUCCESS, '$.data.records': {'op': 'includes', 'match': {'$.code': code, **fields}}}}
    for cid in ('dept_440_002', 'dept_440_006'):
        body = rows[cid][5]
        SPECS[cid]['after'] = [dept_probe(body['code'], {'$.departName': body['departName'], '$.parentCode': body['parentCode']})]
    for cid, code in [('dept_440_003', var('parent_code')), ('dept_440_007', var('leaf_code'))]:
        rows[cid][7].update({'$.data.records[0].code': code, '$.data.records[0].departId': TYPE('integer'), '$.data.records[0].departName': 'not_null'})
    rows['dept_440_001'][7].update({'$.data.records[0].parentDepartId': 0, '$.data.records[0].departId': TYPE('integer'), '$.data.records[0].departName': 'not_null'})
    rows['dept_440_009'][7]['$.data'] = None
    SPECS['dept_440_009']['after'] = [dept_probe(var('query_code'), {'$.departName': '440修改后', '$.parentCode': var('parent_code'), '$.parentDepartId': var('parent_id'), '$.departId': var('query_depart_id')})]
    rows['dept_440_010'][7].update({'$.data.records[0].code': var('query_code'), '$.data.records[0].parentDepartId': var('parent_id')})
    SPECS['dept_440_062']['after'] = [{'method': 'POST', 'path': '/api/v1/department/list', 'data': {}, 'paginate': True,
        'assert': {**SUCCESS, '$.data.records': {'op': 'excludes', 'match': {'$.code': var('query_code')}}}}]
    for cid, field in [('dept_440_015', 'departName'), ('dept_440_020', 'code'), ('dept_440_021', 'departName'), ('dept_440_026', 'code')]:
        rows[cid][7]['$.data'] = TYPE('array')
        rows[cid][7]['$.data[0].field'] = field
    for cid in ('S28_001', 'S28_002'):
        body = rows[cid][5]
        rows[cid][7].update({'$.data.roomId': TYPE('integer'), '$.data.roomName': body['roomName'], '$.data.verifyMode': body['verifyMode']})
    for cid in ('U09_003', 'U09_004', 'U09_007', 'U09_008', 'U09_021', 'U09_026', 'U09_040', 'U09_045'):
        body = rows[cid][5]
        rows[cid][7]['$.data.userName'] = body['userName']
        if rows[cid][3].endswith('/add'):
            rows[cid][7]['$.data.userId'] = TYPE('integer')
        if 'privateData' in body:
            rows[cid][7]['$.data.privateData.streams'] = {'op': 'set_equals', 'value': body['privateData']['streams']}
        if cid in ('U09_021', 'U09_026', 'U09_040', 'U09_045'):
            SPECS[cid]['after'] = [user_probe(body['userName'], {'$.privateData.streams': {'op': 'set_equals', 'value': body['privateData']['streams']}})]
    for cid in ('U10_046', 'U10_052', 'U10_056'):
        user = rows[cid][5]['users'][0]
        checks = {'$.userId': TYPE('integer'), '$.userName': user['userName'], '$.displayName': user.get('nickName', user['userName'])}
        SPECS[cid]['after'] = [user_probe(user['userName'], checks)]
        if 'roomId' in rows[cid][5]:
            SPECS[cid]['after'].append(auth_probe(user['userName'], rows[cid][5]['roomId']))
        if cid == 'U10_052':
            checks['$.password'] = user['password'].upper()
            SPECS[cid]['after'] = [user_probe(user['userName'], checks),
                {'method': 'GET', 'path': '/api/v1/room/roomList/' + user['userName'], 'data': {}, 'assert': {**SUCCESS, '$.data': []}}]
            SPECS[cid]['verification_limit'] = '验证MD5格式请求被接受及用户创建；没有以该密码登录，不代表密码认证正确'
    SPECS['U10_001']['verification_limit'] = '验证注册、默认字段、多流和授权存在；授权查询不返回角色，尚未证明角色2实际生效'
    SPECS['U10_002']['verification_limit'] = '逐用户校验注册、多流、用户类型、授权；尚无角色字段或终端权限探针证明2/3角色区别'
    SPECS['U10_046']['verification_limit'] = '按用户确认接受4；验证用户创建与授权存在，不推断实际角色'
    for cid in ('U10_027', 'U10_028', 'U10_029', 'U10_031', 'U10_035', 'U10_037', 'U10_038', 'U10_059', 'U10_063'):
        body = rows[cid][5]
        if isinstance(body.get('users'), list):
            SPECS[cid]['after'] = [user_probe(u['userName'], absent=True) for u in body['users'] if isinstance(u, dict) and u.get('userName')]
    for cid in ('U10_027', 'U10_028', 'U10_029'):
        rows[cid][7]['$.data[0].message'] = '不能为null'
    for cid in ('R05_005', 'R05_008', 'R05_011', 'R05_013', 'R05_014'):
        SPECS[cid]['page_contract'] = True
        query = rows[cid][5]
        rules = {'$.recordId': TYPE('string'), '$.fileId': TYPE('string'), '$.duration': TYPE('integer')}
        if query.get('recordScope'):rules['$.recordScope'] = query['recordScope']
        if query.get('recordScope') == 1:rules['$.userId'] = 0
        if query.get('recordScope') == 2:rules['$.userId'] = {'op': 'gt', 'value': 0}
        if query.get('status'):rules['$.status'] = query['status']
        rows[cid][7]['$.data.records'] = {'op': 'all', 'nonempty': True, 'rules': rules}
    rows['R05_027'][7].update({'$.data': TYPE('array'), '$.data[0].field': 'status'})
    for cid in ('R05_032', 'R05_035'):
        rows[cid][7]['$.data'] = None
    # The user explicitly requested only HTTP/business success for transient states.
    for cid in ('R05_003', 'R05_004'):
        SPECS[cid]['verification_limit'] = '用户指定只验证HTTP200和业务成功，不要求排队/编码中非空样本，不声称完整过滤覆盖'
    old = {r[0]: r for sheet in workbook for r in sheet.iter_rows(min_row=2, values_only=True) if r[0]}
    SPECS['R04_003']['assertions'] = {**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': True,
        'rules': {'$.creatorUserId': '${control_authorized_user_1}', '$.roomId': TYPE('integer'), '$.groupId': 'not_null', '$.durationSeconds': TYPE('integer')}}}
    for cid in ('R04_011', 'R04_012', 'R04_013', 'R04_014', 'R04_014_01', 'R04_015'):
        query = json.loads(old[cid][5])
        item = {'$.roomId': query['roomId'], '$.type': query.get('type', 3), '$.groupId': 'not_null', '$.durationSeconds': TYPE('integer')}
        if 'beginTime' in query:item['$.startTime'] = {'op': 'time_range', 'begin': query['beginTime'], 'end': query['endTime']}
        SPECS[cid]['assertions'] = {**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': True, 'rules': item}}
        SPECS[cid]['page_contract'] = True
    for cid in ('U08_002', 'U08_003'):
        if cid == 'U08_002':
            SPECS[cid]['after'][0]['assert']['$.data.records']['rules']['$.publicData.userType'] = 1
        else:SPECS[cid]['assertions']['$.data.records']['rules']['$.publicData.userType'] = 1
    for cid in ('U08_014', 'U08_015'):
        SPECS[cid]['assertions']['$.data'] = None
        SPECS[cid]['after'] = [user_probe(SPECS[cid]['request']['userName'], absent=True)]
    for cid in ('U06_004', 'U06_005'):
        SPECS[cid]['assertions']['$.data'] = None
        SPECS[cid]['snapshots'] = [{'method': 'POST', 'path': '/api/v1/user/list', 'data': {'searchKey': var('legacy_user'), 'searchType': '1'},
            'extract': {'v440_unchanged_private': '$.data.records[0].privateData', 'v440_unchanged_public': '$.data.records[0].publicData'}}]
        SPECS[cid]['after'] = [user_probe(var('legacy_user'), {'$.privateData': {'op': 'equals', 'value': var('unchanged_private')}, '$.publicData': {'op': 'equals', 'value': var('unchanged_public')}})]
    SPECS['S01_005']['verification_limit'] = '本套件复用原行仅验证授权，不代表标题前缀中25个录制用户配置已复测'


RECORD_LIST_IDS = ['R05_002', 'R05_003', 'R05_004', 'R05_005', 'R05_008', 'R05_011',
                   'R05_013', 'R05_014'] + [f'R05_{n:03d}' for n in range(41, 50)]


def optimize_record_list():
    """Apply the 2026-11-05 records contract after historical compaction."""
    rows = {row[0]: row for _, row in ROWS}
    transient = {'R05_003': 3, 'R05_004': 4}
    sources = {'R05_011': 2, 'R05_014': 2}
    for cid in RECORD_LIST_IDS[:8]:
        row, spec = rows[cid], SPECS[cid]
        query = row[5]
        query.update(pageNumber=1, pageSize=100 if cid == 'R05_002' else query.get('pageSize', 10))
        if cid in transient:
            query['status'] = transient[cid]
            row[1] = '根据录制与纪要ID查询录制列表 | status为' + str(transient[cid]) + ('，查询排队中' if transient[cid] == 3 else '，查询编码中')
        rules = {f'$.{key}': query[key] for key in ('recordScope', 'status') if key in query}
        if query.get('recordScope') == 1:
            rules['$.userId'] = 0
        elif query.get('recordScope') == 2:
            rules['$.userId'] = {'op': 'gt', 'value': 0}
        row[7] = {**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': cid not in transient, 'rules': rules}}
        row[6] = {}
        for key in ('record_baseline', 'paginate', 'need_records', 'extract', 'assertions', 'extra_extract', 'pending', 'blocked'):
            spec.pop(key, None)
        spec.update(depends=[], request=copy.deepcopy(query), record_source=sources.get(cid, 1),
                    record_contract=True, page_contract=True, http_status=200,
                    record_filter=cid not in transient, source='用户提供2026-11-05版录制列表接口文档',
                    basis='4.40新协议：playUrl下载、videoPlayUrl播放；移除downloadUrl；状态3/4/6')
        if cid in transient:
            spec.update(record_transient=True, verification_limit='允许空列表；无样本时仅证明查询成功，不证明真实瞬态任务过滤')
    rows['R05_002'][1] = '根据录制与纪要ID查询录制列表 | 查询全部，校验下载播放字段及旧字段移除'
    path = '/api/v1/room/record-summaries/' + var('record_group') + '/records'
    COUNTERS['R05'] = 40
    additions = [
        ('全局录制下载地址可访问', 1, ['playUrl'], False, False),
        ('全局录制播放地址可访问', 1, ['videoPlayUrl'], False, False),
        ('单用户录制下载和播放地址可访问', 2, ['playUrl', 'videoPlayUrl'], False, False),
        ('下载地址同时返回IPv4和IPv6，当前环境不适用', 1, ['playUrl'], True, False),
        ('播放地址同时返回IPv4和IPv6，当前环境不适用', 1, ['videoPlayUrl'], True, False),
        ('多页查询新字段一致且记录无遗漏重复', 1, [], False, True),
    ]
    for title, scope, fields, dual, pagination in additions:
        query = {'pageNumber': 1, 'pageSize': 1 if pagination else 10}
        if not pagination:
            query.update(status=6, recordScope=scope)
        cid = add('R05', '根据录制与纪要ID查询录制列表 | ' + title, 'GET', path, query,
                  assertions={**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': True,
                              'rules': {f'$.{k}': query[k] for k in ('status', 'recordScope') if k in query}}},
                  record_source=scope, record_contract=True, page_contract=True, http_status=200,
                  record_link_fields=fields, record_dual_stack=dual, record_pagination=pagination,
                  basis='2026-11-05协议及用户确认：固定会议室样本、小流量访问、不构建瞬态任务',
                  source='用户提供2026-11-05版录制列表接口文档', design='场景法/响应契约/小流量访问')
        if dual:
            ROWS[-1][1][9] = '否'
            SPECS[cid].update(environment_not_applicable='当前环境未部署IPv6；默认不运行，不计为已覆盖')
            SPECS[cid].update(manual=True, precondition='已部署IPv6且有真实IPv4/IPv6双栈媒体地址',
                              business_expected='两个地址格式正确且分别可小流量访问')
    for title, scope, consistency in [('已完成全局录制返回非空MD5', 1, False),
                                      ('已完成单用户录制返回非空MD5', 2, False),
                                      ('同一文件跨筛选分页查询MD5一致', 1, True)]:
        add('R05', '根据录制与纪要ID查询录制列表 | ' + title, 'GET', path,
            {'pageNumber': 1, 'pageSize': 100, 'status': 6, 'recordScope': scope},
            assertions={**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': True,
                'rules': {'$.status': 6, '$.recordScope': scope, '$.md5': 'regex:[a-fA-F0-9]{32}'}}},
            record_source=scope, record_contract=True, page_contract=True, http_status=200,
            record_filter=True, record_md5_consistency=consistency,
            basis='用户批准：已完成文件MD5非空；只检查字段和跨查询一致性，不下载整文件')


DEPARTMENT_CHANGE_IDS = ['dept_440_' + f'{n:03d}' for n in
    (1, 2, 3, 6, 7, 8, 9, 10, 14, 19, 15, 20, 21, 26, 36, 37, 71, 72, 73, 74, 75, 76, 77, 78, 70, 79)]
CHANGE_IDS = ['R05_047', 'R05_048', 'R05_049'] + DEPARTMENT_CHANGE_IDS


def merge_revision_coverage():
    from tools.build_api_coverage_cases import build as coverage_build
    additions, specs = coverage_build()
    by_id = {row[0]:(name,row) for name,row in ROWS}
    for name,row in additions:
        if row[0] not in by_id:ROWS.append((name,row));by_id[row[0]]=(name,row)
    SPECS.update(specs)
    file=ROOT/'data/api_revision_overrides.json'
    if file.exists():
        approved=json.loads(file.read_text(encoding='utf-8'))
        SPECS.update(approved['cases'])
        for p in approved['patches']:
            if p['id'] in by_id:by_id[p['id']][1][ord(p['column'])-65]=copy.deepcopy(p['value'])
    RETIRED_CASES['dept_440_066']='取消强制把根编码改为1'


def optimize_departments():
    rows = {row[0]: row for _, row in ROWS}
    actions = {1: 'root_read', 2: 'create', 3: 'query', 6: 'create', 7: 'query', 8: 'get_id',
               9: 'edit_combined', 10: 'query', 14: 'create', 19: 'create'}
    for n in (15, 20, 21, 26, 36, 37):
        actions[n] = 'create_reject'
    for n, action in actions.items():
        cid = f'dept_440_{n:03d}'
        SPECS[cid].update(department_action=action, http_status=200,
            source='用户提供2026-11-05版创建/修改第三方部门文档')
        SPECS[cid].pop('assertions', None)
    SPECS['dept_440_002']['depends'] = ['dept_440_001']
    SPECS['dept_440_001'].update(initialize_missing_root_code=True,
        basis='查询实际根部门；已有编码直接复用，缺失时按4.40.1通过PUT /departments/third?code=编码且不传parentCode初始化并反查ID、名称及完整层级；无需手工修改数据库')
    for n, output in [(2, 'v440_parent_id'), (6, 'v440_query_depart_id'),
                      (14, 'v440_dept_name128_id'), (19, 'v440_dept_code32_id')]:
        row = rows[f'dept_440_{n:03d}']
        row[7] = {'$.code': '0', '$.msg': 'regex:(?i:success)', '$.data': {'op': 'gt', 'value': 0}}
        row[6] = {output: '$.data'}
        SPECS[row[0]]['basis'] = '创建响应data为正整数departId，反查code/ID/名称/父部门，无重复部门'
    rows['dept_440_001'][6]['v440_root_code'] = '$.data.records[0].code'
    path = '/api/v1/departments/third'
    COUNTERS['dept_440'] = 69
    entries = [
        ('根部门名称128位，不传parentCode并恢复', {'code': var('root_code')}, {'departName': '根' * 128}, 'root_rename'),
        ('非根部门仅修改名称为1位，传原parentCode且父组织不变', {'code': var('dept_tree_c_code')},
         {'departName': '改', 'parentCode': var('dept_tree_a_code')}, 'tree_edit'),
        ('非根部门仅修改父组织，名称和子部门关系不变', {'code': var('dept_tree_c_code')}, {'parentCode': var('dept_tree_b_code')}, 'tree_edit'),
        ('拒绝将部门挂到自身下', {'code': var('dept_tree_c_code')}, {'parentCode': var('dept_tree_c_code')}, 'tree_reject'),
        ('拒绝将部门挂到自身后代下', {'code': var('dept_tree_c_code')}, {'parentCode': var('dept_tree_d_code')}, 'tree_reject'),
        ('拒绝父组织编码不存在', {'code': var('dept_tree_c_code')}, {'parentCode': 'missing' + var('run')}, 'tree_reject'),
        ('拒绝修改名称为129位', {'code': var('dept_tree_c_code')},
         {'departName': '测' * 129, 'parentCode': var('dept_tree_a_code')}, 'tree_reject'),
        ('拒绝Query缺少code，组织数据不变', {},
         {'departName': '不可生效', 'parentCode': var('dept_tree_a_code')}, 'tree_reject'),
        ('拒绝Query的code不存在，不创建部门', {'code': 'missing' + var('run')},
         {'departName': '不可创建', 'parentCode': var('dept_tree_a_code')}, 'tree_reject'),
    ]
    for title, query, body, action in entries:
        add('dept_440', '修改第三方部门 | ' + title, 'PUT', path, request(query, body),
            assertions={'$.code': {'op': 'rejected'}} if action == 'tree_reject' else
                       {'$.code': '0', '$.msg': 'regex:(?i:success)', '$.data': None},
            deps=['dept_440_001'], department_action=action, http_status=200,
            basis='根/非根更新新协议，完整快照反查，使用同接口finally恢复', design='场景法/状态不变/组织树约束')
        if COUNTERS['dept_440'] == 71:
            SPECS['dept_440_071']['department_rename_only'] = True
        if COUNTERS['dept_440'] in (71, 76, 77, 78):
            SPECS[f"dept_440_{COUNTERS['dept_440']:03d}"]['basis'] = '用户澄清：非根修改必须传parentCode；仅改名传原父编码，异常用例隔离单一错误字段'
    cid = add('dept_440', '创建第三方部门 | 未初始化独立环境创建根部门并返回departId', 'POST', path,
        {'departName': '独立环境根部门', 'code': 'root' + var('run')},
        assertions={'$.code': '0', '$.msg': 'regex:(?i:success)', '$.data': {'op': 'gt', 'value': 0}},
        department_action='root_create', manual=True,
        precondition='未初始化且部门列表为空的独立环境；不得删除共享根部门构造前置',
        business_expected='创建唯一根部门，响应data为正整数且与查询departId一致')
    ROWS[-1][1][9] = '否'
    baseline_file = ROOT / 'data/ces440_error_baselines.json'
    baselines = json.loads(baseline_file.read_text(encoding='utf-8')) if baseline_file.exists() else {}
    for _, row in ROWS:
        if (SPECS[row[0]].get('department_action') == 'tree_reject' or row[0] == 'dept_440_021') and row[0] in baselines:
            evidence = baselines[row[0]]
            row[7] = {'$.code': evidence['code'], '$.msg': evidence['msg']}
            if 'data' in evidence:
                row[7]['$.data'] = evidence['data']
            SPECS[row[0]]['basis'] = '组织约束及新环境稳定code/msg，完整组织快照不变，证据见ces440_error_baselines.json'


    merge_revision_coverage()


def emit_three_changes_payload(output_path):
    build()
    compact()
    optimize_record_list()
    optimize_departments()
    chosen = set(CHANGE_IDS)
    selected = [(sheet, row) for sheet, row in ROWS if row[0] in chosen]
    existing = json.loads((ROOT / 'data/ces440_manifest.json').read_text(encoding='utf-8'))
    for cid in CHANGE_IDS:
        existing['cases'][cid] = SPECS[cid]
    (ROOT / 'data/ces440_manifest.json').write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding='utf-8')
    baselines = json.loads((ROOT / 'data/ces440_error_baselines.json').read_text(encoding='utf-8'))
    for _, row in selected:
        if SPECS[row[0]].get('department_action') == 'tree_reject' and row[0] in baselines:
            evidence = baselines[row[0]]
            row[7] = {'$.code': evidence['code'], '$.msg': evidence['msg']}
    Path(output_path).write_text(json.dumps({'rows': selected}, ensure_ascii=False, indent=2), encoding='utf-8')
    matrix_path = ROOT / 'docs/CES-4.40.0-case-matrix.md'
    if matrix_path.exists():
        lines = matrix_path.read_text(encoding='utf-8').splitlines()
        replacement = {}
        for sheet, row in selected:
            spec = SPECS[row[0]]
            state = '默认不运行：未初始化独立环境' if row[0] == 'dept_440_079' else '可执行；必要前置及finally恢复见manifest'
            replacement[row[0]] = '| ' + ' | '.join([row[0], sheet, row[1].replace('|', ' / '),
                spec['endpoint'], spec['design'], spec['basis'], ', '.join(spec['depends']), state]) + ' |'
        found = set()
        for i, line in enumerate(lines):
            cid = line.split(' | ')[1] if line.startswith('| ') else ''
            if cid in replacement:
                lines[i] = replacement[cid]
                found.add(cid)
        lines.extend(replacement[cid] for cid in replacement if cid not in found)
        matrix_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('three changes emitted:', len(selected), 'new cases:', 13)


def emit_record_list_payload(output_path):
    build()
    compact()
    optimize_record_list()
    selected = [(sheet, row) for sheet, row in ROWS if row[0] in RECORD_LIST_IDS]
    existing = json.loads((ROOT / 'data/ces440_manifest.json').read_text(encoding='utf-8'))
    for cid in RECORD_LIST_IDS:
        existing['cases'][cid] = SPECS[cid]
    (ROOT / 'data/ces440_manifest.json').write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding='utf-8')
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({'rows': selected}, ensure_ascii=False, indent=2), encoding='utf-8')
    matrix_path = ROOT / 'docs/CES-4.40.0-case-matrix.md'
    if matrix_path.exists():
        lines = matrix_path.read_text(encoding='utf-8').splitlines()
        updated = set()
        for index, line in enumerate(lines):
            for sheet, row in selected:
                if line.startswith('| ' + row[0] + ' |'):
                    spec = SPECS[row[0]]
                    state = spec.get('environment_not_applicable', '可执行；从配置会议室动态提取样本')
                    lines[index] = '| ' + ' | '.join([row[0], sheet, row[1].replace('|', ' / '),
                        spec['endpoint'], spec['design'], spec['basis'], '', state]) + ' |'
                    updated.add(row[0])
        for sheet, row in selected:
            if row[0] not in updated:
                spec = SPECS[row[0]]
                lines.append('| ' + ' | '.join([row[0], sheet, row[1].replace('|', ' / '), spec['endpoint'],
                    spec['design'], spec['basis'], '', spec.get('environment_not_applicable', '可执行；只读查询及小流量访问')]) + ' |')
        matrix_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('record list rows/specs emitted:', len(selected))


def main():
    build()
    compact()
    optimize_record_list()
    optimize_departments()
    baseline_path = ROOT / 'data/ces440_error_baselines.json'
    if baseline_path.exists():
        baselines = json.loads(baseline_path.read_text(encoding='utf-8'))
        for _, row in ROWS:
            if row[0] in baselines and row[7].get('$.code') == {'op': 'rejected'}:
                evidence = baselines[row[0]]
                row[7] = {'$.code': evidence['code'], '$.msg': evidence['msg']}
                SPECS[row[0]].pop('pending', None)
                SPECS[row[0]]['basis'] = '协议拒绝规则 + 6.170实际code/msg（证据见ces440_error_baselines.json）'
    w = openpyxl.load_workbook(BOOK)
    before = {s.title: {str(r[0].value): [(c.value, copy.copy(c._style)) for c in r] for r in s.iter_rows() if r[0].value} for s in w}
    target_ids = {r[0] for _, r in ROWS}
    retired_ids = set(RETIRED_CASES)
    if len(target_ids) != len(ROWS):raise ValueError('duplicate generated ids')
    old_manifest = ROOT / 'data/ces440_manifest.json'
    known = set(json.loads(old_manifest.read_text(encoding='utf-8'))['cases']) if old_manifest.exists() else set()
    removed = set()
    for s in w:
        for rowno in range(s.max_row, 1, -1):
            cid = str(s.cell(rowno, 1).value)
            if cid in known and cid.startswith(('dept_440_', 'U09_', 'U10_', 'R05_', 'MC09_', 'S28_', 'S29_')) and cid not in target_ids and cid not in retired_ids:
                s.delete_rows(rowno)
                removed.add(cid)
    for name, row in ROWS:
        s = w[name]
        existing = [r[0].row for r in s.iter_rows(min_row=2) if r[0].value == row[0]]
        dst = existing[0] if existing else s.max_row + 1
        template = s.max_row if not existing else dst
        for col, value in enumerate(row, 1):
            if isinstance(value, (dict, list)) or value is None:value = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
            s.cell(dst, col).value = value
            if not existing:s.cell(dst, col)._style = copy.copy(s.cell(template, col)._style)
        if not existing:s.row_dimensions[dst].height = s.row_dimensions[template].height
    migrated = []
    for row in w['用户管理'].iter_rows(min_row=2):
        if not str(row[0].value).startswith(('U06_', 'U08_')):
            continue
        data = json.loads(row[5].value or '{}')
        rules = json.loads(row[7].value or '{}')
        private = data.get('privateData') if isinstance(data, dict) else None
        touched = False
        if isinstance(private, dict) and 'stream' in private:
            private['streams'] = [private.pop('stream')]
            row[5].value = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
            touched = True
        updated = {k.replace('.privateData.stream.', '.privateData.streams[0].'): v for k, v in rules.items()}
        if updated != rules:
            row[7].value = json.dumps(updated, ensure_ascii=False, separators=(',', ':'))
            touched = True
        if touched:migrated.append(str(row[0].value))
    # The type=4 case is opt-in and requires a prepared transcription scenario.
    for cid, deps in [('R04_003', []), ('R04_011', ['R04_003']), ('R04_012', ['R04_003']), ('R04_013', ['R04_003']), ('R04_014', ['R04_003']), ('R04_014_01', ['R04_003']), ('R04_015', ['R04_003'])]:
        SPECS[cid] = {"depends": deps, "basis": "既有用例维护，按用户确认支持type=4", "design": "场景法", "source": "用户确认"}
        if cid == 'R04_014_01':
            SPECS[cid].update(
                manual=True,
                basis='用户确认默认不执行；先存在type=2文字转写场景，再确认可查询type=4记录后启用',
                precondition='存在type=2文字转写场景，按会议室查询已确认有type=4记录且关联roomId已准备',
                business_expected='指定会议室返回非空type=4记录；无此场景时保持是否运行为否')
        if cid == 'R04_003':
            SPECS[cid].update(paginate=True, need_records=True, optional_extract=True)
            SPECS[cid]['extra_extract'] = {'v440_record_candidates': '$.data.records'}
            SPECS[cid]['discover_room_types'] = [1, 2, 3, 4]
    # Reuse the existing single-stream and empty-field scenarios rather than
    # keeping duplicate new rows. Overrides only apply in the ces440 suite.
    SPECS['U08_002'] = {'depends': [], 'seed': {'v440_legacy_user': 'legacy' + var('run')},
                       'request': user_data(var('legacy_user'), 1), 'assertions': SUCCESS, 'extract': {},
                       'basis': '复用原单路新增用例', 'design': '场景法',
                       'after': [user_probe(var('legacy_user'), {'$.privateData.streams': {'op': 'set_equals', 'value': streams(1)}})]}
    SPECS['U08_003'] = {'depends': ['U08_002'], 'request': {'searchKey': var('legacy_user'), 'searchType': '1'},
                       'assertions': {**SUCCESS, '$.data.records': {'op': 'all', 'nonempty': True, 'rules': {'$.userName': var('legacy_user'), '$.privateData.streams': {'op': 'set_equals', 'value': streams(1)}}}},
                       'extract': {}, 'basis': '复用原查询用例', 'design': '场景法'}
    for cid, method, field in [('U08_014', 'add', 'name'), ('U08_015', 'add', 'addr'), ('U06_004', 'edit', 'name'), ('U06_005', 'edit', 'addr')]:
        body = user_data((cid.replace('_', '') + var('run')) if method == 'add' else var('legacy_user'))
        body['publicData']['userType'] = 3 if method == 'edit' else 4
        body['privateData']['streams'][0][field] = ''
        SPECS[cid] = {'depends': ['U08_003'] if method == 'edit' else [], 'request': body, 'extract': {},
                      'assertions': {'$.code': '1027', '$.msg': '数据格式错误' if method == 'edit' else 'privateData或者publicData数据格式错误'},
                      'basis': '原用例空值拒绝规则；按6.170新增与修改接口各自实际1027提示精确断言', 'design': '等价类划分'}
    strengthen_assertions(w)
    merge_revision_coverage()
    # Apply strengthened rules after all existing-case metadata is available.
    for sheet_name, row in ROWS:
        sheet = w[sheet_name]
        index = next(r[0].row for r in sheet.iter_rows(min_row=2) if r[0].value == row[0])
        sheet.cell(index, 8).value = json.dumps(row[7], ensure_ascii=False, separators=(',', ':'))
    # Keep historical CLOSE rows for traceability, but never execute them.
    for sheet in w:
        for row in sheet.iter_rows(min_row=2):
            if str(row[0].value) in retired_ids:
                row[9].value = '否'
    # Root changes run after all ordinary interface work, including reused cases.
    root_keys = [cid for cid, spec in SPECS.items() if spec.get('root_update')]
    for cid in root_keys:SPECS[cid] = SPECS.pop(cid)
    backup = ROOT / 'reports/ces440-workbook-before.xlsx'
    if not backup.exists():
        backup.parent.mkdir(exist_ok=True)
        import shutil
        shutil.copy2(BOOK, backup)
    w.save(BOOK)
    check = openpyxl.load_workbook(BOOK)
    assert check.sheetnames == list(before)
    for s in check:
        for r in s.iter_rows():
            cid = str(r[0].value)
            if cid in before[s.title] and cid not in target_ids and cid not in migrated and cid not in retired_ids:
                assert [(c.value, c._style) for c in r] == before[s.title][cid], f'unrelated row changed: {cid}'
    (ROOT / 'data/ces440_manifest.json').write_text(json.dumps({"version": "4.40.0", "cases": SPECS,
                                                                "retired": RETIRED_CASES}, ensure_ascii=False, indent=2), encoding='utf-8')
    matrix = ['# CES 4.40.0 用例追踪矩阵', '', '每条请求、提取和断言见工作簿同ID行；业务前后反查详见 data/ces440_manifest.json 同ID的 before/after。', '', '| 用例ID | sheet | 场景 | 方法及路径 | 设计方法 | 依据 | 依赖 | 状态 |', '|---|---|---|---|---|---|---|---|']
    for sheet, row in ROWS:
        spec = SPECS[row[0]]
        state = ('默认不执行；前置：' + spec['precondition'] + '；人工核对：' + spec['business_expected']) if spec.get('manual') else spec.get('blocked') or spec.get('pending') or '可执行；环境前置运行时检查'
        matrix.append('| ' + ' | '.join([row[0], sheet, row[1].replace('|', ' / '), spec['endpoint'], spec['design'], spec['basis'], ', '.join(spec['depends']), state]) + ' |')
    matrix += ['', '本轮新增U10_069～U10_075：已有用户更新、混合批次、用户更新与授权解耦、部分失败观察及room/authUser整室清权。MC09_008/012/013保留历史记录但默认不执行，CLOSE不再发送clearAuthUsers。', '', '复用：S01_005使用执行清单隔离入参并反查授权；R04_003/011/012/013/014/015原行保留，严格模式下运行。R04_014_01默认不执行。', '', '根组织每次修改均在finally恢复并核对关系；HTTP 500直接失败；新增用户更新和清权场景均执行用户数据及授权集合副作用反查。']
    (ROOT / 'docs/CES-4.40.0-case-matrix.md').write_text('\n'.join(matrix) + '\n', encoding='utf-8')
    print('rows added/updated:',len(ROWS),'removed:',len(removed),'selected:',len(SPECS),'blocked:',sum(bool(s.get('blocked')) for s in SPECS.values()),'pending:',sum(bool(s.get('pending')) for s in SPECS.values()),'legacy multi-stream migrated:',migrated)


def freeze_errors():
    import ast
    build()
    expected = {row[0]: row[7] for _, row in ROWS}
    path = ROOT / 'data/ces440_error_baselines.json'
    baselines = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    folder = ROOT / 'reports/ces440-allure-results'
    def attachments(node):
        yield from node.get('attachments', [])
        for step in node.get('steps', []):yield from attachments(step)
    for file in folder.glob('*-result.json'):
        result = json.loads(file.read_text(encoding='utf-8'))
        params = [p for p in result.get('parameters', []) if p['name'] == 'test_case']
        if not params:continue
        case = ast.literal_eval(params[0]['value'])['case_data']
        cid = case['用例ID']
        if expected.get(cid, {}).get('$.code') != {'op': 'rejected'}:continue
        for item in attachments(result):
            if item['name'] != 'response':continue
            text = (folder / item['source']).read_text(encoding='utf-8')
            try:body = json.loads(text.split('body:', 1)[1])
            except (ValueError, IndexError):continue
            if str(body.get('code')) not in ('0', '9999') and isinstance(body.get('msg'), str):
                baselines[cid] = {'code': str(body['code']), 'msg': body['msg'], 'observed_at_ms': result['start'], 'source_result': file.name, 'environment': '192.168.6.170'}
            break
    path.write_text(json.dumps(baselines, ensure_ascii=False, indent=2), encoding='utf-8')
    print('evidence-backed error assertions:',len(baselines))


def emit_s29_payload(output_path):
    """Emit S29 workbook rows and merge their runtime specs without writing XLSX."""
    build()
    compact()
    rows = [row for sheet, row in ROWS if sheet == SHEETS['S29'] and row[0].startswith('S29_')]
    if len(rows) != 17:
        raise ValueError(f'expected 17 S29 rows, got {len(rows)}')
    by_id = {row[0]: row for row in rows}
    execution_order = [
        'S29_001', 'S29_002', 'S29_003', 'S29_004', 'S29_005',
        'S29_007', 'S29_008', 'S29_009', 'S29_010', 'S29_011',
        'S29_006', 'S29_012', 'S29_013', 'S29_014', 'S29_015', 'S29_016', 'S29_017',
    ]
    if set(execution_order) != set(by_id):
        raise ValueError('S29 execution order does not match generated rows')

    existing = json.loads((ROOT / 'data/ces440_manifest.json').read_text(encoding='utf-8'))
    cases = {cid: spec for cid, spec in existing['cases'].items() if not cid.startswith('S29_')}
    for cid in execution_order:
        cases[cid] = SPECS[cid]
    existing['cases'] = cases
    existing['retired'] = existing.get('retired', RETIRED_CASES)
    (ROOT / 'data/ces440_manifest.json').write_text(
        json.dumps(existing, ensure_ascii=False, indent=2), encoding='utf-8')

    payload = {
        'sheet': SHEETS['S29'],
        'rows': [by_id[f'S29_{index:03d}'] for index in range(1, 18)],
        'execution_order': execution_order,
    }
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print('S29 rows/specs emitted:', len(rows), 'payload:', target)


def emit_full_payload(output_path):
    """Build the 4.40 row/spec payload without authoring the workbook."""
    build()
    compact()
    optimize_record_list()
    optimize_departments()
    # Preserve reusable legacy CES440 specs that are not generated by the
    # compacted builder (recording probes and single-stream compatibility).
    legacy_manifest = ROOT / 'pack_win/build/stage/CES-Regression-Win64/data/ces440_manifest.json'
    if legacy_manifest.exists():
        legacy_cases = json.loads(legacy_manifest.read_text(encoding='utf-8')).get('cases', {})
        for cid, spec in legacy_cases.items():
            SPECS.setdefault(cid, spec)
    if 'R04_014_01' in SPECS:
        SPECS['R04_014_01'].update(
            manual=True,
            basis='用户确认默认不执行；先存在type=2文字转写场景，再确认可查询type=4记录后启用',
            precondition='存在type=2文字转写场景，按会议室查询已确认有type=4记录且关联roomId已准备',
            business_expected='指定会议室返回非空type=4记录；无此场景时保持是否运行为否')
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"rows": ROWS, "specs": SPECS, "retired": RETIRED_CASES},
                                 ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / 'data/ces440_manifest.json').write_text(
        json.dumps({"version": "4.40.0", "cases": SPECS, "retired": RETIRED_CASES},
                   ensure_ascii=False, indent=2), encoding='utf-8')
    matrix = ['# CES 4.40.0 用例追踪矩阵', '',
              '每条请求、提取和断言见工作簿同ID行；业务前后反查详见 data/ces440_manifest.json 同ID的 before/after。', '',
              '| 用例ID | sheet | 场景 | 方法及路径 | 设计方法 | 依据 | 依赖 | 状态 |',
              '|---|---|---|---|---|---|---|---|']
    for sheet, row in ROWS:
        spec = SPECS[row[0]]
        state = ('默认不执行；前置：' + spec['precondition'] + '；人工核对：' + spec['business_expected']) if spec.get('manual') else spec.get('blocked') or spec.get('pending') or '可执行；环境前置运行时检查'
        matrix.append('| ' + ' | '.join([row[0], sheet, row[1].replace('|', ' / '), spec['endpoint'], spec['design'], spec['basis'], ', '.join(spec['depends']), state]) + ' |')
    matrix += ['', '本轮新增U10_069～U10_075：已有用户更新、混合批次、用户更新与授权解耦、部分失败观察及room/authUser整室清权。MC09_008/012/013保留历史记录但默认不执行，CLOSE不再发送clearAuthUsers。', '',
               '历史退役用例：' + '；'.join(f'{cid}（{reason}）' for cid, reason in RETIRED_CASES.items()), '',
               '根组织每次修改均在finally恢复并核对关系；HTTP 500直接失败；新增用户更新和清权场景均执行用户数据及授权集合副作用反查。']
    (ROOT / 'docs/CES-4.40.0-case-matrix.md').write_text('\n'.join(matrix) + '\n', encoding='utf-8')
    print('full 4.40 rows/specs emitted:', len(ROWS), 'payload:', target)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--freeze-errors', action='store_true')
    parser.add_argument('--emit-s29-payload')
    parser.add_argument('--emit-full-payload')
    parser.add_argument('--emit-record-list-payload')
    parser.add_argument('--emit-three-changes-payload')
    args = parser.parse_args()
    if args.freeze_errors:
        freeze_errors()
    elif args.emit_s29_payload:
        emit_s29_payload(args.emit_s29_payload)
    elif args.emit_full_payload:
        emit_full_payload(args.emit_full_payload)
    elif args.emit_record_list_payload:
        emit_record_list_payload(args.emit_record_list_payload)
    elif args.emit_three_changes_payload:
        emit_three_changes_payload(args.emit_three_changes_payload)
    else:
        main()
