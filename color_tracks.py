"""Foreground hue samples and color families for optional MIDI tracks."""

import cv2
import numpy as np

NO_HUE = 255
HUE_PERIOD = 180
FAMILY_RADIUS = 12


class ColorRoll:
    """Keep only hue at a few aligned rows and roughly 400 columns per frame."""

    def __init__(self, length, rows, width):
        self.stride = max(1, width // 400)
        self.rows = np.unique(np.linspace(rows // 5, max(rows // 5, 4 * rows // 5 - 1), 3, dtype=int))
        self.values = np.full((length, len(self.rows), len(range(0, width, self.stride))), NO_HUE, np.uint8)

    def sample(self, frame, ys, signal, times):
        hsv = cv2.cvtColor(frame[ys[self.rows], ::self.stride], cv2.COLOR_BGR2HSV)
        foreground = (signal[self.rows, ::self.stride] > 20) & (hsv[..., 1] >= 55)
        self.values[times[self.rows], np.arange(len(self.rows))] = np.where(foreground, hsv[..., 0], NO_HUE)

    def note_hues(self, notes, keys, offset):
        centers = {p: (x, black) for p, x, black in keys}
        width = np.median(np.diff([x for _, x, black in keys if not black]))
        for start, end, pitch in notes:
            x, black = centers[pitch]
            margin = (0.12 if black else 0.19) * width
            left = max(0, int(np.ceil((x - margin) / self.stride)))
            right = min(self.values.shape[-1], int((x + margin) / self.stride) + 1)
            if left >= right:
                left = int(np.clip(round(x / self.stride), 0, self.values.shape[-1] - 1))
                right = left + 1
            trim = (end - start) // 5
            data = self.values[offset + start + trim:offset + end - trim, :, left:right]
            yield representative_hue(data.ravel())


def hue_distance(a, b):
    return abs((a - b + HUE_PERIOD // 2) % HUE_PERIOD - HUE_PERIOD // 2)


def votes_near(histogram, radius):
    return sum(np.roll(histogram, offset) for offset in range(-radius, radius + 1))


def representative_hue(values):
    hues = values[values < HUE_PERIOD].astype(int)
    if len(hues) < 3:
        return None
    counts = np.bincount(hues, minlength=HUE_PERIOD)
    votes = votes_near(counts, 8)
    # Break ties in favor of a bin with real observations, then ignore outliers.
    peak = int(np.argmax(votes + counts / (len(hues) + 1)))
    if votes[peak] < 0.65 * len(hues):
        return None
    local = (hues - peak + 90) % HUE_PERIOD - 90
    return (peak + int(round(np.median(local[abs(local) <= 8])))) % HUE_PERIOD


def color_families(hues, notes):
    """Return one family ID per note, plus representative colors and optional hand hints."""
    counts = np.bincount([h for h in hues if h is not None], minlength=HUE_PERIOD)
    total = int(counts.sum())
    minimum = min(total, max(2, int(np.ceil(total * 0.01))))
    centers = []
    bins = np.arange(HUE_PERIOD)
    while counts.any() and len(centers) < 14:
        votes = votes_near(counts, FAMILY_RADIUS)
        peak = int(np.argmax(votes + counts / (counts.sum() + 1)))
        if votes[peak] < minimum:
            break
        nearby = hue_distance(bins, peak) <= FAMILY_RADIUS
        differences = (bins[nearby] - peak + 90) % HUE_PERIOD - 90
        center = (peak + int(round(np.average(differences, weights=counts[nearby])))) % HUE_PERIOD
        # A family spans about 48 degrees of the hue circle. Merge nearby estimates
        # so a dark accented version of a color does not become an extra track.
        if all(hue_distance(center, known) > FAMILY_RADIUS for known in centers):
            centers.append(center)
        counts[nearby] = 0

    groups = []
    for hue in hues:
        match = None
        if hue is not None and centers:
            distances = sorted((hue_distance(hue, center), center) for center in centers)
            best, center = distances[0]
            if best <= FAMILY_RADIUS and (len(distances) == 1 or distances[1][0] - best >= 3):
                match = center
        groups.append(match)

    families = {}
    intervals = []
    for center in centers:
        pitches = [p for (_, _, p), group in zip(notes, groups) if group == center]
        if not pitches:
            continue
        low, middle, high = np.percentile(pitches, [25, 50, 75])
        intervals.append((middle, low, high, center))
        rgb = cv2.cvtColor(np.array([[[center, 194, 234]]], np.uint8), cv2.COLOR_HSV2RGB)[0, 0]
        families[center] = {'color': '#' + ''.join(f'{c:02x}' for c in rgb), 'hand': '', 'position': float(middle)}
    intervals.sort()
    if len(intervals) >= 2:
        if intervals[0][2] + 2 < intervals[1][1]:
            families[intervals[0][3]]['hand'] = 'left'
        if intervals[-2][2] + 2 < intervals[-1][1]:
            families[intervals[-1][3]]['hand'] = 'right'
    return groups, families
