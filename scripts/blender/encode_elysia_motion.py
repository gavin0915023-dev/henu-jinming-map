"""Encode actual turntable frames with one palette, keeping the camera still."""
from pathlib import Path
import sys
from PIL import Image

folder, target, fps = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
paths = sorted(folder.glob('*.png'))
if len(paths) != 5*fps:
    raise ValueError('The idle preview must contain one complete five-second cycle.')
with Image.open(paths[0]) as first:
    width, height = first.size
sample = Image.new('RGB',(width//2*5,height//2))
for i,path in enumerate(paths[::fps]):
    with Image.open(path) as im:
        sample.paste(im.convert('RGB').resize((width//2,height//2),Image.Resampling.LANCZOS),(i*(width//2),0))
palette = sample.quantize(256)
images = []
for path in paths:
    with Image.open(path) as im:
        images.append(im.convert('RGB').quantize(palette=palette,dither=Image.Dither.NONE))
delays = [10*(round((i+1)*100/fps)-round(i*100/fps)) for i in range(len(paths))]
images[0].save(target,save_all=True,append_images=images[1:],duration=delays,loop=0,optimize=True)
with Image.open(target) as gif:
    total=0
    for i in range(gif.n_frames):
        gif.seek(i)
        total+=gif.info['duration']
    assert total==5000 and gif.n_frames>1 and gif.info['loop']==0
    print(f'{gif.n_frames} rendered GIF frames, {total} ms, {target.stat().st_size:,} bytes')
