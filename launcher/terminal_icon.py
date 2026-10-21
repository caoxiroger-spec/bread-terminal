"""纯标准库生成的终端风格图标 (terminal.ico)。

无需 Pillow,直接绘制一个深色圆角矩形终端窗口,内有 `>_` 提示符与扫描线效果。
"""
import struct
import os
import sys
import math

SIZE = 128


def new_canvas(w, h):
    return [[(0, 0, 0, 0) for _ in range(w)] for _ in range(h)]


def set_px(img, x, y, color):
    if 0 <= y < len(img) and 0 <= x < len(img[0]):
        img[y][x] = color


def fill_rect(img, x0, y0, x1, y1, color):
    for y in range(max(0, y0), min(len(img), y1 + 1)):
        for x in range(max(0, x0), min(len(img[0]), x1 + 1)):
            img[y][x] = color


def fill_rounded_rect(img, x0, y0, x1, y1, r, color):
    for y in range(max(0, y0), min(len(img), y1 + 1)):
        for x in range(max(0, x0), min(len(img[0]), x1 + 1)):
            in_x = x0 + r <= x <= x1 - r
            in_y = y0 + r <= y <= y1 - r
            if in_x or in_y:
                set_px(img, x, y, color)
                continue
            # 圆角:检查是否在四个角圆内
            cx = x0 + r if x < x0 + r else x1 - r
            cy = y0 + r if y < y0 + r else y1 - r
            dx = x - cx
            dy = y - cy
            if dx * dx + dy * dy <= r * r:
                set_px(img, x, y, color)


def draw_line(img, x0, y0, x1, y1, color, thickness=1):
    steps = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(steps + 1):
        t = i / steps
        x = int(x0 + (x1 - x0) * t)
        y = int(y0 + (y1 - y0) * t)
        for dy in range(-(thickness // 2), thickness // 2 + 1):
            for dx in range(-(thickness // 2), thickness // 2 + 1):
                set_px(img, x + dx, y + dy, color)


def draw_terminal_icon(img=None):
    if img is None:
        img = new_canvas(SIZE, SIZE)

    BG = (11, 15, 20, 255)
    PANEL = (18, 26, 34, 255)
    ACCENT = (78, 161, 255, 255)
    GREEN = (57, 217, 138, 255)
    MUTED = (125, 141, 160, 255)
    WHITE = (215, 227, 238, 255)

    # 背景圆角卡片
    pad = 10
    fill_rounded_rect(img, pad, pad, SIZE - pad, SIZE - pad, 18, PANEL)
    # 外描边
    for t in range(2):
        o = pad + t
        draw_line(img, o + 12, o, SIZE - o - 12, o, ACCENT, 1)
        draw_line(img, o, o + 12, o, SIZE - o - 12, ACCENT, 1)
        draw_line(img, SIZE - o, o + 12, SIZE - o, SIZE - o - 12, ACCENT, 1)
        draw_line(img, o + 12, SIZE - o, SIZE - o - 12, SIZE - o, ACCENT, 1)

    # 顶部状态点
    dot_r = 4
    dot_y = pad + 18
    for i, col in enumerate([(255, 107, 107, 255), (245, 181, 68, 255), (57, 217, 138, 255)]):
        cx = pad + 22 + i * 14
        for dy in range(-dot_r, dot_r + 1):
            for dx in range(-dot_r, dot_r + 1):
                if dx * dx + dy * dy <= dot_r * dot_r:
                    set_px(img, cx + dx, dot_y + dy, col)

    # 提示符 >_
    y_mid = SIZE // 2 + 4
    # >
    x0 = pad + 30
    draw_line(img, x0, y_mid - 14, x0 + 14, y_mid, ACCENT, 3)
    draw_line(img, x0, y_mid + 14, x0 + 14, y_mid, ACCENT, 3)
    # _
    draw_line(img, x0 + 22, y_mid + 14, x0 + 50, y_mid + 14, GREEN, 3)

    # 底部扫描线
    scan_y = SIZE - pad - 18
    draw_line(img, pad + 16, scan_y, SIZE - pad - 16, scan_y, (*MUTED[:3], 80), 2)

    return img


def write_ico(path, img, size=SIZE):
    w = h = size
    xor = bytearray()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            r, g, b, a = img[y][x]
            xor += bytes((b, g, r, a))
    xor = bytes(xor)
    and_row = ((w + 31) // 32) * 4
    andmask = b"\x00" * (and_row * h)
    size_image = len(xor) + len(andmask)
    dib = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, size_image, 0, 0, 0, 0)
    image = dib + xor + andmask
    icon_dir = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(image), 6 + 16)
    with open(path, "wb") as f:
        f.write(icon_dir)
        f.write(entry)
        f.write(image)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "terminal.ico")
    img = draw_terminal_icon()
    write_ico(out, img)
    print(f"终端图标已生成: {out} ({SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
