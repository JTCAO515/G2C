"""Lio sticker-pack drafts from the 12 approved pose stickers (#2343). Usage: make_stickers.py <repo> <outdir>"""
import sys, os, json
from PIL import Image, ImageDraw, ImageFont
repo, out = sys.argv[1], sys.argv[2]
RES = f"{repo}/ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign"
FONT = f"{RES}/Fonts/LioTravelSerifSC-Heavy.otf"
assets = {a["id"]: a for a in json.load(open(f"{RES}/assets.v1.json"))}
POSES = [  # id, WeChat meaning (≤4 字), English label
    ("hello", "你好", "Hello"), ("think", "想想", "Hmm"), ("found", "找到了", "Found it"), ("stamp", "盖章", "Stamped"),
    ("oops", "哎呀", "Oops"), ("sleep", "睡了", "Night night"), ("eat", "开吃", "Let's eat"), ("walk", "出发", "Off we go"),
    ("photo", "拍一张", "Say cheese"), ("cheer", "耶", "Yay"), ("night", "夜游", "Night out"), ("rain", "下雨了", "Rainy day")]

def load(asset_id):
    a = assets[asset_id]; assert a["kind"] == "sticker" and a["approved_by"], asset_id
    im = Image.open(f"{RES}/RedesignAssets.xcassets/Lio/{a['asset']}.imageset/{a['asset']}.png").convert("RGBA")
    alpha = im.getchannel("A").point(lambda v: 0 if v < 16 else v); im.putalpha(alpha)
    return im.crop(alpha.getbbox())

def fit(im, side, margin=.06):
    inner = round(side * (1 - 2 * margin)); s = inner / max(im.size)
    small = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(small, ((side - small.width) // 2, (side - small.height) // 2), small); return canvas

def save(im, path):
    os.makedirs(os.path.dirname(path), exist_ok=True); im.save(path, optimize=True)
    assert os.path.getsize(path) < 500_000, path

rows = []
for i, (pose, zh, en) in enumerate(POSES, 1):
    im = load(f"lio.sticker.{pose}"); n = f"{i:02d}-{pose}"
    save(fit(im, 240), f"{out}/wechat/main/{n}.png"); save(fit(im, 120), f"{out}/wechat/thumb/{n}.png")
    save(fit(im, 408), f"{out}/imessage/{n}.png")
    rows.append((n, zh, en))
save(fit(load("lio.sticker.hello"), 240), f"{out}/wechat/cover-240.png")
save(fit(load("lio.eyes.smile"), 50, margin=0), f"{out}/wechat/icon-50.png")
banner = Image.new("RGB", (750, 400), (0xC0, 0x35, 0x2B)); d = ImageDraw.Draw(banner)
for k, pose in enumerate(["hello", "eat", "photo", "cheer"]):
    s = fit(load(f"lio.sticker.{pose}"), 210, margin=.02); banner.paste(s, (20 + k * 180, 160), s)
d.text((40, 40), "Lio 醒狮", font=ImageFont.truetype(FONT, 64), fill=(0xFA, 0xF6, 0xEF))
d.text((44, 118), "Lio the lion · go2china.space", font=ImageFont.truetype(FONT, 28), fill=(0xD4, 0xAE, 0x5C))
save(banner, f"{out}/wechat/banner-750x400.png")
# contact sheet for review, not for submission
sheet = Image.new("RGB", (6 * 220, 2 * 270), (0xFA, 0xF6, 0xEF)); d = ImageDraw.Draw(sheet); f = ImageFont.truetype(FONT, 22)
for k, (n, zh, en) in enumerate(rows):
    x, y = (k % 6) * 220, (k // 6) * 270
    s = Image.open(f"{out}/wechat/main/{n}.png"); s = s.resize((200, 200)); sheet.paste(s, (x + 10, y + 10), s)
    d.text((x + 110 - d.textlength(f"{zh} · {en}", font=f) / 2, y + 220), f"{zh} · {en}", font=f, fill=(0x1F, 0x1A, 0x15))
save(sheet, f"{out}/contact-sheet.png")
with open(f"{out}/labels.tsv", "w") as t:
    t.write("file\tmeaning_zh\tlabel_en\n"); [t.write(f"{n}.png\t{zh}\t{en}\n") for n, zh, en in rows]
print("done", len(rows))
