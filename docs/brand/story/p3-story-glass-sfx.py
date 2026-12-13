"""Sound design for the P3 story, Liquid Glass version: ambient pad, soft pulse, glass tones. All synthesised."""
import math, random, struct, wave

SR, T = 44100, 31.5
N = int(SR * T)
buf = [0.0] * N
rnd = random.Random(3)
TAU = 2 * math.pi

def add(t0, dur, fn, amp=1.0):
    s0 = int(t0 * SR)
    for i in range(int(dur * SR)):
        j = s0 + i
        if 0 <= j < N:
            buf[j] += amp * fn(i / SR)

# ---- pad: slow chords, two detuned sines + a soft octave, long attack/release
CHORDS = [(0.0, 8.4, [110.0, 164.81, 220.0, 261.63, 329.63, 493.88]),      # Am9
          (8.4, 15.0, [87.31, 130.81, 174.61, 220.0, 261.63, 329.63]),     # Fmaj7
          (15.0, 21.6, [73.42, 146.83, 220.0, 261.63, 349.23, 329.63]),    # Dm9
          (21.6, 26.2, [65.41, 130.81, 196.0, 261.63, 329.63, 587.33]),    # Cadd9 (logo)
          (26.2, 31.5, [87.31, 130.81, 174.61, 220.0, 261.63, 392.0])]     # Fmaj9 (end card)
ATT, REL = 1.4, 1.6
for a, b, notes in CHORDS:
    dur = b - a + REL
    def env(d, dur=dur, length=b - a):
        e = min(1.0, d / ATT)
        if d > length:
            e *= max(0.0, 1 - (d - length) / REL)
        return e
    for k, f in enumerate(notes):
        lvl = 0.07 if f < 120 else 0.045
        def fn(d, f=f, env=env):
            return env(d) * (math.sin(TAU * f * 0.9985 * d) + math.sin(TAU * f * 1.0015 * d) + 0.25 * math.sin(TAU * 2 * f * d) * (0.5 + 0.5 * math.sin(TAU * 0.13 * d)))
        add(max(0.0, a - 0.2), dur, fn, lvl)

# ---- soft pulse (80 bpm) under the product part
def thump(t, amp=0.35):
    ph = [0.0]
    def f(d):
        ph[0] += TAU * (48 + 40 * math.exp(-d * 18)) / SR
        return math.sin(ph[0]) * math.exp(-d * 9) * min(1, d * 500)
    add(t, 0.5, f, amp)
t = 4.0
while t < 30.4:
    thump(t, 0.32 if t < 21.6 else 0.22)
    t += 0.75

def tink(t, f, amp=0.12, dec=5.0):
    parts = [(1.0, 1.0, dec), (2.76, 0.45, dec * 1.8), (5.40, 0.22, dec * 3)]
    def fn(d):
        return sum(a * math.sin(TAU * f * r * d) * math.exp(-d * k) for r, a, k in parts) * min(1, d * 600)
    add(t, 1.6, fn, amp)

def air(t, dur=0.6, amp=0.12, up=True):
    lp = [0.0]
    def f(d):
        p = d / dur
        lp[0] += (0.01 + 0.12 * (p if up else 1 - p)) * (rnd.uniform(-1, 1) - lp[0])
        return lp[0] * math.sin(math.pi * p) * 3
    add(t, dur, f, amp)

def shimmer(t, dur=1.2, amp=0.05):
    for i in range(10):
        tink(t + dur * i / 10, rnd.choice([1760, 1975.5, 2349.3, 2637]), amp, 7)

def bell(t, freqs, amp=0.14):
    for f in freqs:
        tink(t, f, amp / len(freqs) * 2.2, 2.2)

PENT = [880.0, 1046.5, 1174.66, 1318.5, 1568.0, 1760.0]
# S0
air(0.2, 1.4, 0.10); tink(1.25, 659.25, 0.12, 3)
air(1.6, 0.8, 0.08); tink(1.95, 523.25, 0.09, 3); tink(2.0, 783.99, 0.09, 3)
for i in range(3): tink(2.15 + i * 0.08, PENT[i * 2], 0.05)
air(3.7, 0.6, 0.08, up=False)
# S1 models
for k in range(6): tink(4.55 + k * 0.22, PENT[k], 0.08)
air(7.85, 0.6, 0.08, up=False)
# S2 features
F = lambda k: 8.4 + k * 2.2
SP = [0, 1, 2, 5, 8, 7, 6, 3, 4]
for k in range(6): air(F(k) - 0.15, 0.5, 0.07)
for n in range(9): tink(F(0) + 0.2 + n * 0.07, PENT[n % 6], 0.045, 7)
tink(F(1) + 0.3, 2093.0, 0.05, 9); air(F(1) + 0.6, 0.4, 0.06, up=False); tink(F(1) + 1.05, 1318.5, 0.08, 4)
shimmer(F(2) + 0.15, 1.1, 0.035)
air(F(3), 0.9, 0.10); tink(F(3) + 0.65, 1046.5, 0.05); tink(F(3) + 0.75, 1568.0, 0.05)
for q in range(3): tink(F(4) + 0.4 + q * 0.14, [1174.66, 1318.5, 1568.0][q], 0.06)
for i in range(4): tink(F(5) + 0.75 + i * 0.09, PENT[i + 1], 0.05, 6)
# S3 logo
air(21.55, 0.9, 0.10)
for k in range(25): tink(21.9 + k * 0.03, PENT[k % 6] * (2 if k > 14 else 1), 0.018, 9)
bell(22.7, [1046.5, 1318.5, 1568.0, 2349.3], 0.16)
shimmer(22.95, 1.2, 0.03)
# S4 end card
air(26.15, 0.8, 0.08, up=False)
tink(27.5, 1318.5, 0.05)
def tick(t, amp=0.25):
    prev = [0.0]
    def f(d):
        n = rnd.uniform(-1, 1); o = n - prev[0]; prev[0] = n
        return o * math.exp(-d * 220)
    add(t, 0.03, f, amp)
tick(28.85); bell(28.97, [1568.0, 1975.5, 2349.3], 0.12)

# ---- master: normalise, gentle saturation, fade-out for a clean loop
peak = max(abs(v) for v in buf) or 1
out = []
for i, v in enumerate(buf):
    x = math.tanh(1.2 * v / peak) / math.tanh(1.2)
    fade = min(1.0, i / (0.02 * SR), (N - i) / (0.9 * SR))
    out.append(int(max(-1, min(1, x * 0.85 * fade)) * 32767))
with wave.open('sfx-glass.wav', 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes(struct.pack('<%dh' % len(out), *out))
print('ok', N / SR)
