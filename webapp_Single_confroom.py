#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/3/28 下午2:44
# @Author  : hzk
# @File    : webapp2.py
# @Software: PyCharm

#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2025/3/28 上午9:39
# @Author  : hzk
# @File    : webapp.py
# @Software: PyCharm
import os

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
import time
import threading
import logging
import os

# 设置日志级别为 WARNING
logging.basicConfig(level=logging.WARNING)

t_clock = 0

def creat_web_client(t, headless):
    global t_clock
    t_clock += 1
    # 设置谷歌浏览器驱动路径
    chrome_driver_path = 'E:\software\Python\chromedriver.exe'

    # 创建ChromeOptions对象
    chrome_options = Options()

    # 核心配置参数
    chrome_options.add_argument("--disable-web-security")
    chrome_options.add_argument("--allow-running-insecure-content")
    chrome_options.add_argument("--ignore-certificate-errors")
    chrome_options.add_argument("--unsafely-treat-insecure-origin-as-secure=http://192.168.3.212,http://192.168.7.129")
    chrome_options.add_argument("--use-fake-ui-for-media-stream")
    chrome_options.add_argument("--use-fake-device-for-media-stream")
    chrome_options.add_argument("--autoplay-policy=no-user-gesture-required")

    # 设置虚拟视频源
    video_path = r"E:\hzk_Autotest\TestDatas\output.y4m"
    chrome_options.add_argument(f"--use-file-for-fake-video-capture={video_path}")

    # 设置虚拟音频源
    audio_path = r"E:\hzk_Autotest\TestDatas\output.wav"
    chrome_options.add_argument(f"--use-file-for-fake-audio-capture={audio_path}")

    # 详细权限配置
    chrome_options.add_experimental_option("prefs", {
        "profile.default_content_setting_values.media_stream_camera": 1,
        "profile.default_content_setting_values.media_stream_mic": 1,
        "profile.default_content_setting_values.geolocation": 1,
        "profile.default_content_setting_values.notifications": 1,
        "profile.managed_default_content_settings.images": 1,
        "profile.default_content_setting_values.automatic_downloads": 1
    })

    if headless:
        chrome_options.add_argument('--headless=new')

    # 创建一个谷歌浏览器实例
    driver = webdriver.Chrome(executable_path=chrome_driver_path, options=chrome_options)

    # 打开网页 - 所有客户端进入同一个会议室
    driver.get('http://192.168.3.212/index.html#/meeting?cesAddr=http%3A%2F%2F192.168.7.129%3A28080&loginTab=2&roomId=10002&roomPwd=1234&userName=testClient' + str(t))

    time.sleep(600)

    driver.quit()
    t_clock -= 1

if __name__ == '__main__':
    while True:
        if t_clock == 0:
            t_list = []
            for t in range(0, 30):
                t_th = threading.Thread(target=creat_web_client, args=(t, False))
                t_th.start()
                t_list.append(t_th)
        else:
            time.sleep(5)