from PIL import Image, ImageDraw
S = 2048  # draw large, then downscale for smooth edges

def lerp(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def background(dark):
    top, bot = ((17, 24, 39), (30, 41, 89)) if dark else ((37, 99, 235), (14, 165, 233))
    img = Image.new("RGBA", (S, S))
    px = img.load()
    for y in range(S):
        c = lerp(top, bot, y / S)
        for x in range(S):
            px[x, y] = (*c, 255)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * 0.22), fill=255)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out

def draw(dark=False):
    img = background(dark)
    d = ImageDraw.Draw(img)
    white = (255, 255, 255, 255)
    # TV: screen with thick rounded bezel, stand
    d.rounded_rectangle((260, 440, 1620, 1240), radius=110, outline=white, width=64, fill=((6, 10, 24, 255) if dark else (10, 36, 110, 255)))
    d.rounded_rectangle((820, 1240, 1060, 1330), radius=20, fill=white)
    d.rounded_rectangle((640, 1320, 1240, 1400), radius=40, fill=white)
    # signal waves coming from the remote towards the TV
    for r, a in ((190, 255), (310, 190), (430, 120)):
        box = (1330 - r, 1130 - r, 1330 + r, 1130 + r)
        d.arc(box, start=195, end=255, fill=(125, 211, 252, a), width=36)
    # the remote: slim rounded body in front of the TV (bottom right)
    rx0, ry0, rx1, ry1 = 1280, 760, 1640, 1700
    d.rounded_rectangle((rx0 + 18, ry0 + 26, rx1 + 18, ry1 + 26), radius=150, fill=(0, 0, 0, 70))  # shadow
    d.rounded_rectangle((rx0, ry0, rx1, ry1), radius=150, fill=(236, 240, 247, 255), outline=(15, 23, 42, 255), width=26)
    cx = (rx0 + rx1) // 2
    d.ellipse((cx - 118, 840, cx + 118, 1076), fill=(15, 23, 42, 255))          # touch surface
    d.ellipse((cx - 44, 918, cx + 44, 1006), fill=(148, 163, 184, 255))
    d.ellipse((cx - 98, 1160, cx - 22, 1236), fill=(15, 23, 42, 255))           # back
    d.ellipse((cx + 22, 1160, cx + 98, 1236), fill=(15, 23, 42, 255))           # TV
    d.ellipse((cx - 98, 1290, cx - 22, 1366), fill=(15, 23, 42, 255))           # play
    d.ellipse((cx + 22, 1290, cx + 98, 1366), fill=(15, 23, 42, 255))           # mute
    d.rounded_rectangle((cx - 28, 1440, cx + 28, 1600), radius=26, fill=(15, 23, 42, 255))  # volume
    return img

base = "custom_components/fake_apple_tv/brand/"
for dark, prefix in ((False, ""), (True, "dark_")):
    big = draw(dark)
    big.resize((512, 512), Image.LANCZOS).save(f"{base}{prefix}icon@2x.png")
    big.resize((256, 256), Image.LANCZOS).save(f"{base}{prefix}icon.png")
print("ok")
