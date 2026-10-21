import io, sys, re

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

f = r"D:/Users/htlh/AppData/Local/Programs/CodeBuddy CN/resources/app/out/codebuddy/main.js"
with open(f, encoding="utf-8", errors="replace") as fh:
    c = fh.read()

for pat in ["getRecentlyOpened", "RecentlyOpened", "recentlyOpened"]:
    print("########", pat, c.count(pat))
    for m in list(re.finditer(re.escape(pat), c)):
        i = m.start()
        if i > 42900000 and i < 43000000:
            print("  ---- idx", i)
            print("  " + c[max(0, i-600):i+600].replace("\n", "\\n"))
            print()
