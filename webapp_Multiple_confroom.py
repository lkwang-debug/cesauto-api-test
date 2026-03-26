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
    chrome_driver_path = 'E:\software\Python\chromedriver.exe'  # 将路径替换为实际的chromedriver路径

    # 创建ChromeOptions对象
    chrome_options = Options()

    # 核心配置参数
    chrome_options.add_argument("--disable-web-security")  # 禁用同源策略
    chrome_options.add_argument("--allow-running-insecure-content")
    chrome_options.add_argument("--ignore-certificate-errors")
    chrome_options.add_argument(
        "--unsafely-treat-insecure-origin-as-secure=http://192.168.3.212,http://192.168.6.170")  # 将两个IP都标记为"安全"
    chrome_options.add_argument("--use-fake-ui-for-media-stream")  # 自动批准权限弹窗
    chrome_options.add_argument("--use-fake-device-for-media-stream")  # 使用虚拟设备
    chrome_options.add_argument("--autoplay-policy=no-user-gesture-required")  # 允许自动播放

    # 设置虚拟视频源 (640x360)
    # 你需要准备一个Y4M格式的640x360测试视频文件可以用ffmpeg工具转成y4m格式的视频 ffmpeg -i input.mp4 -pix_fmt yuv420p -c:v rawvideo output.y4m
    video_path = r"E:\hzk_Autotest\TestDatas\output.y4m"  # 将路径替换为实际的视频路径
    print(f"视频文件检查 - 存在: {os.path.exists(video_path)}, 大小: {os.path.getsize(video_path)} bytes")
    chrome_options.add_argument(f"--use-file-for-fake-video-capture={video_path}")

    #你需要准备一个wav格式的音频测试文件，可以用ffmpeg转，ffmpeg -i input.mp4 -vn -acodec pcm_s16le -ar 44100 -ac 2 output.wav
    audio_path = r"E:\hzk_Autotest\TestDatas\output.wav"  # 将路径替换为实际的音频路径
    print(f"音频文件检查 - 存在: {os.path.exists(audio_path)}, 大小: {os.path.getsize(audio_path)} bytes")
    chrome_options.add_argument(f"--use-file-for-fake-audio-capture={audio_path}")

    # 详细权限配置
    chrome_options.add_experimental_option("prefs", {
        "profile.default_content_setting_values.media_stream_camera": 1,
        "profile.default_content_setting_values.media_stream_mic": 1,
        "profile.default_content_setting_values.geolocation": 1,
        "profile.default_content_setting_values.notifications": 1,
        "profile.managed_default_content_settings.images": 1,  # 允许加载图片
        "profile.default_content_setting_values.automatic_downloads": 1  # 允许自动下载
    })

    if headless:
        chrome_options.add_argument('--headless=new')  # 使用新版无头模式

    # 创建一个谷歌浏览器实例
    driver = webdriver.Chrome(executable_path=chrome_driver_path, options=chrome_options)
    # 使用新版Chrome驱动写法
    # service = webdriver.ChromeService(executable_path=chrome_driver_path)
    # driver = webdriver.Chrome(service=service, options=chrome_options)

    # 打开网页
    driver.get(
        'http://192.168.3.212/index.html#/meeting?cesAddr=http%3A%2F%2F192.168.6.170%3A28080&loginTab=2&roomId=10094&roomPwd=1234&userName=testClient') # 将URL替换为你想要打开的网页地址

    start_roomid = 10094 #填写实际的会议室id
    for i in range(1, 10):
        # 使用 JavaScript 在新选项卡中打开第二个网页
        driver.execute_script(
            "window.open('http://192.168.3.212/index.html#/meeting?cesAddr=http%3A%2F%2F192.168.6.170%3A28080&loginTab=2&roomId={0}&roomPwd=1234&userName=testClient{1}', '_blank')".format(
                str(start_roomid + i)
                , str(t) + str(i)))
        time.sleep(1)

    time.sleep(60)

    handles = driver.window_handles
    for h in handles:
        driver.switch_to.window(h)
        driver.close()

    driver.quit()
    t_clock -= 1

if __name__ == '__main__':
    while True:
        if t_clock == 0:
            t_list = []
            for t in range(0, 2):
                t_th = threading.Thread(target=creat_web_client, args=(t, False))
                t_th.start()
                t_list.append(t_th)
        else:
            time.sleep(5)