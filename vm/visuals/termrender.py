from PIL import Image, ImageDraw, ImageFont
import textwrap
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"; FONTB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
C = dict(fg=(212,212,212), dim=(130,130,130), green=(95,200,110), red=(240,95,95), yellow=(235,200,90), blue=(110,170,240), cyan=(90,200,210), bg=(24,26,31), bar=(48,50,58), head=(255,255,255))
def wrap(lines, cols):
    out = []
    for t, c in lines:
        if len(t) <= cols: out.append((t, c)); continue
        ind = len(t) - len(t.lstrip()); w = textwrap.wrap(t, cols, subsequent_indent=" " * (ind + 4), break_long_words=True, break_on_hyphens=False)
        out += [(x, c) for x in w]
    return out
def panel(draw, x0, y0, width, lines, size, title=None, title_color="head"):
    f = ImageFont.truetype(FONT, size); fb = ImageFont.truetype(FONTB, size)
    cw = f.getlength("M"); lh = int(size * 1.4); cols = int((width - 24) / cw)
    y = y0
    if title: draw.text((x0 + 12, y), title, font=fb, fill=C[title_color]); y += lh + 4
    for t, c in wrap(lines, cols):
        draw.text((x0 + 12, y), t, font=(fb if c == "head" else f), fill=C[c]); y += lh
    return y
def measure(lines, size, width, title=None):
    f = ImageFont.truetype(FONT, size); cw = f.getlength("M"); lh = int(size * 1.4); cols = int((width - 24) / cw)
    return (len(wrap(lines, cols)) + (1 if title else 0)) * lh + (4 if title else 0)
def render(path, width, panels, size=15, title="", gap=0):
    """panels: list of (title, title_color, lines). Laid out side by side if >1."""
    n = len(panels); pw = (width - gap * (n - 1)) // n
    hs = [measure(p[2], size, pw, p[0]) for p in panels]; H = max(hs) + 70
    img = Image.new("RGB", (width, H), C["bg"]); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 34], fill=C["bar"])
    for i, col in enumerate([(240, 95, 95), (235, 200, 90), (95, 200, 110)]): d.ellipse([14 + i * 22, 11, 26 + i * 22, 23], fill=col)
    d.text((width // 2 - len(title) * 4, 9), title, font=ImageFont.truetype(FONT, 13), fill=C["dim"])
    for i, (t, tc, lines) in enumerate(panels):
        x0 = i * (pw + gap)
        if i: d.line([x0 - gap // 2, 44, x0 - gap // 2, H - 10], fill=C["bar"], width=2)
        panel(d, x0, 46, pw, lines, size, t, tc)
    img.save(path); return img.size
