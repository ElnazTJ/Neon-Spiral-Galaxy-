import base64
import struct
import zlib
import tkinter as tk
import turtle
import colorsys
import math
import random
import time

random.seed(7)

TILT = 0.45          # Initial viewing tilt angle
DENSITY = 1.0        # Use 0.6 on slower systems, or 1.4 on stronger hardware
FORM_TIME = 7.0      # Galaxy formation duration in seconds
DRAG_SPEED = 0.008   # Mouse drag rotation sensitivity
BG = (0.012, 0.012, 0.043)

screen = turtle.Screen()
screen.setup(960, 640)
screen.bgcolor("#03030b")
screen.title("Neon Spiral Galaxy")
screen.tracer(0, 0)
cv = screen.getcanvas()   # Work directly on the canvas for speed (items are moved in place)

# (hue_start, hue_span, dust_hue)
PALETTES = [
    (0.13, 0.55, 0.72),    # 1. Gold -> pink -> purple/blue
    (0.94, 0.34, 0.78),    # 2. Magenta/rose -> violet -> deep blue
    (0.56, -0.20, 0.64),   # 3. Cyan -> blue -> lilac/purple
]
palette_idx = 0


# ---------------------------------------------------------------- helpers
def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def hsv(h, s=0.8, v=1.0):
    return colorsys.hsv_to_rgb(h % 1.0, clamp(s), clamp(v))


def mix(a, b, t):
    t = clamp(t)
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def hexc(c):
    return "#%02x%02x%02x" % tuple(int(clamp(v) * 255) for v in c)


def ease_out(x):
    return 1 - (1 - x) ** 3


def ease_io(x):
    return x * x * (3 - 2 * x)


def oval(fill, **kw):
    return cv.create_oval(0, 0, 0, 0, fill=hexc(fill), outline="", state="hidden", tags="g", **kw)


def _png_b64(w, h, rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return base64.b64encode(png).decode()


def sprite(size, color_fn, alpha_fn):
    """Circular image with real alpha (smooth gradient) for soft glow without hard edges"""
    R = size / 2
    rows = []
    for j in range(size):
        row = bytearray()
        for i in range(size):
            d = math.hypot(i + 0.5 - R, j + 0.5 - R) / R
            if d >= 1:
                row += b"\x00\x00\x00\x00"
            else:
                c = color_fn(d)
                row += bytes((int(clamp(c[0]) * 255), int(clamp(c[1]) * 255),
                              int(clamp(c[2]) * 255), int(clamp(alpha_fn(d)) * 255)))
        rows.append(row)
    return tk.PhotoImage(master=cv, data=_png_b64(size, size, rows))


def glow_sprite(size, col, peak, power):
    return sprite(size, lambda d: col, lambda d: peak * (1 - d) ** power)


def timg(img):
    return cv.create_image(0, 0, image=img, state="hidden", tags="g")


def place(item, x, y, rx, ry=None):
    ry = rx if ry is None else ry
    cv.coords(item, x - rx, -y - ry, x + rx, -y + ry)   # Canvas y-axis is inverted


# ---------------------------------------------------------------- 3D view (rotation matrices)
def matmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def rot_x(b):
    c, s = math.cos(b), math.sin(b)
    return [[1, 0, 0], [0, c, -s], [0, s, c]]


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def initial_view():
    # Same initial viewing angle: slightly tilted and rotated
    return matmul(rot_z(TILT), rot_x(math.acos(0.55)))


VIEW = {"M": initial_view(), "zoom": 1.0, "zt": 1.0, "vx": 0.0, "vy": 0.0,
        "drag": False, "moved": False, "px": 0, "py": 0}
PERSP = 1800.0


def turn(dx, dy):
    """dx, dy in pixels; rotate around the display axes"""
    R = matmul(rot_x(dy * DRAG_SPEED), rot_y(dx * DRAG_SPEED))
    VIEW["M"] = matmul(R, VIEW["M"])


# ---------------------------------------------------------------- state
stars, dust, pts, halos, sparks = [], [], [], [], []
IMGS = []
CORE = {"item": None, "imgs": [], "idx": -1}
rot = 0.0
phase = 0.0
t0 = time.time()
last = time.time()
frame = 0


# ---------------------------------------------------------------- build
def build():
    global stars, dust, pts, halos, sparks, t0, rot
    cv.delete("g")
    IMGS.clear()
    stars, dust, pts, halos, sparks = [], [], [], [], []
    rot = 0.0
    t0 = time.time()

    hue_start, hue_span, dust_hue = PALETTES[palette_idx]
    arm_n = int(300 * DENSITY)
    num_arms = 4

    # --- Background stars
    for _ in range(int(170 * DENSITY)):
        x, y = random.randint(-470, 470), random.randint(-310, 310)
        tint = hsv(random.choice([0.6, 0.62, 0.08, 0.95]), random.uniform(0.05, 0.3), 1.0)
        base = random.uniform(0.3, 1.0)
        size = random.choice([0.7, 0.9, 1.2, 1.6])
        item = oval(tint)
        place(item, x, y, size)
        cv.itemconfigure(item, state="normal")
        stars.append([item, tint, base, random.uniform(0, 6.28)])

    # --- Soft dust (transparent gradient, no hard edges)
    NB = 10

    def bcol(b, k=0.9):
        return hsv(hue_start - (b / (NB - 1)) * hue_span * k, 0.85, 1.0)

    dust_imgs = [[glow_sprite(sz, bcol(b), 0.10, 1.7) for sz in (80, 130)] for b in range(NB)]
    halo_imgs = [glow_sprite(26, bcol(b, 1.0), 0.38, 2.0) for b in range(NB)]
    IMGS.extend([i for row in dust_imgs for i in row] + halo_imgs)

    for _ in range(int(170 * DENSITY)):
        d = random.random() ** 0.8
        k = random.randrange(num_arms)
        a = k * 2 * math.pi / num_arms + d * 5.6 + random.gauss(0, 0.28)
        r = 12 + d ** 0.92 * 310 + random.gauss(0, 30)
        img = random.choice(dust_imgs[int(d * (NB - 1))])
        # [r, a, z, birth, item, visible]
        dust.append([abs(r), a, random.gauss(0, 6), d * 0.6, timg(img), False])

    # --- Spiral arms (with slight thickness and warp so they look good from side angles)
    recs = []   # [r, a, size, birth, col, item, bucket, z, state]
    for i in range(arm_n):
        d = i / arm_n
        for k in range(num_arms):
            a = k * 2 * math.pi / num_arms + d * 5.6 + random.gauss(0, 0.05)
            r = 12 + d ** 0.92 * 310
            spread = 4 + d * 28
            r_n = max(0, r + random.gauss(0, spread * 0.45))
            a_n = a + random.gauss(0, spread / max(r, 25))
            hue = hue_start - d * hue_span
            col = hsv(hue, random.uniform(0.62, 0.88), random.uniform(0.62, 0.9))
            size = random.choice([1.6, 2.0, 2.4, 3.0]) if d < 0.7 else random.choice([1.6, 2.2, 2.8, 3.4])
            z = random.gauss(0, 3 + 5 * d) + 16 * d * d * math.sin(a)
            recs.append([r_n, a_n, size, d, col, None, int(d * (NB - 1)), z, 0])

    # --- Balanced central bulge (fine stars blending smoothly into the arms)
    for _ in range(int(150 * DENSITY)):
        r = abs(random.gauss(0, 24))
        a = random.uniform(0, 6.28)
        col = mix(hsv(hue_start - 0.01, 0.56, 0.9), (0.94, 0.92, 0.88), random.uniform(0.0, 0.3))
        recs.append([r, a, random.uniform(1.2, 2.4), 0.0, col, None, 0, random.gauss(0, 14), 0])

    # Halos beneath points
    for p in recs:
        if p[2] >= 2.4 and random.random() < 0.35:
            halos.append([p, timg(halo_imgs[p[6]])])
    for p in recs:
        p[5] = oval(p[4])
        pts.append(p)

    # --- Subtle central sparkles   [r, a, size, birth, item, phase, z]
    for _ in range(int(24 * DENSITY)):
        sparks.append([abs(random.gauss(0, 42)), random.uniform(0, 6.28),
                       random.uniform(1.5, 2.7), random.uniform(0.25, 0.9),
                       oval((0.95, 0.92, 0.82)), random.uniform(0, 6.28), random.gauss(0, 10)])

    # --- Core: soft halo matched to the active palette
    warm = mix(hsv(hue_start, 0.75, 0.95), (0.98, 0.95, 0.90), 0.45)
    imgs = []
    for n in range(1, 11):
        imgs.append(sprite(int(170 * n / 10) + 2,
                           lambda d: mix(warm, (1.0, 0.97, 0.94), math.exp(-(d * 6.5) ** 2) * 0.55),
                           lambda d: (0.26 * math.exp(-(d * 4.0) ** 2) + 0.09 * (1 - d) ** 2.2) * (1 - d) ** 0.7))
    IMGS.extend(imgs)
    CORE["imgs"] = imgs
    CORE["idx"] = -1
    CORE["item"] = timg(imgs[0])


# ---------------------------------------------------------------- update
def update(prog, dt):
    global frame
    frame += 1
    unwind = (1 - ease_io(prog)) * 1.3   # Galaxy spins and gradually unwinds at first

    M = VIEW["M"]
    zoom = VIEW["zoom"]
    m00, m01, m02 = M[0]
    m10, m11, m12 = M[1]
    m20, m21, m22 = M[2]

    def pos(r, a, e, z=0.0):
        r *= e
        ang = a + rot + unwind
        x, y, z = r * math.cos(ang), r * math.sin(ang), z * e
        f = zoom * PERSP / (PERSP - (m20 * x + m21 * y + m22 * z))   # Gentle perspective
        return (m00 * x + m01 * y + m02 * z) * f, (m10 * x + m11 * y + m12 * z) * f, f

    for p in dust:
        local = clamp((prog - p[3]) / 0.3)
        if local <= 0:
            continue
        x, y, _ = pos(p[0], p[1], ease_out(local), p[2])
        cv.coords(p[4], x, -y)
        if not p[5]:
            cv.itemconfigure(p[4], state="normal")
            p[5] = True

    shown = {}
    for p in pts:
        local = clamp((prog - p[3] * 0.55) / 0.45)
        if local <= 0:
            continue
        e = ease_out(local)
        x, y, f = pos(p[0], p[1], e, p[7])
        s = (p[2] * 0.5 * (0.35 + 0.65 * e) + 0.3) * f
        place(p[5], x, y, s)
        if p[8] == 0:
            p[8] = 1
            cv.itemconfigure(p[5], state="normal")
        if local < 1:
            cv.itemconfigure(p[5], fill=hexc(mix(BG, p[4], e ** 1.4)))
        elif p[8] == 1:
            p[8] = 2
            cv.itemconfigure(p[5], fill=hexc(p[4]))
        shown[id(p)] = (x, y)

    for pt, h in halos:
        v = shown.get(id(pt))
        if v:
            cv.coords(h, v[0], -v[1])
            cv.itemconfigure(h, state="normal")

    for s in sparks:
        local = clamp((prog - s[3]) / 0.2)
        if local <= 0:
            continue
        x, y, f = pos(s[0], s[1], 1.0, s[6])
        pulse = 0.65 + 0.35 * math.sin(phase * 2.8 + s[5])
        place(s[4], x, y, (s[2] * 0.5 * pulse * local + 0.25) * f)
        cv.itemconfigure(s[4], state="normal")

    # Background star twinkle
    if frame % 3 == 0:
        for st in stars:
            b = st[2] * (0.72 + 0.28 * math.sin(phase * 2.0 + st[3]))
            cv.itemconfigure(st[0], fill=hexc(mix(BG, st[1], b)))

    # Glowing core (stays centered; scales with zoom)
    sc = ease_io(clamp((prog - 0.2) / 0.6))
    idx = min(9, int(sc * 10))
    if sc > 0 and idx != CORE["idx"]:
        CORE["idx"] = idx
        cv.itemconfigure(CORE["item"], image=CORE["imgs"][idx], state="normal")


def loop():
    global rot, phase, last
    now = time.time()
    dt = min(0.05, now - last)
    last = now
    prog = clamp((now - t0) / FORM_TIME)
    rot += dt * 0.16
    phase += dt * 2.0

    # Inertia after releasing the mouse + smooth zoom
    if not VIEW["drag"] and (abs(VIEW["vx"]) > 0.03 or abs(VIEW["vy"]) > 0.03):
        turn(VIEW["vx"], VIEW["vy"])
        VIEW["vx"] *= 0.93
        VIEW["vy"] *= 0.93
    VIEW["zoom"] += (VIEW["zt"] - VIEW["zoom"]) * 0.18

    update(prog, dt)
    screen.update()
    screen.ontimer(loop, 12)


# ---------------------------------------------------------------- interaction
def on_press(ev):
    cv.focus_set()
    VIEW.update(drag=True, moved=False, px=ev.x, py=ev.y, vx=0.0, vy=0.0)


def on_motion(ev):
    if not VIEW["drag"]:
        return
    dx, dy = ev.x - VIEW["px"], ev.y - VIEW["py"]
    VIEW["px"], VIEW["py"] = ev.x, ev.y
    if not VIEW["moved"] and abs(dx) + abs(dy) < 3:
        return
    VIEW["moved"] = True
    turn(dx, dy)
    VIEW["vx"], VIEW["vy"] = dx, dy


def on_release(ev):
    VIEW["drag"] = False
    if not VIEW["moved"]:
        VIEW["vx"] = VIEW["vy"] = 0.0


def on_wheel(ev):
    if getattr(ev, "num", 0) == 4 or getattr(ev, "delta", 0) > 0:
        VIEW["zt"] = min(2.6, VIEW["zt"] * 1.1)
    else:
        VIEW["zt"] = max(0.45, VIEW["zt"] / 1.1)


def reset_view():
    VIEW.update(M=initial_view(), zt=1.0, vx=0.0, vy=0.0)


def next_palette():
    global palette_idx
    palette_idx = (palette_idx + 1) % len(PALETTES)
    build()


def reset_galaxy():
    build()


def handle_key(ev):
    ch = (ev.char or "").lower()
    ks = (ev.keysym or "").lower()

    if ch in ("r", "ق") or ks in ("r", "arabic_qaf"):
        reset_galaxy()
        return "break"
    if ch in ("v", "ر") or ks in ("v", "arabic_reh"):
        reset_view()
        return "break"
    if ch == " " or ks == "space":
        next_palette()
        return "break"
    return None


cv.create_text(0, 303, text="Drag: rotate    Wheel: zoom    Space: palette    R: replay    V: reset view",
               fill="#3b3b66", font=("Helvetica", 10))

cv.bind("<ButtonPress-1>", on_press)
cv.bind("<B1-Motion>", on_motion)
cv.bind("<ButtonRelease-1>", on_release)
cv.bind("<MouseWheel>", on_wheel)
cv.bind("<Button-4>", on_wheel)
cv.bind("<Button-5>", on_wheel)

cv.bind("<KeyPress>", handle_key)
cv.winfo_toplevel().bind("<KeyPress>", handle_key)

cv.focus_set()
screen.listen()

build()
last = time.time()
loop()
turtle.done()