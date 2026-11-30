"""Build media/demo.gif: crossfade through real GUI panel screenshots, framed in the house style."""
import subprocess, os, shutil
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1200, 640
BG0, BG1 = (10, 10, 11), (26, 20, 14)
GOLD, CREAM, MUTED = (217, 170, 85), (243, 235, 221), (165, 154, 136)
LATO = '/usr/share/fonts/truetype/lato/Lato-{}.ttf'
f_kick = ImageFont.truetype(LATO.format('Bold'), 15)
f_title = ImageFont.truetype(LATO.format('Black'), 30)
f_sub = ImageFont.truetype(LATO.format('Regular'), 18)

PANELS = [
    ('shots/activity.png', '01', 'MESSAGES OVER TIME', 'Chat volume (blue) and ad / self-promo share (orange), 5-minute intervals'),
    ('shots/overlay.png', '02', 'ORGANIC VS AUTOMATED', 'Accounts with suspicion score 3+ in red, everyone else in blue'),
    ('shots/authors.png', '03', 'AUTHOR ANALYTICS', 'Short, fast, repeated, low-variety messages rank an account higher'),
    ('shots/top.png', '04', 'TOP MESSAGES', 'Most repeated lines; click one to see who said it'),
    ('shots/wordcloud.png', '05', 'WORD CLOUD', 'The whole replay in one picture'),
]


def backdrop():
    im = Image.new('RGB', (W, H), BG0)
    grad = Image.linear_gradient('L').rotate(90).resize((W, H)).transpose(Image.FLIP_LEFT_RIGHT)
    im = Image.composite(Image.new('RGB', (W, H), BG1), im, grad)
    mask = Image.new('L', (W, H), 0)
    ImageDraw.Draw(mask).ellipse((650, 100, 1350, 700), fill=110)
    mask = mask.filter(ImageFilter.GaussianBlur(120))
    im.paste(Image.new('RGB', (W, H), (48, 36, 24)), (0, 0), mask)
    return im


def frame(path, num, title, sub):
    im = backdrop()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), 22, outline=(43, 36, 28), width=2)
    d.text((48, 34), f'YTLSBAT  ·  GUI  ·  {num} / 05', font=f_kick, fill=GOLD, spacing=4)
    d.text((48, 58), title, font=f_title, fill=CREAM)
    d.line((48, 100, 330, 100), fill=GOLD, width=2)
    d.text((48, 110), sub, font=f_sub, fill=MUTED)
    shot = Image.open(path).convert('RGB')
    box_w, box_h = W - 96, H - 170
    s = min(box_w / shot.width, box_h / shot.height)
    shot = shot.resize((int(shot.width * s), int(shot.height * s)), Image.LANCZOS)
    x, y = 48 + (box_w - shot.width) // 2, 146 + (box_h - shot.height) // 2
    mask = Image.new('L', shot.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, shot.width - 1, shot.height - 1), 12, fill=255)
    im.paste(shot, (x, y), mask)
    d.rounded_rectangle((x - 1, y - 1, x + shot.width, y + shot.height), 12, outline=(58, 49, 39), width=2)
    return im


os.makedirs('gifframes', exist_ok=True)
for f in os.listdir('gifframes'):
    os.remove(os.path.join('gifframes', f))
frames = [frame(*p) for p in PANELS]
frames[0].save('assets/gui-first-frame.png')
FPS, HOLD, FADE = 15, 3.0, 0.6
n = 0
for i, fr in enumerate(frames):
    nxt = frames[(i + 1) % len(frames)]
    for _ in range(int(HOLD * FPS)):
        fr.save(f'gifframes/{n:05d}.png'); n += 1
    steps = int(FADE * FPS)
    for k in range(1, steps + 1):
        Image.blend(fr, nxt, k / steps).save(f'gifframes/{n:05d}.png'); n += 1

subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', str(FPS), '-i', 'gifframes/%05d.png',
                '-vf', 'scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle',
                '-loop', '0', 'assets/demo.gif'], check=True)
print('frames', n, 'size', os.path.getsize('assets/demo.gif') // 1024, 'KB')
