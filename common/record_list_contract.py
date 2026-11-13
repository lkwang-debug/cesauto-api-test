"""November 2026 contract for /record-summaries/{groupId}/records only."""
import ipaddress
import json
import re
from urllib.parse import urlsplit

import allure
import requests


def split_urls(value):
    assert isinstance(value, str) and value.strip(), '媒体地址必须为非空字符串'
    urls = value.split(';')
    result = []
    for part in urls:
        url = part.strip()
        assert url and not any(c.isspace() for c in url), '媒体地址为空或包含空白字符'
        try:
            parsed = urlsplit(url)
            port = parsed.port
            assert parsed.scheme in ('http', 'https') and parsed.hostname
            assert not parsed.username and not parsed.password
            if ':' in parsed.hostname:
                ipaddress.IPv6Address(parsed.hostname)
            assert port is None or 0 < port <= 65535
        except (ValueError, AssertionError) as exc:
            raise AssertionError('媒体地址格式错误: ' + url) from exc
        result.append(url)
    return result


def validate_records(rows, protocol='4.40.1'):
    assert isinstance(rows, list), 'records必须为数组'
    if protocol != '4.40.1':
        for row in rows:
            assert isinstance(row,dict)
            if 'status' in row: assert row['status'] in (1,2,6), '旧版本录制状态不是1/2/6'
        return
    for index, row in enumerate(rows):
        prefix = f'records[{index}]'
        assert isinstance(row, dict), prefix + '必须为对象'
        assert 'downloadUrl' not in row and 'download' not in row, prefix + '仍返回已移除的下载字段'
        assert type(row.get('status')) is int and row['status'] in (3, 4, 6), prefix + '任务状态不符合3/4/6'
        if row['status']==6 or row.get('recordScope') is not None:
            assert type(row.get('recordScope')) is int and row['recordScope'] in (1, 2), prefix + '录制范围错误'
        if row['status']==6 or row.get('userId') is not None:
            assert type(row.get('userId')) is int and row['userId'] >= 0, prefix + '用户ID错误'
        if row.get('recordScope') is not None and row.get('userId') is not None:
            assert (row['userId'] == 0) == (row['recordScope'] == 1), prefix + '用户与录制范围不一致'
        for key in ('recordId', 'fileId', 'recordFileName', 'mediaType'):
            if row['status'] == 6:
                assert isinstance(row.get(key), str) and row[key].strip(), prefix + '缺少' + key
            elif row.get(key) is not None:
                assert isinstance(row[key], str), prefix + key + '类型错误'
        if row['status'] == 6 or row.get('duration') is not None:
            assert type(row.get('duration')) is int and row['duration'] >= 0, prefix + '时长错误'
        for key in ('playUrl', 'videoPlayUrl'):
            if row['status'] == 6:
                split_urls(row.get(key))
            elif row.get(key) is not None:
                assert isinstance(row[key], str), prefix + key + '类型错误'
                if row[key]:
                    split_urls(row[key])
        if row['status'] == 6:
            assert isinstance(row.get('md5'), str) and row['md5'], prefix + '已完成文件缺少md5'
        if row.get('md5') not in (None, ''):
            assert isinstance(row['md5'], str) and re.fullmatch(r'[a-fA-F0-9]{32}', row['md5']), prefix + 'md5格式错误'


def md5_map(rows):
    validate_records(rows)
    result = {}
    for row in rows:
        if row['status'] != 6:
            continue
        key, digest = row['fileId'], row['md5'].lower()
        assert key not in result or result[key] == digest, '同一fileId返回不同md5'
        result[key] = digest
    return result


def identity(rows):
    keys = [(row.get('recordId'), row.get('fileId')) for row in rows]
    assert len(keys) == len(set(keys)), '重复的(recordId,fileId)'
    return sorted(keys)


def probe_url(url, session_factory=requests.Session):
    """Read at most 1 KiB; never reuse the authenticated API session."""
    split_urls(url)
    evidence = {'url': url, 'range': 'bytes=0-1023', 'read_limit': 1024}
    try:
        with session_factory() as session:
            session.trust_env = False  # do not inherit netrc credentials/proxy auth
            session.max_redirects = 3
            with session.get(url, headers={'Range': 'bytes=0-1023'}, stream=True,
                             timeout=(3, 10), allow_redirects=True) as response:
                evidence.update(http_status=response.status_code, final_url=response.url,
                                redirects=[r.status_code for r in response.history],
                                content_type=response.headers.get('Content-Type', ''))
                assert response.status_code in (200, 206), f'媒体访问HTTP {response.status_code}'
                chunk = next(response.iter_content(chunk_size=1024), b'')
                evidence['bytes_read'] = len(chunk)
                assert chunk, '媒体地址返回空数据'
                media_type = evidence['content_type'].split(';')[0].strip().lower()
                assert media_type not in ('text/html', 'application/json', 'application/problem+json'), '媒体地址返回登录页或错误响应'
                beginning = chunk.lstrip().lower()
                assert not beginning.startswith((b'<!doctype html', b'<html', b'{', b'[')), '媒体地址返回HTML/JSON内容'
        return evidence
    except Exception as exc:
        evidence['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        allure.attach(json.dumps(evidence, ensure_ascii=False, indent=2),
                      '媒体地址小流量访问', allure.attachment_type.JSON)
