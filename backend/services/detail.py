"""Regions for the detail pass: where to crop, repaint at working resolution and paste back.

A face that covers 150 px of a 1024 px portrait gets almost no extra detail from an ordinary
inpaint, because the sampler sees it at that size. The detail pass crops a box around every
masked area (with context), repaints the crop scaled up to ~1024 px, scales it down and pastes
it through the feathered mask. The boxes come from the mask alone, so they are computed once,
when the revision is created, and stored in the job settings.
"""

from collections import deque

from PIL import Image

MAX_BOXES = 4
LABEL_SIDE = 256        # components are found on a thumbnail of this size, not on 4 MP of pixels
TARGET_SIDE = 1024      # the crop is repainted with its long side at this size
MAX_UPSCALE = 4.0
MIN_BOX = 192
Box = tuple[int, int, int, int]  # x, y, width, height in source pixels


def _components(mask: Image.Image) -> list[tuple[int, Box]]:
    """Connected areas (8-neighbourhood) of the white part of the mask: (pixel count, bbox) on the source grid."""
    width, height = mask.size
    k = max(1, -(-max(width, height) // LABEL_SIDE))
    small = mask.resize((max(1, width // k), max(1, height // k)), Image.Resampling.BOX).point(lambda v: 255 if v >= 64 else 0)
    w, h = small.size
    data = small.tobytes()
    seen = bytearray(w * h)
    found: list[tuple[int, Box]] = []
    for start in range(w * h):
        if not data[start] or seen[start]:
            continue
        seen[start] = 1
        queue, count = deque([start]), 0
        x0 = x1 = start % w
        y0 = y1 = start // w
        while queue:
            i = queue.popleft()
            x, y = i % w, i // w
            count += 1
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for ny in (y - 1, y, y + 1):
                for nx in (x - 1, x, x + 1):
                    if 0 <= nx < w and 0 <= ny < h:
                        j = ny * w + nx
                        if data[j] and not seen[j]:
                            seen[j] = 1
                            queue.append(j)
        found.append((count, (x0 * k, y0 * k, (x1 - x0 + 1) * k, (y1 - y0 + 1) * k)))
    return found


def _union(a: Box, b: Box) -> Box:
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
    return x0, y0, x1 - x0, y1 - y0


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _pad(box: Box, margin: int, size: tuple[int, int]) -> Box:
    """Context around the area (a fraction of its size, so a small face still sees its hair and neck)."""
    width, height = size
    x, y, w, h = box
    pad = margin + max(32, int(0.4 * max(w, h)))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(width, x + w + pad), min(height, y + h + pad)
    # Too thin a crop gives the sampler nothing to work with: grow it, then slide it back inside the image.
    bw, bh = x1 - x0, y1 - y0
    if bw < MIN_BOX:
        x0 = max(0, min(x0 - (MIN_BOX - bw) // 2, width - min(MIN_BOX, width)))
        x1 = min(width, x0 + MIN_BOX)
    if bh < MIN_BOX:
        y0 = max(0, min(y0 - (MIN_BOX - bh) // 2, height - min(MIN_BOX, height)))
        y1 = min(height, y0 + MIN_BOX)
    return x0, y0, x1 - x0, y1 - y0


def detail_boxes(mask: Image.Image, margin: int = 0) -> list[Box]:
    """At most MAX_BOXES padded boxes covering every white area of `mask` (nearby ones are merged)."""
    boxes = [_pad(box, margin, mask.size) for _, box in _components(mask)]
    merged = True
    while merged and len(boxes) > 1:
        merged = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if _overlap(boxes[i], boxes[j]):
                    boxes[i] = _union(boxes[i], boxes[j])
                    del boxes[j]
                    merged = True
                    break
            if merged:
                break
    while len(boxes) > MAX_BOXES:  # join the pair that wastes the least extra area
        i, j = min(((i, j) for i in range(len(boxes)) for j in range(i + 1, len(boxes))),
                   key=lambda p: _union(boxes[p[0]], boxes[p[1]])[2] * _union(boxes[p[0]], boxes[p[1]])[3]
                   - boxes[p[0]][2] * boxes[p[0]][3] - boxes[p[1]][2] * boxes[p[1]][3])
        boxes[i] = _union(boxes[i], boxes[j])
        del boxes[j]
    return sorted(boxes, key=lambda b: (b[1], b[0]))


def working_size(box: Box) -> tuple[int, int]:
    """Size the crop is repainted at: long side near TARGET_SIDE (never shrunk), multiples of 8."""
    _, _, w, h = box
    scale = min(MAX_UPSCALE, max(1.0, TARGET_SIDE / max(w, h)))
    return max(64, round(w * scale / 8) * 8), max(64, round(h * scale / 8) * 8)
