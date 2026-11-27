#!/usr/bin/env python3
"""Approximate Signal Path at the player's native screen size from a built tree."""
import os, sys
from PIL import Image, ImageDraw, ImageFont

work, out = sys.argv[1:3]
raw = os.path.join(work, 'rootfs/release/assets/default/raw')
fontfile = os.path.join(raw, 'fonts/default.ttf')
font = lambda n: ImageFont.truetype(fontfile, n)
im = Image.new('RGB', (320, 480), '#152019')
d = ImageDraw.Draw(im)
back = Image.open(os.path.join(raw, 'images/xx/ah_nav_back.png')).convert('RGBA')
im.paste(back, (8, 4), back)
d.text((62, 12), 'Signal Path', font=font(21), fill='white')
cover = Image.open(os.path.join(raw, 'images/xx/random_cover0.png')).convert('RGB').resize((42, 42))
im.paste(cover, (16, 60))
d.text((72, 58), 'Midnight Letters', font=font(18), fill='white')
d.text((72, 80), 'The Quiet Hours', font=font(14), fill='#AAAAAA')
for y, icon, label, val in ((116, 'pod_ic_folders', 'SOURCE', 'Local file'), (181, 'pod_ic_songs', 'FORMAT', 'FLAC 24-bit 96000 Hz'),
                             (246, 'pod_ic_eq', 'SETTINGS', 'EQ Off Crossfeed Off'), (311, 'pod_ic_output', 'OUTPUT', 'USB Audio')):
    d.rounded_rectangle((68, y, 304, y + 55), radius=8, fill='#223426')
    d.text((80, y + 4), label, font=font(12), fill='#AAAAAA')
    d.text((80, y + 25), val, font=font(14 if y == 246 else 17), fill='white')
d.rectangle((39, 133, 40, 332), fill='#53D88C')
for y, icon in ((132, 'pod_ic_folders'), (197, 'pod_ic_songs'), (262, 'pod_ic_eq'), (327, 'pod_ic_output')):
    d.ellipse((22, y - 6, 57, y + 29), fill='#29443A')
    img = Image.open(os.path.join(raw, 'images/xx', icon + '.png')).convert('RGBA')
    im.paste(img, (28, y), img)
d.ellipse((36, 230, 43, 237), fill='#53D88C')
d.text((72, 400), 'Playing  Mono Off  Fade Off', font=font(14), fill='white')
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
im.save(out)
