import threading, time
import webview

html = '<html><body style="background:#0b0f14;color:#39d98a;font-family:sans-serif"><h2>pywebview OK</h2></body></html>'
with open("_webview_test.html", "w", encoding="utf-8") as f:
    f.write(html)

win = webview.create_window("webview test", "_webview_test.html", width=640, height=420)


def done():
    time.sleep(3)
    webview.destroy_window()


webview.start(done, icon="app.ico", gui="edgechromium")
print("webview exited OK")
