"""2027 Spring Festival greeting drafts (#2343). Usage: make_spring_festival.py <repo> <outdir>"""
import sys, os, json
from PIL import Image, ImageDraw, ImageFont, ImageFilter
repo, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
FONT = f"{repo}/ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/Fonts/LioTravelSerifSC-Heavy.otf"
RES = f"{repo}/ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign"
_cheer = next(a for a in json.load(open(f"{RES}/assets.v1.json")) if a["id"] == "lio.sticker.cheer")
assert _cheer["kind"] == "sticker" and _cheer["approved_by"], "only lions JT approved go out"  # #2137 rule 7
LIO = f"{RES}/RedesignAssets.xcassets/Lio/{_cheer['asset']}.imageset/{_cheer['asset']}.png"
VERMILION, DEEP, PAPER, GOLD, INK = (0xC0,0x35,0x2B), (0x8E,0x1F,0x18), (0xFA,0xF6,0xEF), (0xD4,0xAE,0x5C), (0x1F,0x1A,0x15)
def font(px): return ImageFont.truetype(FONT, px)

def lion(height):
    im = Image.open(LIO).convert("RGBA")
    a = im.getchannel("A").point(lambda v: 0 if v < 16 else v)  # drop the faint haze around the sticker
    im.putalpha(a); im = im.crop(a.getbbox())
    return im.resize((round(im.width * height / im.height), height), Image.LANCZOS)

def fret_border(d, w, h, inset, step, color, width):
    """A plain key-fret (回纹) band drawn from straight segments: original geometry, no borrowed artwork."""
    d.rectangle((inset, inset, w - inset, h - inset), outline=color, width=width)
    d.rectangle((inset + step * 1.6, inset + step * 1.6, w - inset - step * 1.6, h - inset - step * 1.6), outline=color, width=max(2, width // 2))
    def motif(x, y, s, horizontal):
        pts = [(0,1),(0,0),(1,0),(1,.66),(.33,.66),(.33,.33),(.66,.33)]
        pts = [(x + (px if horizontal else py) * s, y + (py if horizontal else px) * s) for px, py in pts]
        d.line(pts, fill=color, width=max(2, width // 2), joint="curve")
    s = step
    n = int((w - 2 * inset - 2 * s) // (s * 1.25))
    off = (w - 2 * inset - n * s * 1.25) / 2
    for i in range(n):
        x = inset + off + i * s * 1.25
        motif(x, inset + s * .3, s, True); motif(x, h - inset - s * 1.3, s, True)
    n = int((h - 2 * inset - 2 * s) // (s * 1.25))
    off = (h - 2 * inset - n * s * 1.25) / 2
    for i in range(n):
        y = inset + off + i * s * 1.25
        motif(inset + s * .3, y, s, False); motif(w - inset - s * 1.3, y, s, False)

def background(w, h):
    bg = Image.new("RGB", (w, h), DEEP)
    glow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(glow).ellipse((-w * .3, h * .05, w * 1.3, h * 1.05), fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(w * .18))
    bg.paste(Image.new("RGB", (w, h), VERMILION), (0, 0), glow)
    d = ImageDraw.Draw(bg)
    fret_border(d, w, h, 40, 30, GOLD, 4)
    return bg, d

def centered(d, cx, y, text, f, fill, tracking=0):
    if tracking:
        widths = [d.textlength(c, font=f) for c in text]; total = sum(widths) + tracking * (len(text) - 1)
        x = cx - total / 2
        for c, cw in zip(text, widths): d.text((x, y), c, font=f, fill=fill); x += cw + tracking
    else:
        d.text((cx - d.textlength(text, font=f) / 2, y), text, font=f, fill=fill)

def seal(img, x, y, size, char):
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x, y, x + size, y + size), radius=size * .12, fill=PAPER)
    d.rounded_rectangle((x + size * .07, y + size * .07, x + size * .93, y + size * .93), radius=size * .08, outline=VERMILION, width=max(3, size // 28))
    f = font(int(size * .62)); bb = d.textbbox((0, 0), char, font=f)
    d.text((x + (size - (bb[2] - bb[0])) / 2 - bb[0], y + (size - (bb[3] - bb[1])) / 2 - bb[1]), char, font=f, fill=VERMILION)

COPY = {
    "zh": dict(head="新春快乐", sub="丁未羊年 · 2027 年 2 月 6 日", line="和 Lio 一起，在中国过个年", seal="福"),
    "en": dict(head="Happy Lunar New Year", sub="Year of the Goat · 6 February 2027", line="Celebrate it in China with Lio", seal="福"),
}

def tall(lang):
    w, h = 1080, 1920; c = COPY[lang]
    img, d = background(w, h)
    seal(img, w / 2 - 70, 150, 140, c["seal"])
    if lang == "zh": centered(d, w / 2, 350, c["head"], font(180), PAPER, tracking=16)
    else:
        centered(d, w / 2, 340, "Happy", font(140), PAPER); centered(d, w / 2, 510, "Lunar New Year", font(96), PAPER)
    centered(d, w / 2, 660, c["sub"], font(44), GOLD)
    disk_y = 1210; r = 370
    d.ellipse((w / 2 - r, disk_y - r, w / 2 + r, disk_y + r), fill=PAPER)
    d.ellipse((w / 2 - r + 22, disk_y - r + 22, w / 2 + r - 22, disk_y + r - 22), outline=GOLD, width=4)
    li = lion(700); img.paste(li, (int(w / 2 - li.width / 2), int(disk_y - li.height / 2 + 10)), li)
    centered(d, w / 2, 1650, c["line"], font(48), PAPER)
    centered(d, w / 2, 1725, "go2china.space", font(34), GOLD, tracking=4)
    return img

def square(lang):
    w = h = 1080; c = COPY[lang]
    img, d = background(w, h)
    cx, cy, r = 310, 560, 230
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=PAPER)
    d.ellipse((cx - r + 18, cy - r + 18, cx + r - 18, cy + r - 18), outline=GOLD, width=4)
    li = lion(420); img.paste(li, (int(cx - li.width / 2), int(cy - li.height / 2 + 8)), li)
    x = 590
    seal(img, x, 160, 100, c["seal"])
    if lang == "zh":
        for i, ch in enumerate(c["head"]): d.text((x + (i % 2) * 140, 300 + (i // 2) * 150), ch, font=font(128), fill=PAPER)
        d.text((x, 640), "丁未羊年", font=font(52), fill=GOLD); d.text((x, 710), "2027 年 2 月 6 日", font=font(38), fill=GOLD)
        d.text((x, 840), "和 Lio 一起，", font=font(32), fill=PAPER); d.text((x, 884), "在中国过个年", font=font(32), fill=PAPER)
    else:
        for i, t in enumerate(["Happy", "Lunar", "New Year"]): d.text((x, 300 + i * 92), t, font=font(76), fill=PAPER)
        d.text((x, 640), "Year of the Goat", font=font(42), fill=GOLD); d.text((x, 700), "6 February 2027", font=font(36), fill=GOLD)
        d.text((x, 840), "Celebrate it in China", font=font(30), fill=PAPER); d.text((x, 884), "with Lio", font=font(30), fill=PAPER)
    d.text((x, 940), "go2china.space", font=font(28), fill=GOLD)
    return img

for lang in ["zh", "en"]:
    tall(lang).save(f"{out}/2027-spring-festival--{lang}--1080x1920.png", optimize=True)
    square(lang).save(f"{out}/2027-spring-festival--{lang}--1080x1080.png", optimize=True)
print("done")
