"""把小狗照片裁成圆形头像,生成多尺寸 app.ico 和 dog_circle.png。"""
from PIL import Image, ImageDraw
import os

os.chdir(os.path.dirname(os.path.abspath(__file__)))

src = Image.open("dog.jpg").convert("RGBA")
side = min(src.size)
left = (src.width - side) // 2
top = (src.height - side) // 2
square = src.crop((left, top, left + side, top + side))

# 圆形 mask
mask = Image.new("L", (side, side), 0)
ImageDraw.Draw(mask).ellipse((0, 0, side, side), fill=255)
circle = square.copy()
circle.putalpha(mask)

circle.save("dog_circle.png")
print("saved dog_circle.png", circle.size)

# 多尺寸 ICO
sizes = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
imgs = [circle.resize(s, Image.Resampling.LANCZOS) for s in sizes]
imgs[0].save("app.ico", format="ICO", sizes=sizes, append_images=imgs[1:])
print("saved app.ico (circular)")
