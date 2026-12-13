"""在 Xvfb 裡開 Chromium 全螢幕顯示 overlay（headed，讓 ffmpeg x11grab 擷取）。"""
import os, sys, time
from playwright.sync_api import sync_playwright
url = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(headless=False, args=["--kiosk", "--window-position=0,0", "--window-size=1280,720",
                                                "--disable-infobars", "--noerrdialogs", "--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page(viewport={"width": 1280, "height": 720})
    pg.goto(url)
    while True:
        time.sleep(30)
