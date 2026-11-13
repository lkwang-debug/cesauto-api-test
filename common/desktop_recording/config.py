import json
import math
import struct
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODES = {'full': (1, False), 'user-merge': (4, True), 'user-split': (8, True)}
TIMINGS = {'startup_timeout': 60, 'join_timeout': 60, 'action_timeout': 30,
           'share_load_timeout': 120, 'share_duration': 5, 'between_share_wait': 5,
           'record_stop_wait': 10, 'record_restart_duration': 10,
           'encode_poll_interval': 10, 'encode_timeout': 600}


class EnvironmentBlocked(RuntimeError):
    pass


def media_duration(path):
    """Read MP4/MOV duration without playing or decoding the user's media."""
    if path.suffix.lower() in ('.mp4', '.mov'):
        with path.open('rb') as stream:
            def scan(end):
                while stream.tell() + 8 <= end:
                    start = stream.tell()
                    size, kind = struct.unpack('>I4s', stream.read(8))
                    header = 8
                    if size == 1:
                        if stream.tell()+8 > end:
                            break
                        size = struct.unpack('>Q', stream.read(8))[0]
                        header = 16
                    if size == 0:
                        size = end-start
                    if size < header or start+size > end:
                        break
                    if kind == b'mvhd':
                        raw = stream.read(min(size-header, 32))
                        if len(raw) >= 20 and raw[0] == 0:
                            scale, duration = struct.unpack('>II', raw[12:20])
                        elif len(raw) >= 32 and raw[0] == 1:
                            scale, duration = struct.unpack('>IQ', raw[20:32])
                        else:
                            raise EnvironmentBlocked('不支持的MP4时长结构')
                        if scale > 0:
                            return duration/scale
                    if kind == b'moov':
                        value = scan(start+size)
                        if value is not None:
                            return value
                    stream.seek(start+size)
            value = scan(path.stat().st_size)
        if value is None:
            raise EnvironmentBlocked('MP4/MOV缺少可读取的时长信息')
        return value
    executable = shutil.which('ffprobe')
    if not executable:
        raise EnvironmentBlocked('非MP4/MOV素材需要ffprobe以检查时长；不会自动安装')
    options = {'creationflags': subprocess.CREATE_NO_WINDOW} if __import__('sys').platform == 'win32' else {}
    result = subprocess.run([executable, '-v', 'error', '-show_entries', 'format=duration',
                             '-of', 'json', str(path)], capture_output=True, text=True, timeout=10, check=True, **options)
    return float(json.loads(result.stdout)['format']['duration'])


def absolute_path(value, root=ROOT):
    path = Path(value).expanduser()
    return path if path.is_absolute() else root / path


@dataclass(frozen=True)
class Settings:
    enabled: bool
    client_exe: Path
    account: str
    document: Path
    media: Path
    profile: Path
    timings: dict

    @classmethod
    def load(cls, config):
        section = 'desktop_recording'
        get = lambda key, default='': config.get(section, key, default)
        account = get('account_username').strip()
        if not account or any(c in account for c in ',#\r\n'):
            raise ValueError('[desktop_recording] account_username无效')
        timings = {}
        for key, default in TIMINGS.items():
            try:
                value = float(get(key, str(default)))
            except (TypeError, ValueError) as exc:
                raise ValueError(f'[desktop_recording] {key}必须为正数') from exc
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f'[desktop_recording] {key}必须为有限正数')
            timings[key] = value
        fields = {key: get(key).strip() for key in ('client_exe_path', 'document_file', 'media_file')}
        if not all(fields.values()):
            raise ValueError('[desktop_recording] 客户端、文档、影音路径均需填写')
        return cls(config.getboolean(section, 'enabled', False), absolute_path(fields['client_exe_path']),
                   account, absolute_path(fields['document_file']), absolute_path(fields['media_file']),
                   absolute_path(get('locator_profile', 'data/desktop_recording_locators.json')), timings)

    def validate_files(self):
        failures = []
        for name, path in [('客户端', self.client_exe), ('共享文档', self.document),
                           ('影音文件', self.media), ('控件定位配置', self.profile)]:
            try:
                if not path.is_file() or path.stat().st_size == 0:
                    raise OSError('不存在或为空')
                with path.open('rb') as stream:
                    stream.read(1)
            except OSError as exc:
                failures.append(f'{name}: {path} ({exc})')
        if self.client_exe.suffix.lower() != '.exe':
            failures.append('client_exe_path必须指向已安装客户端EXE')
        if self.document.suffix.lower() not in {'.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx', '.pdf'}:
            failures.append('共享文档格式不支持')
        if self.media.suffix.lower() not in {'.mp4', '.avi', '.wmv', '.mov', '.mkv', '.mpg', '.mpeg'}:
            failures.append('影音文件格式不支持')
        if failures:
            raise EnvironmentBlocked('\n'.join(failures))
        duration = media_duration(self.media)
        if not math.isfinite(duration) or duration <= self.timings['share_duration']:
            raise EnvironmentBlocked('影音文件时长必须大于共享保持时间')

    def load_profile(self):
        profile = json.loads(self.profile.read_text(encoding='utf-8'))
        if profile.get('schema') != 1:
            raise ValueError('控件定位配置schema必须为1')
        return profile

    def evidence(self):
        return {'account': self.account, 'client_exe': str(self.client_exe),
                'document': str(self.document), 'media': str(self.media),
                'profile': str(self.profile), 'timings': self.timings}
