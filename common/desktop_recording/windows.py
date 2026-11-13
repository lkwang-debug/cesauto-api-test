"""Windows adapter. Imported lazily; no desktop activity on import.

Locators must be calibrated on the actual installed client. No blind absolute
screen coordinates, password input, arbitrary process selection or API fallback
for client actions are supported.
"""
import io
import json
import re
import sys
import time

import allure

from .config import EnvironmentBlocked, absolute_path, MODES

REQUIRED = ('account_ready', 'login_page', 'cloud_list', 'room_item', 'join_button',
            'meeting_identity', 'video_start', 'video_on', 'share_button', 'screen_item',
            'screen_active', 'whiteboard_item', 'whiteboard_active', 'whiteboard_canvas',
            'document_item', 'document_active', 'media_item', 'media_active', 'stop_share',
            'sharing_stopped', 'record_start', 'record_stop', 'recording_on', 'recording_off',
            'exit_button', 'end_meeting', 'premeeting')


def validate_profile(profile):
    locators = profile.get('locators', {})
    missing = [name for name in REQUIRED if not isinstance(locators.get(name), list) or not locators[name]]
    if missing:
        raise EnvironmentBlocked('缺少控件/状态定位: ' + ', '.join(missing))
    if profile.get('calibrated') is not True:
        raise EnvironmentBlocked('客户端定位尚未校准；先运行--desktop-inspect，配置UIA或图像定位并完成校准')
    for origin in locators:
        def visit(name, stack):
            if name in stack:
                raise ValueError('控件相对定位存在循环: ' + name)
            if name not in locators:
                raise ValueError('相对定位目标不存在: ' + name)
            for alternative in locators[name]:
                if alternative.get('relative_to'):
                    visit(alternative['relative_to'], stack | {name})
        visit(origin, set())
    for name, alternatives in locators.items():
        for entry in alternatives:
            if not entry.get('uia') and not entry.get('image') and not entry.get('ocr'):
                raise ValueError(f'{name}: 需要uia、image或ocr定位')
            if entry.get('ocr') and not 0.8 <= float(entry.get('confidence', 0.85)) <= 1:
                raise ValueError(f'{name}: OCR confidence必须位于0.8至1之间')
            if entry.get('image'):
                if not absolute_path(entry['image']).is_file():
                    raise EnvironmentBlocked(f'{name}: 图像模板不存在 {entry["image"]}')
                if len(entry.get('window_size', [])) != 2:
                    raise ValueError(f'{name}: 图像定位必须指定校准时window_size')
                confidence = float(entry.get('confidence', 0.94))
                if not 0.8 <= confidence <= 1:
                    raise ValueError(f'{name}: confidence必须位于0.8至1之间')


class WindowsDesktop:
    def __init__(self, settings, profile):
        self.settings, self.profile = settings, profile
        self.context = {'account': settings.account}
        self.app = None
        self.room_confirmed = False
        self.active_share = None
        self.ocr_engine = None

    def connect(self):
        if sys.platform != 'win32':
            raise EnvironmentBlocked('桌面录制套件只支持Windows交互桌面')
        try:
            from pywinauto.application import Application
            from pywinauto import mouse
        except ImportError as exc:
            raise EnvironmentBlocked('缺少桌面依赖：请安装requirements-desktop.txt') from exc
        self.Application, self.mouse = Application, mouse
        self._check_desktop()
        from pywinauto.application import ProcessNotFoundError
        from pywinauto.findwindows import ElementNotFoundError
        app = self.Application(backend=self.profile.get('backend', 'uia'))
        try:
            self.app = app.connect(path=str(self.settings.client_exe), timeout=2)
        except (ProcessNotFoundError, ElementNotFoundError):
            self.app = app.start('"' + str(self.settings.client_exe) + '"',
                                 timeout=self.settings.timings['startup_timeout'])
        # Do not capture or interact through a locked/secure desktop.
        self._check_desktop()

    @staticmethod
    def _check_desktop():
        import ctypes
        user32 = ctypes.windll.user32
        user32.OpenInputDesktop.restype = ctypes.c_void_p
        handle = user32.OpenInputDesktop(0, False, 0x0001)
        if not handle:
            raise EnvironmentBlocked('Windows桌面不可访问，请在解锁的交互会话运行')
        user32.CloseDesktop.argtypes = [ctypes.c_void_p]
        try:
            name = ctypes.create_unicode_buffer(256)
            needed = ctypes.c_ulong()
            if not user32.GetUserObjectInformationW(ctypes.c_void_p(handle), 2, name,
                                                    ctypes.sizeof(name), ctypes.byref(needed)) or name.value != 'Default':
                raise EnvironmentBlocked('Windows桌面已锁定或处于安全桌面')
        finally:
            user32.CloseDesktop(handle)

    def _windows(self):
        self._check_desktop()
        import win32gui
        import win32process
        from pywinauto import Desktop
        windows = list(self.app.windows(visible_only=True))
        handles = []
        def owned_visible(handle, _):
            if win32gui.IsWindowVisible(handle) and win32process.GetWindowThreadProcessId(handle)[1] == self.app.process:
                handles.append(handle)
        win32gui.EnumWindows(owned_visible, None)
        known = {window.handle for window in windows}
        for handle in handles:
            if handle not in known:
                windows.insert(0, Desktop(backend=self.profile.get('backend', 'uia')).window(handle=handle).wrapper_object())
                known.add(handle)
        # UIA Application.windows may omit an owned modal (e.g. personal info
        # and file pickers). Admit the foreground modal only after PID binding.
        foreground = win32gui.GetForegroundWindow()
        if foreground and win32process.GetWindowThreadProcessId(foreground)[1] == self.app.process:
            if all(window.handle != foreground for window in windows):
                windows.insert(0, Desktop(backend=self.profile.get('backend', 'uia')).window(handle=foreground).wrapper_object())
        return [w for w in windows if w.is_visible() and w.is_enabled() and self.action_window(w)]

    def action_window(self, window):
        """Ignore tooltips/shadow hosts, while retaining dialogs/share toolbars."""
        excluded = {'HtmlHandle', 'PerryShadowWnd', 'tooltips_class32', 'CTransparentDlg', 'MeetingMsgNotifyView'}
        if window.class_name() in excluded:
            return False
        rect = window.rectangle()
        if rect.width() < 100 or rect.height() < 24:
            return False
        # An unnamed short popup is commonly a tooltip. A real sharing toolbar
        # can opt in by its observed class/title once calibrated.
        if not window.window_text() and rect.height() < 80:
            allowed = self.profile.get('auxiliary_window_re')
            return bool(allowed and re.search(allowed, window.class_name()))
        return True

    def _pattern(self, text):
        for key, value in self.context.items():
            text = text.replace('{' + key + '}', re.escape(str(value)))
        return text

    @staticmethod
    def matching_controls(window, options):
        # UIA element_info.descendants only accepts structural conditions;
        # title_re/auto_id belong to WindowSpecification, not descendants().
        supported = {'title_re', 'title', 'auto_id', 'control_id', 'class_name', 'control_type'}
        if set(options) - supported:
            raise ValueError('不支持的控件定位字段: ' + str(set(options)-supported))
        structural = {k: v for k, v in options.items() if k in ('control_type', 'class_name')}
        result = []
        for control in window.descendants(**structural):
            if 'title_re' in options and not re.search(options['title_re'], control.window_text()):
                continue
            if 'title' in options and control.window_text() != options['title']:
                continue
            if 'auto_id' in options and control.element_info.automation_id != options['auto_id']:
                continue
            if 'control_id' in options and control.control_id() != options['control_id']:
                continue
            result.append(control)
        return result

    @staticmethod
    def screenshot(window):
        # pywinauto captures screen pixels; an occluding editor is not evidence
        # of the bound client. Focus and verify the foreground before reading.
        import win32gui
        foreground = win32gui.GetForegroundWindow()
        if foreground != window.handle and not win32gui.IsChild(window.handle, foreground):
            # UIA SetFocus may only focus an element inside an inactive window.
            # The native wrapper activates the verified HWND at OS level.
            from pywinauto.controls.hwndwrapper import HwndWrapper
            HwndWrapper(window.handle).set_focus()
            deadline = time.monotonic()+1.5
            while time.monotonic() < deadline:
                foreground = win32gui.GetForegroundWindow()
                if foreground == window.handle or win32gui.IsChild(window.handle, foreground):
                    break
                time.sleep(0.1)
        foreground = win32gui.GetForegroundWindow()
        if foreground != window.handle and not win32gui.IsChild(window.handle, foreground):
            raise EnvironmentBlocked('客户端未取得前台焦点，拒绝识别其他窗口画面')
        return window.capture_as_image()

    def _find(self, name):
        matches = []
        for locator in self.profile['locators'].get(name, []):
            anchor = self._find(locator['relative_to']) if locator.get('relative_to') else None
            if locator.get('relative_to') and anchor is None:
                continue
            candidates = []
            for window in self._windows():
                if not re.search(self._pattern(locator.get('window_re', '.*')), window.window_text()):
                    continue
                if locator.get('window_class_re') and not re.search(locator['window_class_re'], window.class_name()):
                    continue
                if locator.get('uia'):
                    options = {key: self._pattern(value) if key == 'title_re' else value
                               for key, value in locator['uia'].items()}
                    controls = self.matching_controls(window, options)
                    candidates.extend((window, control, None) for control in controls if control.is_visible())
                elif locator.get('image'):
                    found = self._image(window, locator)
                    if found is not None:
                        if name == 'whiteboard_canvas':
                            canvas = locator.get('canvas_region')
                            if not canvas or len(canvas) != 4:
                                raise EnvironmentBlocked('白板图像定位需校准canvas_region')
                            left, top, width, height = canvas
                            reference = locator['window_size']
                            if not (0 <= left < left+width <= reference[0] and 0 <= top < top+height <= reference[1]):
                                raise EnvironmentBlocked('白板画布范围超出校准窗口')
                            found = tuple(canvas)
                        candidates.append((window, None, found))
                elif locator.get('ocr'):
                    found = self._ocr(window, locator)
                    candidates.extend((window, None, rect) for rect in found)
            if anchor:
                def bounds(item):
                    w, control, rect = item
                    if control is not None:
                        r = control.rectangle()
                        origin = w.rectangle()
                        return r.left-origin.left, r.top-origin.top, r.width(), r.height()
                    return rect
                ar = bounds(anchor)
                # Only the Join control in the matched room's row is eligible.
                candidates = [item for item in candidates if item[0].handle == anchor[0].handle
                              and abs((bounds(item)[1]+bounds(item)[3]/2)-(ar[1]+ar[3]/2)) <= 20
                              and bounds(item)[0] >= ar[0]]
            matches.extend(candidates)
            if matches:
                break
        if len(matches) > 1:
            raise EnvironmentBlocked(f'控件或状态{name}不唯一，拒绝猜测点击')
        return matches[0] if matches else None

    def _ocr(self, window, locator):
        # Required for dynamic room/account text in self-drawn clients: a
        # static icon template alone cannot prove which room was selected.
        import numpy as np
        if self.ocr_engine is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError as exc:
                raise EnvironmentBlocked('自绘动态文字定位需要rapidocr_onnxruntime，请安装桌面依赖') from exc
            self.ocr_engine = RapidOCR()
        screenshot = self.screenshot(window).convert('RGB')
        left, top, width, height = locator.get('region', [0, 0, screenshot.width, screenshot.height])
        if left < 0 or top < 0 or width <= 0 or height <= 0:
            raise EnvironmentBlocked('OCR定位区域配置无效')
        if left+width > screenshot.width or top+height > screenshot.height:
            return []  # A different-sized owned modal is not this locator's target.
        shot = np.asarray(screenshot)[top:top+height, left:left+width]
        rows, _ = self.ocr_engine(shot[:, :, ::-1].copy())
        result = []
        for box, text, confidence in rows or []:
            if confidence >= float(locator.get('confidence', 0.85)) and re.search(self._pattern(locator['ocr']), text):
                xs, ys = [p[0] for p in box], [p[1] for p in box]
                result.append((left+int(min(xs)), top+int(min(ys)), max(1, int(max(xs)-min(xs))), max(1, int(max(ys)-min(ys)))))
        return result

    def _image(self, window, locator):
        import cv2
        import numpy as np
        shot = self.screenshot(window).convert('RGB')
        if list(shot.size) != locator['window_size']:
            return None
        haystack = np.asarray(shot)
        if float(haystack.std()) < 1:
            raise EnvironmentBlocked('客户端截图为空白，无法使用图像定位')
        template = cv2.imdecode(np.fromfile(str(absolute_path(locator['image'])), dtype=np.uint8), cv2.IMREAD_COLOR)
        if template is None or min(template.shape[:2]) < 3 or float(template.std()) < 1:
            raise EnvironmentBlocked('图像模板不可读、过小或无辨识度')
        left, top, width, height = locator.get('region', [0, 0, shot.width, shot.height])
        assert 0 <= left < left + width <= shot.width and 0 <= top < top + height <= shot.height, '模板查找区域超出窗口'
        region = cv2.cvtColor(haystack[top:top+height, left:left+width], cv2.COLOR_RGB2BGR)
        th, tw = template.shape[:2]
        if th > height or tw > width:
            return None
        scores = cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED)
        _, score, _, point = cv2.minMaxLoc(scores)
        if score < float(locator.get('confidence', 0.94)):
            return None
        x, y = point
        scores[max(0, y-th//2):y+th//2+1, max(0, x-tw//2):x+tw//2+1] = -1
        if float(scores.max()) >= float(locator.get('confidence', 0.94)):
            raise EnvironmentBlocked('图像匹配多个位置，拒绝猜测点击')
        return (left+x, top+y, tw, th)

    def present(self, name):
        return self._find(name) is not None

    def wait(self, name, timeout=None):
        deadline = time.monotonic() + (timeout or self.settings.timings['action_timeout'])
        while True:
            found = self._find(name)
            if found:
                return found
            if time.monotonic() >= deadline:
                self.capture('超时-' + name)
                raise EnvironmentBlocked(f'等待客户端状态超时: {name}')
            time.sleep(0.5)

    def wait_absent(self, name):
        deadline = time.monotonic() + self.settings.timings['action_timeout']
        while self.present(name):
            if time.monotonic() >= deadline:
                raise EnvironmentBlocked('状态未消失: ' + name)
            time.sleep(0.5)

    def click(self, name):
        if name in ('record_start', 'record_stop', 'record_menu', 'confirm_record'):
            self._require_manual_recording_allowed()
        window, control, rect = self.wait(name)
        if control is not None:
            if not control.is_enabled():
                raise EnvironmentBlocked(f'控件{name}不可操作')
            control.click_input()
        else:
            from pywinauto.controls.hwndwrapper import HwndWrapper
            native = HwndWrapper(window.handle)
            native.set_focus()
            native.click_input(coords=(rect[0]+rect[2]//2, rect[1]+rect[3]//2))

    def search_room(self, name):
        """Only enter a generated room name in the calibrated search region."""
        if not self.present('room_search'):
            self.click('search_rooms')
        window, control, rect = self.wait('room_search')
        if control is not None:
            control.set_edit_text(name)
        else:
            window.set_focus()
            # The image is the magnifier at the start of the observed field.
            window.click_input(coords=(rect[0]+rect[2]+25, rect[1]+rect[3]//2))
            self.screenshot(window)  # verifies actual foreground before typing
            from pywinauto.keyboard import send_keys
            send_keys('^a{BACKSPACE}')
            # Generated names contain only letters, digits and hyphens.
            if not re.fullmatch(r'[A-Za-z0-9-]+', name):
                raise EnvironmentBlocked('会议搜索只接受本套件生成的安全会议名称')
            send_keys(name, with_spaces=True)
            bounds = window.rectangle()
            self.mouse.move(coords=(bounds.left+30, bounds.top+15))
        self.wait('room_search_value')

    def capture(self, label):
        if not self.app:
            return 0
        captured = 0
        try:
            for index, window in enumerate(self._windows()):
                output = io.BytesIO()
                self.screenshot(window).save(output, format='PNG')
                allure.attach(output.getvalue(), f'{label}-{index}', allure.attachment_type.PNG)
                captured += 1
        except Exception as exc:
            allure.attach(str(exc), '截图失败', allure.attachment_type.TEXT)
        return captured

    def ready(self):
        validate_profile(self.profile)
        self.connect()
        if self.present('login_page'):
            raise EnvironmentBlocked('客户端仍在登录页；请人工恢复A的自动登录，不自动输入密码')
        opened_account_menu = False
        if not self.present('account_ready') and self.present('account_menu'):
            self.click('account_menu')
            opened_account_menu = True
        self.wait('account_ready', self.settings.timings['startup_timeout'])
        self.capture('自动登录身份确认')
        if opened_account_menu:
            if self.present('close_account'):
                self.click('close_account')
            else:
                windows = self._windows()
                if len(windows) != 1:
                    raise EnvironmentBlocked('账号菜单无法唯一关闭；配置close_account后再运行')
                windows[0].type_keys('{ESC}')
        if self.present('exit_button'):
            raise EnvironmentBlocked('客户端已在其他会议中，拒绝接管')

    def join(self, fixture):
        self.context.update(room_id=fixture['room_id'], room_name=fixture['room_name'])
        mode = fixture.get('mode')
        record_mode = fixture.get('record_settings', {}).get('recordMode')
        if mode is None:
            mode = next((key for key, value in MODES.items() if str(value[0]) == str(record_mode)), None)
        if mode not in MODES or str(MODES[mode][0]) != str(record_mode):
            raise EnvironmentBlocked('入会前必须绑定已回读确认的录制模式')
        self.context['record_mode'] = int(record_mode)
        self.click('cloud_list')
        # A refresh click is optional and never repeated while waiting.
        if self.present('refresh_rooms'):
            self.click('refresh_rooms')
        if self.profile['locators'].get('room_search'):
            self.search_room(fixture['room_name'])
        self.wait('room_item', self.settings.timings['join_timeout'])
        self.click('room_item')
        self.click('join_button')
        self.normalize_meeting_window()
        self.wait('meeting_identity', self.settings.timings['join_timeout'])
        self.room_confirmed = True

    def normalize_meeting_window(self):
        size = self.profile.get('meeting_window_size')
        if not size:
            return
        if len(size) != 2 or size[0] < 1000 or size[1] < 600:
            raise EnvironmentBlocked('meeting_window_size无效')
        deadline = time.monotonic()+self.settings.timings['join_timeout']
        while True:
            meetings = [window for window in self._windows() if window.class_name() == 'MeetingRoomDialog']
            if len(meetings) == 1:
                from pywinauto.controls.hwndwrapper import HwndWrapper
                native = HwndWrapper(meetings[0].handle)
                native.restore()
                native.move_window(width=size[0], height=size[1])
                return
            if time.monotonic() >= deadline:
                raise EnvironmentBlocked('未找到唯一会中窗口以恢复校准尺寸')
            time.sleep(0.5)

    def camera(self):
        if not self.present('video_on'):
            self.click('video_start')
        self.wait('video_on')

    def _file(self, path):
        deadline = time.monotonic() + self.settings.timings['action_timeout']
        while True:
            windows = [w for w in self._windows() if w.class_name() == '#32770']
            if len(windows) == 1:
                break
            if len(windows) > 1 or time.monotonic() >= deadline:
                raise EnvironmentBlocked('文件选择框缺失或不唯一')
            time.sleep(0.5)
        dialog = windows[0]
        # This is only a standard file-name edit inside the owned file dialog.
        uia = self.profile.get('backend', 'uia') == 'uia'
        fields = self.matching_controls(dialog, {'control_type': 'ComboBox', **({'auto_id': '1148'} if uia else {'control_id': 1148})})
        edits = []
        if len(fields) == 1:
            edits = fields[0].descendants(control_type='Edit')
        if not edits:
            edits = self.matching_controls(dialog, {'control_type': 'Edit', **({'auto_id': '1148'} if uia else {'control_id': 1148})})
        if len(edits) != 1:
            raise EnvironmentBlocked('标准文件名输入框无法唯一定位')
        edits[0].set_edit_text(str(path))
        buttons = self.matching_controls(dialog, {'control_type': 'Button', **({'auto_id': '1'} if uia else {'control_id': 1})})
        if len(buttons) != 1 or not buttons[0].is_enabled():
            raise EnvironmentBlocked('文件选择确认按钮无法唯一定位')
        buttons[0].click_input()

    def share(self, kind):
        self.click('share_button')
        self.click(kind + '_item')
        if self.present('confirm_share'):
            self.click('confirm_share')
        if kind == 'document':
            self._file(self.settings.document)
        elif kind == 'media':
            self._file(self.settings.media)
        self.wait(kind + '_active', self.settings.timings['share_load_timeout'])
        self.active_share = kind
        if kind == 'whiteboard':
            if self.present('whiteboard_pen'):
                self.click('whiteboard_pen')
            self.draw_marker()

    def draw_marker(self):
        window, control, bounds = self.wait('whiteboard_canvas')
        if control is not None:
            rectangle = control.rectangle()
            left, top, width, height = rectangle.left, rectangle.top, rectangle.width(), rectangle.height()
        else:
            rectangle = window.rectangle()
            left, top, width, height = rectangle.left+bounds[0], rectangle.top+bounds[1], bounds[2], bounds[3]
        if width < 100 or height < 100:
            raise EnvironmentBlocked('白板画布范围过小')
        window.set_focus()
        start = (left + width//3, top + height//2)
        stop = (left + width*2//3, top + height//2)
        self.mouse.press(coords=start)
        try:
            for step in range(1, 21):
                self.mouse.move(coords=(start[0]+(stop[0]-start[0])*step//20,
                                        start[1]+(stop[1]-start[1])*step//20))
                time.sleep(0.025)
        finally:
            self.mouse.release(coords=stop)

    def stop_share(self):
        self.click('stop_share')
        if self.active_share:
            self.wait_absent(self.active_share + '_active')
        self.wait('sharing_stopped')
        self.active_share = None

    def recording(self, enabled):
        self._require_manual_recording_allowed()
        # Never retry a toggle: observe, perform once, then verify.
        state = 'recording_on' if enabled else 'recording_off'
        if not self.present(state):
            self.click('record_start' if enabled else 'record_stop')
            if self.present('confirm_record'):
                self.click('confirm_record')
        self.wait(state)
        self.wait_absent('recording_off' if enabled else 'recording_on')

    def _require_manual_recording_allowed(self):
        if self.context.get('record_mode') != 1:
            raise EnvironmentBlocked('只有完整录制(recordMode=1)允许手动录制；指定用户模式禁止点击录制按钮')

    def end(self):
        if not self.room_confirmed:
            return
        if not self.present('meeting_identity'):
            raise EnvironmentBlocked('无法确认本轮会议身份，拒绝执行结束会议')
        self.click('exit_button')
        self.click('end_meeting')
        if self.present('confirm_end'):
            self.click('confirm_end')
        self.wait('premeeting')
        self.room_confirmed = False

    def inspect(self):
        self.connect()
        result = []
        for window in self._windows():
            nodes = []
            for control in window.descendants()[:1000]:
                info = control.element_info
                # Never collect edit values or authentication text fields.
                if info.control_type in ('Edit', 'Document'):
                    continue
                nodes.append({'name': control.window_text(), 'control_type': info.control_type,
                              'automation_id': info.automation_id, 'class_name': info.class_name,
                              'rectangle': str(control.rectangle())})
            result.append({'window': window.window_text(), 'controls': nodes})
        if not self.capture('客户端控件诊断'):
            raise EnvironmentBlocked('控件树可读，但客户端画面捕获失败，诊断未完成')
        return result
