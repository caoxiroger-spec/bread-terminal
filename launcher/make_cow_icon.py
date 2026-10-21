"""纯标准库生成的「牛」图标 (cow.ico)。

无需 Pillow / 任何第三方依赖,直接用 Python 标准库绘制一头卡通奶牛头像,
并编码为 Windows .ico 文件。可作为桌面启动器的图标使用。

用法:
    python make_cow_icon.py            # 在当前目录生成 cow.ico
    python make_cow_icon.py out.ico    # 指定输出路径
"""
import struct
import os
import sys
import math

SIZE = 128


def new_canvas(w, h):
    """创建透明画布 (每像素 (r,g,b,a))。"""
    return [[(0, 0, 0, 0) for _ in range(w)] for _ in range(h)]


def set_px(img, x, y, color):
    if 0 <= y < len(img) and 0 <= x < len(img[0]):
        img[y][x] = color


def fill_ellipse(img, cx, cy, rx, ry, color):
    for y in range(int(cy - ry - 2), int(cy + ry + 3)):
        for x in range(int(cx - rx - 2), int(cx + rx + 3)):
            nx = (x - cx) / rx
            ny = (y - cy) / ry
            if nx * nx + ny * ny <= 1.0:
                set_px(img, x, y, color)


def fill_circle(img, cx, cy, r, color):
    fill_ellipse(img, cx, cy, r, r, color)


def _in_triangle(px, py, t):
    (x1, y1), (x2, y2), (x3, y3) = t
    d = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
    if d == 0:
        return False
    a = ((y2 - y3) * (px - x3) + (x3 - x2) * (py - y3)) / d
    b = ((y3 - y1) * (px - x3) + (x1 - x3) * (py - y3)) / d
    c = 1 - a - b
    return 0 <= a <= 1 and 0 <= b <= 1 and 0 <= c <= 1


def fill_triangle(img, t, color):
    (x1, y1), (x2, y2), (x3, y3) = t
    xs, ys = [x1, x2, x3], [y1, y2, y3]
    for y in range(int(min(ys)) - 1, int(max(ys)) + 2):
        for x in range(int(min(xs)) - 1, int(max(xs)) + 2):
            if _in_triangle(x, y, t):
                set_px(img, x, y, color)


def draw_cow(img=None):
    if img is None:
        img = new_canvas(SIZE, SIZE)

    PINK = (244, 182, 194, 255)
    TAN = (232, 214, 160, 255)
    WHITE = (247, 247, 245, 255)
    SPOT = (42, 42, 48, 255)
    EYE = (30, 30, 34, 255)
    GLASS = (255, 255, 255, 255)
    MUZZLE = (243, 169, 187, 255)
    NOSTRIL = (120, 80, 92, 255)
    MOUTH = (120, 70, 82, 255)

    # 耳朵 (在头后面)
    fill_triangle(img, [(18, 54), (46, 34), (48, 66)], PINK)
    fill_triangle(img, [(110, 54), (82, 34), (80, 66)], PINK)

    # 牛角
    fill_triangle(img, [(50, 36), (60, 14), (67, 36)], TAN)
    fill_triangle(img, [(78, 36), (68, 14), (61, 36)], TAN)

    # 头 (白色)
    fill_ellipse(img, 64, 70, 42, 38, WHITE)

    # 黑色斑块 (奶牛花纹)
    fill_ellipse(img, 47, 50, 13, 11, SPOT)
    fill_ellipse(img, 85, 52, 12, 10, SPOT)
    fill_ellipse(img, 64, 43, 9, 7, SPOT)

    # 眼睛
    fill_circle(img, 50, 62, 6, EYE)
    fill_circle(img, 78, 62, 6, EYE)
    fill_circle(img, 52, 60, 2, GLASS)
    fill_circle(img, 80, 60, 2, GLASS)

    # 口鼻 (粉色)
    fill_ellipse(img, 64, 92, 22, 14, MUZZLE)
    # 鼻孔
    fill_ellipse(img, 56, 92, 4, 6, NOSTRIL)
    fill_ellipse(img, 72, 92, 4, 6, NOSTRIL)
    # 微笑嘴
    for x in range(54, 75):
        dx = x - 64
        y = int(99 + 0.05 * dx * dx)
        set_px(img, x, y, MOUTH)
        set_px(img, x, y + 1, MOUTH)

    return img


def write_ico(path, img, size=SIZE):
    w = h = size
    xor = bytearray()
    # XOR 掩码: 自底向上, BGRA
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
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "cow.ico")
    img = draw_cow()
    write_ico(out, img)
    print(f"牛图标已生成: {out} ({SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
