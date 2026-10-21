from PIL import Image
import glob, os

os.chdir(os.path.dirname(os.path.abspath(__file__)))
src = glob.glob('A_cute_side_profile_portrait_o_*.png')
if not src:
    raise FileNotFoundError('generated portrait png not found')

src = sorted(src)[-1]
img = Image.open(src).convert('RGBA')

sizes = [(16,16), (32,32), (48,48), (64,64), (128,128), (256,256)]
imgs = [img.resize(s, Image.Resampling.LANCZOS) for s in sizes]
imgs[0].save('dog.ico', format='ICO', sizes=sizes, append_images=imgs[1:])
print('saved dog.ico with sizes:', sizes)

img.save('dog.png')
print('saved dog.png', img.size)
