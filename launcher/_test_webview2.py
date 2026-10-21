import threading
import time
import sys

LOG = r"c:\Users\htlh\CodeBuddy\20260820121955\launcher\_wv2.log"


def log(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))


log("start import webview")
try:
    import webview
    log("webview imported")
except Exception as e:
    log("import webview FAILED: %r" % e)
    sys.exit(1)

html = '<html><body style="background:#0b0f14;color:#39d98a;font-family:sans-serif"><h2>pywebview OK</h2></body></html>'
with open(r"c:\Users\htlh\CodeBuddy\20260820121955\launcher\_wv2_test.html", "w", encoding="utf-8") as f:
    f.write(html)
log("html written")


def done():
    log("done() called, will destroy in 3s")
    time.sleep(3)
    log("destroy_window")
    webview.destroy_window()


log("create_window ...")
win = webview.create_window("webview test", r"c:\Users\htlh\CodeBuddy\20260820121955\launcher\_wv2_test.html", width=640, height=420)
log("window created: %s" % win)

log("start() with edgechromium ...")
try:
    webview.start(done, icon=r"c:\Users\htlh\CodeBuddy\20260820121955\launcher\app.ico", gui="edgechromium")
    log("start returned normally")
except Exception as e:
    log("start RAISED: %r" % e)

log("script end")
