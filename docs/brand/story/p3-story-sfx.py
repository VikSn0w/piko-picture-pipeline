"""Synthesised sound design for the P3 story v3 (no samples, no third-party audio)."""
import math, random, struct, wave

SR = 44100
HOLDS = [(3.95,4.15,1.3),(5.40,5.50,1.05),(6.45,6.55,1.05),(7.50,7.60,1.05),(8.50,8.65,1.05),(9.60,9.70,1.05),(10.70,10.80,1.05),(14.8,15.6,1.2),(19.5,20.05,1.0)]
T = 21.0 + sum(h[2] for h in HOLDS)
REAL = [False]
def s2r(st):
    off = 0.0
    for s0, s1, e in HOLDS:
        if st <= s0: return st + off
        if st < s1: return s0 + off + (st - s0) * (s1 - s0 + e) / (s1 - s0)
        off += e
    return st + off
N = int(SR * T)
buf = [0.0] * N
rnd = random.Random(7)
PENTA = [523.25, 587.33, 659.25, 783.99, 880.0]
def penta(i, base=1.0):
    return PENTA[i % 5] * (2 ** (i // 5)) * base

def add(t0, dur, fn, amp=1.0):
    if not REAL[0]: t0 = s2r(t0)
    s0 = int(t0 * SR)
    for i in range(int(dur * SR)):
        j = s0 + i
        if 0 <= j < N:
            buf[j] += amp * fn(i / SR)

def kick(t, amp=0.9):
    ph = [0.0]
    def f(d):
        ph[0] += 2 * math.pi * (45 + 90 * math.exp(-d * 30)) / SR
        return math.sin(ph[0]) * math.exp(-d * 14)
    add(t, 0.35, f, amp)

def hat(t, amp=0.12):
    prev = [0.0]
    def f(d):
        n = rnd.uniform(-1, 1); o = n - prev[0]; prev[0] = n
        return o * math.exp(-d * 70)
    add(t, 0.06, f, amp)

def boing(t, f0=180, amp=0.5):
    ph = [0.0]
    def f(d):
        ph[0] += 2 * math.pi * f0 * (1 + 0.6 * math.exp(-d * 5) * math.sin(2 * math.pi * 11 * d)) / SR
        return math.sin(ph[0]) * math.exp(-d * 5)
    add(t, 0.6, f, amp)

def pop(t, fr=600, amp=0.35, up=True):
    ph = [0.0]
    def f(d):
        k = min(d / 0.06, 1)
        ph[0] += 2 * math.pi * fr * ((1 + 0.9 * k) if up else (1.6 - 0.8 * k)) / SR
        return math.sin(ph[0]) * math.exp(-d * 30)
    add(t, 0.15, f, amp)

def blip(t, fr, amp=0.25, decay=14):
    def f(d):
        x = (d * fr) % 1.0
        tri = 4 * abs(x - 0.5) - 1
        return (0.6 * tri + 0.4 * math.sin(2 * math.pi * fr * 2 * d)) * math.exp(-d * decay) * min(1, d * 400)
    add(t, 0.35, f, amp)

def whoosh(t, dur=0.4, amp=0.25, up=True):
    lp = [0.0]
    def f(d):
        p = d / dur
        cut = 0.02 + 0.25 * (p if up else 1 - p)
        lp[0] += cut * (rnd.uniform(-1, 1) - lp[0])
        return lp[0] * math.sin(math.pi * p) * 3
    add(t, dur, f, amp)

def sweep(t, f0, f1, dur, amp=0.2):
    ph = [0.0]
    def f(d):
        p = d / dur
        ph[0] += 2 * math.pi * (f0 * (f1 / f0) ** p) / SR
        return math.sin(ph[0]) * math.sin(math.pi * p) ** 0.7
    add(t, dur, f, amp)

def chime(t, freqs, amp=0.18, dur=1.6):
    def f(d):
        return sum(math.sin(2 * math.pi * fr * d) + 0.3 * math.sin(4 * math.pi * fr * d) for fr in freqs) / len(freqs) * math.exp(-d * 3) * min(1, d * 300)
    add(t, dur, f, amp)

def sparkle(t, dur=0.6, n=8, amp=0.12):
    for i in range(n):
        blip(t + rnd.uniform(0, dur), rnd.choice(PENTA) * 4, amp, decay=25)

def bass(t, fr, amp=0.22):
    def f(d):
        return (math.sin(2 * math.pi * fr * d) + 0.35 * math.sin(4 * math.pi * fr * d)) * math.exp(-d * 4) * min(1, d * 200)
    add(t, 0.45, f, amp)

# ---- music bed: 120 bpm, beat grid aligned to the first landing (0.55 s)
BASS = [110.0, 87.31, 130.81, 98.0]  # A F C G
REAL[0] = True
b = 0
t = 0.55 + 0.5 * 3
while t < T - 1.0:
    if t > 1.9:
        kick(t, 0.55)
        hat(t + 0.25)
        if b % 4 == 0:
            bass(t, BASS[(b // 4) % 4])
        if b % 2 == 1:
            bass(t, BASS[(b // 4) % 4] * 2, 0.08)
    t += 0.5; b += 1
REAL[0] = False

# ---- S0 hook
sweep(0.0, 900, 300, 0.55, 0.12)
kick(0.55, 1.0); boing(0.55, 160, 0.45)
for i, fr in enumerate([420, 530, 660]): pop(1.0 + i * 0.03, fr)
boing(1.38, 320, 0.25)
whoosh(1.5, 0.4, 0.3, up=True)
# ---- S1 models
for k in range(6): blip(1.85 + k * 0.27 + 0.42, penta(k), 0.28); kick(1.85 + k * 0.27 + 0.42, 0.25)
whoosh(4.1, 0.5, 0.35, up=False)
# ---- S2 features
FS = lambda k: 4.6 + k * 1.05
for k in range(6):
    whoosh(FS(k) - 0.05, 0.3, 0.18)
    blip(FS(k) + 0.25, penta(k + 5) / 2, 0.18)
for i in range(9): pop(FS(0) + 0.1 + i * 0.06, 500 + i * 60, 0.22)
pop(FS(1) + 0.1, 700, 0.3, up=False); pop(FS(1) + 0.45, 600, 0.3); sparkle(FS(1) + 0.5, 0.4, 5)
for d in range(5): pop(FS(2) + 0.15 + d * 0.09, 900 + d * 120, 0.16)
sweep(FS(3) + 0.05, 200, 900, 0.55, 0.22)
for q in range(1, 4): pop(FS(4) + 0.1 + q * 0.07, 450 + q * 120, 0.28)
for i in range(5): blip(FS(5) + 0.4 + i * 0.08, penta(i + 5), 0.2)
whoosh(10.92, 0.5, 0.4); kick(10.95, 0.5)
# ---- S3 logo assembly
for k in range(25): blip(11.05 + k * 0.045 + 0.42, penta(k // 2), 0.13, decay=30)
kick(12.22, 1.0); boing(12.22, 140, 0.3)
chime(12.75, [523.25, 659.25, 783.99, 1046.5], 0.28); sparkle(12.75, 0.9, 12)
pop(13.05, 500, 0.2); sparkle(13.75, 0.7, 6, 0.08)
# ---- S6 end card
whoosh(15.9, 0.6, 0.25, up=False)
sparkle(16.35, 0.5, 6, 0.1)
pop(16.9, 520, 0.2); boing(17.2 + 0.3, 260, 0.25)
whoosh(17.6, 0.6, 0.12)
hat(18.27, 0.5); pop(18.35, 800, 0.35); chime(18.35, [783.99, 987.77, 1174.66, 1567.98], 0.3)
sparkle(18.4, 0.6, 10, 0.12); blip(18.45, 1567.98, 0.2)
whoosh(20.05, 0.8, 0.35, up=False); sweep(20.05, 700, 120, 0.8, 0.15)

# ---- master: normalise + soft clip, short fades for a clean loop
peak = max(abs(v) for v in buf) or 1
out = []
for i, v in enumerate(buf):
    x = math.tanh(1.4 * v / peak) / math.tanh(1.4)
    fade = min(1, i / (0.01 * SR), (N - i) / (0.15 * SR))
    out.append(int(max(-1, min(1, x * 0.85 * fade)) * 32767))
with wave.open('sfx-v5.wav', 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes(struct.pack('<%dh' % len(out), *out))
print('ok', N)
