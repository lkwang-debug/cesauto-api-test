"""Audited protocol revisions; build numbers never imply newer API support."""
import re

VERSIONS = ('4.39.7', '4.39.8', '4.40.0', '4.40.1')


def normalize(value):
    raw = str(value).strip()
    if raw in ('4.39.7及之前', '4.39.7及以前'):
        return '4.39.7'
    m = re.fullmatch(r'4\.(\d+)(?:\.(\d+))?(?:\.(?:\d+|[xX]))*', raw)
    if m:
        if m[1] == '40' and raw != '4.40' and m[2] is None:
            raise ValueError('4.40小版本必须明确为0或1')
        minor, patch = int(m[1]), int(m[2] or 0)
        if minor < 39 or minor == 39 and m[2] is not None and patch <= 7:
            return '4.39.7'
        if minor == 39 and patch == 8:
            return '4.39.8'
        if minor == 40 and patch in (0, 1):
            return f'4.40.{patch}'
    raise ValueError(f'未审计的执行版本 {raw!r}；请配置4.39.7、4.39.8、4.40(=4.40.0)或4.40.1')


def rank(value):
    return VERSIONS.index(normalize(value))


def is_440(value):
    return normalize(value) in ('4.40.0', '4.40.1')
