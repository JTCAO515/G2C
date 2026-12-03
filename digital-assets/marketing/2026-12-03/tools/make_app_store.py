"""App Store screenshot drafts from real simulator screens (#2343). Usage: make_app_store.py <repo> <rawdir> <outdir>
rawdir holds iPhone 17 Pro Max (1320x2868) screenshots named s<N>-<screen>-<en|zh-Hans>.png."""
import sys, os
from PIL import Image, ImageDraw, ImageFont, ImageFilter
repo, raw, out = sys.argv[1], sys.argv[2], sys.argv[3]
FONT = f"{repo}/ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/Fonts/LioTravelSerifSC-Heavy.otf"
PAPER, INK, MUTED, VERMILION, LINE = (0xFA,0xF6,0xEF), (0x1F,0x1A,0x15), (0x6E,0x65,0x5C), (0xC0,0x35,0x2B), (0xE6,0xDE,0xD3)
FRAMES = [  # raw screen, English headline / sub, Chinese headline / sub
    ("s1-chat", ("Tell Lio where", "you're headed"), "City, days, what you enjoy: Lio plans each day.",
                ("告诉 Lio", "你想去哪儿"), "城市、天数、喜好，Lio 帮你排好每一天"),
    ("s2-before", ("Ready before", "you land"), "Visa, arrival, hotel: one checklist that keeps up.",
                  ("落地之前", "样样备好"), "签证、入境、酒店，一张清单跟着你走"),
    ("s3-china", ("Know what's next,", "every day"), "Your trip day by day, with the next stop on top.",
                 ("今天下一站", "一眼就知道"), "按天排好的行程，下一站放在最上面"),
    ("s4-tools", ("Get around, eat,", "talk and pay"), "The tools you need in China, ready when you are.",
                 ("出行、吃饭", "沟通、付款"), "在中国用得上的工具，按场景放好"),
]
W, H = 1320, 2868
def font(px): return ImageFont.truetype(FONT, px)

def compose(screen, lines, sub, lang):
    img = Image.new("RGB", (W, H), PAPER); d = ImageDraw.Draw(img)
    d.rounded_rectangle((110, 150, 190, 162), radius=6, fill=VERMILION)
    size = 112 if lang == "zh-Hans" else 104
    for i, t in enumerate(lines): d.text((110, 200 + i * (size + 22)), t, font=font(size), fill=INK)
    d.text((110, 200 + 2 * (size + 22) + 40), sub, font=font(42 if lang == "zh-Hans" else 40), fill=MUTED)
    shot = Image.open(f"{raw}/{screen}-{lang}.png").convert("RGB"); assert shot.size == (W, H), shot.size
    top, bottom = 720, 90
    h = H - top - bottom; w = round(shot.width * h / shot.height); shot = shot.resize((w, h), Image.LANCZOS)
    x = (W - w) // 2; r = 70
    shadow = Image.new("L", (W, H), 0); ImageDraw.Draw(shadow).rounded_rectangle((x, top + 16, x + w, top + h + 16), radius=r, fill=70)
    img.paste(Image.new("RGB", (W, H), (0xC9, 0xBF, 0xB2)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(28)))
    mask = Image.new("L", (w, h), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    img.paste(shot, (x, top), mask)
    d.rounded_rectangle((x, top, x + w, top + h), radius=r, outline=LINE, width=3)
    return img

def six_five(img):  # Apple's 6.5" slot takes 1284 x 2778
    s = img.resize((1284, round(H * 1284 / W)), Image.LANCZOS); extra = s.height - 2778
    return s.crop((0, extra // 2, 1284, extra // 2 + 2778))

for n, (screen, en_lines, en_sub, zh_lines, zh_sub) in enumerate(FRAMES, 1):
    for lang, lines, sub in (("en", en_lines, en_sub), ("zh-Hans", zh_lines, zh_sub)):
        img = compose(screen, lines, sub, lang); tag = "zh" if lang == "zh-Hans" else "en"
        for size, im in (("6.9", img), ("6.5", six_five(img))):
            path = f"{out}/{size}in/{tag}/{n:02d}-{screen.split('-', 1)[1]}.jpg"  # App Store takes JPEG; a third of the PNG
            os.makedirs(os.path.dirname(path), exist_ok=True); im.save(path, quality=90, optimize=True, subsampling=0)
print("done")
