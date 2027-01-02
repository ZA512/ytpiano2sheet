#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["numpy", "opencv-python-headless", "mido", "yt-dlp", "music21", "librosa"]
# ///
"""Falling-bars piano video (YouTube link or file) -> MIDI, sheet music (MusicXML, PDF, MuseScore) and audio.

The bars in these videos are drawn from the pianist's own MIDI, so reading them gives the notes far more exactly than transcribing the audio. Everything that differs between videos (keyboard position and size, bar speed and direction, bar widths, overlays) is measured from the video itself.
"""
import argparse, bisect, itertools, json, os, re, shutil, subprocess, sys
import cv2, mido, numpy as np

NAMES = 'C C# D D# E F F# G G# A A# B'.split()
BLACK = {1, 3, 6, 8, 10}
WHITE_STEPS = np.array([0, 2, 4, 5, 7, 9, 11])
BLACK_BOUNDARIES = (1, 2, 4, 5, 6)  # white-key boundaries counted from C
name = lambda p: NAMES[p % 12] + str(p // 12 - 1)
# Lowest white key for common keyboard sizes, by number of white keys shown
LOWEST = {52: 21, 45: 28, 36: 36, 29: 36, 22: 48, 15: 48}
# Common keyboard sizes, lowest and highest key (scientific pitch: middle C is C4)
KEYBOARDS = {'88': ('A0', 'C8'), '76': ('E1', 'G7'), '73': ('E1', 'E7'), '61': ('C2', 'C7'),
             '49': ('C2', 'C6'), '37': ('C3', 'C6'), '32': ('F3', 'C6'), '25': ('C3', 'C5')}
FORMATS = ('mid', 'musicxml', 'pdf', 'mscz', 'wav', 'm4a', 'review')
VIDEO_FORMAT = 'bv*+ba/bv*'
VIDEO_SORT = ('res', 'fps', 'hdr:12', 'vcodec:h264')
HAND_NAMES = {'left': 'Left hand', 'right': 'Right hand'}
CACHE = os.environ.get('YTPIANO2SHEET_CACHE') or os.path.join(os.path.expanduser('~'), '.cache', 'ytpiano2sheet')
SF2_URL = 'https://github.com/mrbumpy409/GeneralUser-GS/raw/main/GeneralUser-GS.sf2'
MSCORE = [os.environ.get('MSCORE', ''), '/Applications/MuseScore 4.app/Contents/MacOS/mscore',
          '/Applications/MuseScore 3.app/Contents/MacOS/mscore', 'C:/Program Files/MuseScore 4/bin/MuseScore4.exe',
          'mscore', 'mscore4portable', 'mscore3', 'musescore', 'MuseScore4']
HINTS = {'MuseScore': 'https://musescore.org/download', 'fluidsynth': 'https://www.fluidsynth.org',
         'ffmpeg': 'https://ffmpeg.org/download.html', 'soundfont': SF2_URL}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def report_progress(phase, current=None, total=None):
    log(f'progress|{phase}|{current if current is not None else ""}|{total if total is not None else ""}')


def fetch(src, out):
    if os.path.exists(src):
        return src, os.path.splitext(os.path.basename(src))[0]
    import yt_dlp
    opts = {'format': VIDEO_FORMAT if shutil.which('ffmpeg') else 'bv*',
            'format_sort': VIDEO_SORT, 'format_sort_force': True, 'merge_output_format': 'mkv',
            'skip_unavailable_fragments': False,
            'outtmpl': os.path.join(out, '%(title)s.%(ext)s'), 'quiet': True, 'no_warnings': True, 'noprogress': True, 'restrictfilenames': False}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(src)
        download = next(iter(info.get('requested_downloads') or ()), {})
        return download.get('filepath') or y.prepare_filename(info), info['title']


def value(img):
    return img.max(-1)  # brightness as HSV value: a pure red bar is as bright as a white one


def sample_frames(cap, n=60, *, progress=None):
    """n frames spread over the video (value channel). Their median is the video with everything that moves (bars, hands, presses, particles) removed."""
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = None
    count = 0
    for i in range(n):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (i + 0.5) / n)); ok, f = cap.read()
        if ok:
            if frames is None:
                # Allocate once to avoid copying the full batch of native-size frames.
                frames = np.empty((n, *f.shape[:2]), dtype=np.uint8)
            frames[count] = value(f)
            count += 1
        if progress and ((i + 1) % 5 == 0 or i + 1 == n):
            progress('sample', i + 1, n)
    return frames[:count] if frames is not None else np.empty(0, dtype=np.uint8)


def runs(mask):
    d = np.diff(np.r_[0, mask.astype(np.int8), 0])
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def key_grid(xb, seps, black_width, lit):
    """Fit a white-key lattice and score all seven black-key patterns against it."""
    w = len(lit)
    if len(xb) < 3 or not lit.any():
        raise ValueError('too few visible keys to fit the keyboard')

    # Scan widths consistent with the runs. Uniform steps in the number of white
    # keys keep the maximum drift across the image roughly constant.
    counts = np.arange(max(2, 0.30 * w / black_width), 0.85 * w / black_width, 0.08)
    if not len(counts):
        raise ValueError('could not estimate white-key width')
    widths = w / counts
    black_signal = np.exp(2j * np.pi * xb / widths[:, None]).mean(1)
    signals = [black_signal]
    if len(seps) >= 3:
        white_signal = np.exp(2j * np.pi * seps / widths[:, None]).mean(1)
        signals.extend((white_signal, black_signal + white_signal))
    coherence = np.maximum.reduce([np.abs(signal) / (2 if i == 2 else 1)
                                   for i, signal in enumerate(signals)])
    peaks = np.flatnonzero((coherence >= np.r_[-1, coherence[:-1]]) &
                           (coherence >= np.r_[coherence[1:], -1]))
    peaks = sorted(peaks, key=lambda i: coherence[i], reverse=True)[:24]
    black_pattern = np.isin((np.arange(7)[None, :] - np.arange(7)[:, None]) % 7,
                            BLACK_BOUNDARIES)
    candidates = []
    for i in peaks:
        ww = widths[i]
        for signal in signals:
            phase = np.angle(signal[i]) * ww / (2 * np.pi)
            cells = []
            for k in range(int(np.ceil(-phase / ww - 0.30)), int(np.floor((w - phase) / ww + 0.30))):
                start = max(0, int(phase + (k + 0.15) * ww))
                stop = min(w, int(phase + (k + 0.85) * ww))
                if lit[start:stop].any():
                    cells.append(k)
            if len(cells) < 3:
                continue
            first, last = cells[0], cells[-1]
            obs = (xb - phase) / ww
            obs = obs[(obs > first + 0.4) & (obs < last + 0.6)]
            indices = np.rint(obs).astype(int)
            internal = (indices > first) & (indices <= last)
            residual = np.full(last - first, np.inf)
            np.minimum.at(residual, indices[internal] - first - 1,
                          np.abs(obs[internal] - indices[internal]))
            expected = black_pattern[:, np.arange(1, last - first + 1) % 7]
            matches = expected & (residual <= 0.38)
            matched = matches.sum(1)
            # One observation per expected black key. Ignore missing keys at the
            # outer boundaries, where a key can be clipped or outside the image.
            error = np.minimum(residual / 0.38, 1) ** 2
            scores = (len(obs) - matched) + 0.85 * (expected.sum(1) - matched) + 0.35 * (matches @ error)
            white = (seps - phase) / ww
            scores -= 0.45 * np.maximum(0, 1 - ((white - np.rint(white)) / 0.25) ** 2).sum()
            scores[(matched < 3) | (matched < 0.6 * len(obs)) | (matched < 0.6 * expected.sum(1))] = np.inf
            if np.isfinite(scores).any():
                complete = (matched == len(obs)) & (matched == expected.sum(1))
                candidates.append((scores, ww, phase, first, last, complete))
    if not candidates:
        raise ValueError('could not align the visible keys to a piano keyboard')

    candidates.sort(key=lambda result: result[0].min())
    scores, ww, phase, first, last, complete = candidates[0]
    for other, width, offset, left, _, _ in candidates[1:]:
        if other.min() > scores.min() + 0.75:
            break
        if abs(width - ww) * (last - first) > 0.55 or abs(offset + left * width - phase - first * ww) > 0.55 * ww:
            raise ValueError('ambiguous keyboard spacing; use a wider view of the keyboard')
    # A disputed position can count as both a missed key and a stray run.
    # Allow for that when the best pattern already has unexplained detections.
    margin = 1.0 if complete[scores.argmin()] else 2.0
    plausible = np.flatnonzero(scores <= scores.min() + margin)
    return plausible, ww, phase, range(first, last + 1)


def keyboard(still, lowest=None, *, anchor=None, strict=False, band=None):
    """Keys from the still (median) frame: list of (midi, center x, is_black), and the keyboard top row."""
    h, w = still.shape
    if band is not None:
        start, stop, percent = band
        if percent:
            start, stop = round(h * start / 100), round(h * stop / 100)
        if not 0 <= start < stop <= h or stop - start < 11:
            raise ValueError(f'--keyboard-band must span at least 11 rows inside the {h}-pixel image')
        # Use the selected strip for pitch geometry. Its top is the strike line
        # in the original frame, so bar timing stays in the original coordinates.
        keys, _ = keyboard(still[start:stop], lowest, anchor=anchor, strict=strict)
        return keys, start
    m = still.mean(1); th = max(15, 0.25 * np.percentile(m, 95))  # not m.max(): a glow line on the keys outshines them
    b = h - 1
    while b > 0 and m[b] < th: b -= 1                      # lowest bright row
    t = b
    while t > 0 and m[t - 1] >= th: t -= 1                  # up to the top of the bright band
    def black_keys(row):
        """Find black-key runs. The periodicity score only ranks fallback rows."""
        # Dark or lit against the brightest key nearby, not the whole row: a glow spot, a vignette or lighting that follows the hands can leave the ends of the keyboard far dimmer than the middle. The floor keeps the background beside a short keyboard dark.
        r = w // 24; near = np.lib.stride_tricks.sliding_window_view(np.pad(row, r, mode='edge'), 2 * r + 1).max(1)
        half = np.maximum(near / 2, 0.15 * np.percentile(row, 90))
        dr = [(s, e) for s, e in runs(row < half) if s > 0 and e < w]
        typ = np.median([e - s for s, e in dr]) if dr else 0
        xb = np.array([(s + e) / 2 for s, e in dr if 0.5 * typ < e - s < 2 * typ])
        if len(xb) < 5: return half, xb, typ, 0
        # Credible: as wide as black keys (0.5-0.65 of a white key; gaps between white keys and printed note names are thinner), in groups of two and three (about 2 gaps in 5 are wide), and with the fifth neighbour an octave away, as on any keyboard (too few keys to tell: count them all)
        g = np.diff(xb); d = xb[5:] - xb[:-5] if len(xb) >= 10 else None
        ww = (np.median(d) if d is not None else 5 * g.mean()) / 7
        if typ < 0.4 * ww or not 0.25 < (g > 1.25 * np.percentile(g, 20)).mean() < 0.55: return half, xb, typ, 0
        score = int((np.abs(d / np.median(d) - 1) < 0.06).sum()) if d is not None else len(xb)
        return half, xb, typ, score

    # Black keys: dark runs on a row high on the keys, where hands and smoke rarely reach
    sample_top = t + (b - t) * 20 // 100
    sample_bottom = max(sample_top + 1, t + (b - t) * 30 // 100)
    row = np.median(still[sample_top:sample_bottom], 0)
    half, xb, typ, score = black_keys(row)
    rowat = lambda y: np.median(still[max(0, y - h // 160):y + h // 160 + 1].astype(int), 0)  # taller than printed text
    best = max(range(h // 5, h - 1, 2), key=lambda y: (black_keys(rowat(y))[3], -y)) if not score else None
    if best is not None and black_keys(rowat(best))[3]:
        # The lowest bright band is not the keyboard (credits under it, a grey background or a camera shot of a real piano merged with it): take the row whose black keys are most credible, the topmost if several are (bars land on a keyboard strip, not on the filmed piano under it), and the keys around it
        row = rowat(best); half, xb, typ, _ = black_keys(row); white = row >= half; ref = row[white].mean()
        t = b = best
        while t > 0 and still[t - 1, white].mean() > 0.5 * ref: t -= 1
        while b < h - 1 and still[b + 1, white].mean() > 0.5 * ref: b += 1
        low = None  # below the black keys may be a separate camera shot
    elif b - t >= 10:
        low = np.median(still[t + (b - t) * 75 // 100:t + (b - t) * 92 // 100], 0)
    else:
        raise ValueError('could not find a bright keyboard band')
    seps = np.array([] if low is None else [
        (s + e) / 2 for s, e in runs(low < (low.min() + low.max()) / 2)
        if s > 0 and e < w and e - s < 0.60 * typ
    ])
    plausible, ww, phase, cells = key_grid(xb, seps, typ, row > half)
    layouts = []
    for c_offset in plausible:
        k_c = cells[0] + c_offset
        keys = []
        for k in cells:
            octaves, step = divmod(k - k_c, 7)
            p = int(WHITE_STEPS[step]) + 12 * octaves
            keys.append((p, phase + (k + 0.5) * ww, False))
            if (p + 1) % 12 in BLACK and k < cells[-1]:
                boundary = phase + (k + 1) * ww
                near = xb[np.abs(xb - boundary) <= 0.38 * ww]
                x = min(near, key=lambda pos: abs(pos - boundary), default=boundary)
                keys.append((p + 1, x, True))
        base = None if lowest is None else lowest - keys[0][0]
        if anchor is not None:
            note, x = anchor
            offsets = [note - p for p, pos, _ in keys if p % 12 == note % 12 and abs(x - pos) <= 0.30 * ww]
            if len(offsets) != 1 or (base is not None and base != offsets[0]):
                continue
            base = offsets[0]
        if base is None or base % 12 == 0:
            layouts.append((c_offset, keys, base))
    if not layouts:
        raise ValueError('manual calibration does not match the visible keys; verify --lowest or --anchor')
    if len(layouts) != 1:
        raise ValueError('ambiguous black-key pattern; specify --lowest NOTE or --anchor NOTE@X')
    pattern, keys, base = layouts[0]
    if base is not None:
        lowest = base + keys[0][0]
    if lowest is None:
        first = keys[0][0]
        span = keys[-1][0] - first
        fits = [p for p in range(21, 109 - span) if p % 12 == first % 12]
        standard = LOWEST.get(len(cells))
        if len(fits) == 1:
            lowest = fits[0]
        elif strict:
            raise ValueError('keyboard octave is uncertain; pass --lowest NOTE or --anchor NOTE@X')
        elif standard in fits:
            lowest = standard
        else:
            mid = (cells[0] + cells[-1]) / 2
            lowest = 60 + first - 12 * round((mid - cells[0] - pattern) / 7)
            log(f'warning: keyboard octave is uncertain, guessed lowest key {name(lowest)}; verify with --lowest or --anchor')
    base = lowest - keys[0][0]
    if not 0 <= lowest <= base + keys[-1][0] <= 127:
        raise ValueError('calibrated keyboard falls outside MIDI notes 0–127')
    return [(base + p, x, black) for p, x, black in keys], t


def bar_rows(still, top):
    """Rows the bars pass through: below the very top, or below sheet music shown above the bars (a bright band across the frame), and clear of the hit flares just above the keys."""
    h = len(still); m = still.mean(1); lo, y = int(0.04 * h), top - int(0.06 * h)
    while y > lo and m[y] < 160: y -= 1
    if lo < y < top - int(0.2 * h): lo = y + int(0.02 * h)
    return np.arange(lo, top - int(0.06 * h), max(2, h // 135))


def lit_up(sig):
    """A title card, flash or end screen (fading ones too) lights much of the bar area at once. Bars never do: in music frames of 7 test videos at most 24% of it rose 25 above the still frame, cards and fades 35-100%."""
    return (sig > 25).mean() > 0.35


def bar_speed(cap, fps, ys, bg, seconds=20, *, progress=None):
    """Bar speed in px/frame along y (negative when bars rise from the keys), from how long the same pattern takes to get from one row to the next."""
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); n = min(total, int(seconds * fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, total // 2 - n // 2))
    pick = np.linspace(0, len(ys) - 1, 8).astype(int); sig = []
    if progress:
        progress('speed', 0, n)
    for _ in range(n):
        ok, f = cap.read()
        if not ok: break
        sig.append(np.clip(value(f[ys[pick]]).astype(int) - bg[pick], 0, None))
        if progress and (len(sig) % 120 == 0 or len(sig) == n):
            progress('speed', len(sig), n)
    sig = np.array(sig, np.float32)                            # frames x rows x width
    sig[[lit_up(s) for s in sig]] = 0                          # a card or flash changes every row at once: no motion, a false lag 0
    sig -= sig.mean(0)
    F = np.fft.rfft(sig, 2 * len(sig), axis=0)
    dy, lag = [], []; m = len(sig) // 3                         # not c[-len(sig) // 3:]: that floors to one lag more than m
    for k in range(1, len(pick)):                              # each sampled row against the next: short lags, any speed
        c = np.fft.irfft((np.conj(F[:, k - 1]) * F[:, k]).sum(1))  # correlation by lag, summed over all columns
        c = np.r_[c[-m:], c[:m]]; L = int(np.argmax(c))
        if 0 < L < len(c) - 1: L += (c[L - 1] - c[L + 1]) / (2 * (c[L - 1] - 2 * c[L] + c[L + 1]))
        dy.append(ys[pick[k]] - ys[pick[k - 1]]); lag.append(L - m)
    dy, lag = np.array(dy, float), np.array(lag, float)
    # A pair of rows over moving scenery, or a pattern that repeats, can lock onto a wrong lag: keep the pairs that agree with the median speed when at least 5 of the 7 do
    nz = lag != 0; v0 = np.median(dy[nz] / lag[nz]) if nz.any() else 0
    good = np.abs(dy / v0 - lag) < 3 if v0 else nz
    if good.sum() >= 5: dy, lag = dy[good], lag[good]
    v = (dy * lag).sum() / (lag * lag).sum()
    spread = np.abs(dy / v - lag).max()
    log(f'bar speed {v:+.3f} px/frame ({"falling" if v > 0 else "rising"}), worst of {len(dy)}/{len(pick) - 1} row pairs disagrees by {spread:.1f} frames')
    assert abs(v) > 0.2 and spread < 3, 'could not find moving bars above the keyboard'
    return v


class BarEvidence:
    """Keep row samples at their fractional arrival phases before the frame median."""

    phases = 4
    no_hue = 255

    def prepare(self, arrivals, length, width):
        fraction = arrivals - np.rint(arrivals)
        phase = np.clip(((fraction + 0.5) * self.phases).astype(int), 0, self.phases - 1)
        self.rows = [np.flatnonzero(phase == i) for i in range(self.phases)]
        self.stride = max(1, width // 500)
        self.samples = np.zeros((length, self.phases, len(range(0, width, self.stride))), np.uint8)
        self.hues = np.full(self.samples.shape, self.no_hue, np.uint8)
        self.valid = np.zeros((length, self.phases), bool)

    def foreground_hues(self, pixels, signal):
        hsv = cv2.cvtColor(pixels[:, ::self.stride], cv2.COLOR_BGR2HSV)
        colored = (signal[:, ::self.stride] >= 16) & (hsv[..., 1] >= 100) & (hsv[..., 2] >= 26)
        # Move the wrap away from red so the median of two near-red hues is still red.
        return np.where(colored, (hsv[..., 0] + 15) % 180, self.no_hue)

    def emit(self, index, pixels, hues, good, seen):
        for phase, rows in enumerate(self.rows):
            usable = rows[good[rows]]
            if len(usable) >= 3 and len(usable) > seen[rows].sum() / 2:
                self.samples[index, phase] = np.median(pixels[usable, ::self.stride], axis=0)
                palette = hues[usable]
                middle = len(palette) // 2
                palette.partition(middle, axis=0)
                self.hues[index, phase] = palette[middle]
                self.valid[index, phase] = True

    def lane(self, start, end, center, width):
        # A printed letter can dim the center while the edges of its bar stay bright.
        left = max(0, int(np.ceil((center - 0.33 * width) / self.stride)))
        right = min(self.samples.shape[2], int((center + 0.33 * width) / self.stride) + 1)
        if right - left < 2:
            return None
        pixels = self.samples[start:end, :, left:right]
        return pixels.max(axis=2).ravel(), self.valid[start:end].ravel()

    def bridges(self, start, end, center, width, left, right, threshold):
        """Check whether the same bar body extends through a candidate cut."""
        valid = self.valid[start:end].ravel()
        before = slice(max(0, left - 2 * self.phases), left)
        after = slice(right, right + 2 * self.phases)
        inside = slice(left, right)
        if not (valid[before].any() and valid[inside].any() and valid[after].any()):
            return False
        # Require evidence in every video frame of the gap, including partial ends.
        for frame in range(left // self.phases, (right - 1) // self.phases + 1):
            low, high = frame * self.phases, (frame + 1) * self.phases
            if not valid[max(left, low):min(right, high)].any():
                return False
        lo = max(0, int(np.ceil((center - .51 * width) / self.stride)))
        hi = min(self.samples.shape[2], int((center + .51 * width) / self.stride) + 1)
        if lo >= hi:
            return False
        x = np.arange(lo, hi) * self.stride - center
        stripe = self.samples[start:end, :, lo:hi].reshape(-1, hi - lo)
        edge_before = np.median(stripe[before][valid[before]], axis=0)
        edge_after = np.median(stripe[after][valid[after]], axis=0)
        floor = max(24, .40 * threshold)
        shared = np.minimum(edge_before, edge_after) >= floor
        floor = np.maximum(floor, .55 * np.maximum(edge_before, edge_after))
        continuous = shared & (stripe[inside][valid[inside]] >= floor).all(axis=0)
        if continuous[x <= -.30 * width].any() and continuous[x >= .30 * width].any():
            return True
        # A label can cover one edge of a narrow bar. A single bright edge can
        # also come from a neighbor, so require a wide strip reaching the core.
        full_body = shared & (np.minimum(edge_before, edge_after) >= .70 * threshold)
        for first, last in runs(continuous & full_body):
            span = (last - first) * self.stride
            if (last - first >= 2 and span >= max(.30 * width, .45 * full_body.sum() * self.stride)
                    and np.any(np.abs(x[first:last]) <= .15 * width)):
                return True
        # Bright outlines or dark print can destroy contrast without erasing the
        # bar's hue. Only accept color that continues across the lane's core.
        hue = self.hues[start:end, :, lo:hi].reshape(-1, hi - lo)
        prior = np.median(hue[before][valid[before]], axis=0)
        subsequent = np.median(hue[after][valid[after]], axis=0)
        middle = hue[inside][valid[inside]]
        color_matches = (full_body & (prior < 180) & (subsequent < 180)
                         & (np.abs((subsequent - prior + 90) % 180 - 90) <= 10))
        color_matches &= ((middle < 180) & (np.abs((middle - prior + 90) % 180 - 90) <= 10)).all(axis=0)
        return any(x[first] < 0 < x[last - 1] and last - first >= 3
                   and (last - first) * self.stride >= .35 * width
                   for first, last in runs(color_matches))


def read_roll(cap, ys, bg, v, top, *, color=False, evidence=None, progress=None):
    """Piano roll of the bars at the keyboard line: roll[T] is what reaches the keys at frame T + t0. Every row sees each bar at a different frame; shifted back by the travel time, the rows agree on bars and disagree on everything else (particles, sparks, flares), so their median keeps the bars."""
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    arrivals = (top - ys) / v
    shift = np.rint(arrivals).astype(int)                      # frames from passing row y to reaching the keys
    s0, s1 = shift.min(), shift.max(); B = s1 - s0 + 1; n = len(ys)
    buf = np.zeros((B, n, bg.shape[1]), np.uint8); got = np.zeros((B, n), bool); seen = np.zeros((B, n), bool)
    roll = np.zeros((total + B, bg.shape[1]), np.uint8); rows_i = np.arange(n)
    if evidence is not None:
        evidence.prepare(arrivals, len(roll), roll.shape[1])
        hue_buf = np.empty((B, n, evidence.samples.shape[-1]), np.uint8)
    if color:
        from color_tracks import ColorRoll
        colors = ColorRoll(len(roll), n, roll.shape[1])
    if progress:
        progress('read', 0, total)

    def emit(T):
        k = (T - s0) % B
        # Unknown when most of its rows saw a card: the few left all saw the same moment (say a title before it filled the screen)
        if got[k].sum() > seen[k].sum() / 2: roll[T - s0] = np.median(buf[k][got[k]], 0)
        if evidence is not None:
            evidence.emit(T - s0, buf[k], hue_buf[k], got[k], seen[k])
        got[k] = seen[k] = False

    f = 0
    while True:
        ok, frame = cap.read()
        if not ok: break
        k = (f + shift - s0) % B
        pixels = frame[ys]
        sig = np.clip(value(pixels).astype(int) - bg, 0, 255)
        seen[k, rows_i] = True
        if not lit_up(sig):
            buf[k, rows_i] = sig; got[k, rows_i] = True  # card frames are left to the other rows
            if evidence is not None:
                hue_buf[k, rows_i] = evidence.foreground_hues(pixels, sig)
            if color:
                colors.sample(frame, ys, sig, f + shift - s0)
        emit(f + s0)                                           # the last row for this keyboard frame just arrived
        f += 1
        if progress and f % 120 == 0:
            progress('read', f, total)
        if f % 600 == 0: log(f'  read {f}/{total} frames')
    if progress:
        progress('read', f, total)
    for T in range(f + s0, f + s1): emit(T)
    result = (roll[:f + B - 1], s0)
    return (*result, colors) if color else result


def otsu(vals):
    hist = np.bincount(vals, minlength=256).astype(float); p = hist / hist.sum(); best, th = -1, 128
    for t in range(1, 255):
        w0, w1 = p[:t].sum(), p[t:].sum()
        if w0 == 0 or w1 == 0: continue
        m0 = (np.arange(t) * p[:t]).sum() / w0; m1 = (np.arange(t, 256) * p[t:]).sum() / w1
        if w0 * w1 * (m0 - m1) ** 2 > best: best, th = w0 * w1 * (m0 - m1) ** 2, t
    return th


def bar_threshold(v):
    """Brightness a bar must reach, from the bright roll pixels v: Otsu's split between background and bars. When one hand's bars are drawn much darker they form their own peak under that split (Canon in D: 123 against a split at 134), and the valley below that peak is used instead."""
    th = max(otsu(v), 40)
    h = np.convolve(np.bincount(v, minlength=256).astype(float), np.ones(9) / 9, 'same')
    lo = th // 2; p = lo + int(np.argmax(h[lo:th]))
    below = h[lo:p].min() if p > lo + 4 else h[p]; above = h[p:th + 1].min()
    if h[p] > 4 * max(below, above, 1) and h[p - 8:p + 9].sum() > 0.02 * h[16:].sum(): return lo + int(np.argmin(h[lo:p]))
    return th


def junk_boxes(bright, ww, fps):
    """Boxes (first row, end row, x0, x1) around pop-ups, flashes and end screens in the roll: a run lit across more than 6 white keys in one row, which separate bars never make. Long ones get a margin for fading edges."""
    wide = [[(s, e) for s, e in runs(r) if e - s > 6 * ww] for r in bright]
    boxes = []
    for a, b in runs(np.array([bool(w) for w in wide])):
        x0 = min(s for T in range(a, b) for s, _ in wide[T]); x1 = max(e for T in range(a, b) for _, e in wide[T])
        while a > 0 and bright[a - 1, x0:x1].mean() > 0.5: a -= 1         # a ragged or fading edge: text and streaks
        while b < len(bright) and bright[b, x0:x1].mean() > 0.5: b += 1    # break the wide run, the area stays lit
        m = int(0.5 * fps) if b - a > 3 else 0
        boxes.append((max(0, a - m), min(len(bright), b + m), max(0, int(x0 - ww)), int(x1 + ww)))
    return boxes


def fit_keys(roll, keys):
    """Keys with their centres moved onto the bars, for videos that draw the bars to a slightly different scale than the keyboard picture under them (La Campanella by Kassia: 1.8% narrower, so bars high and low on the keyboard land between two keys). The scale is the bars' own octave, where their positions repeat; then a shift within a quarter white key. Nothing changes below a quarter key of drift at the keyboard ends: in 19 other test videos the bars' octave matched the keys' to 0.7%."""
    centers = np.array([x for _, x, _ in keys]); white = ~np.array([b for _, _, b in keys]); ww = np.median(np.diff(centers[white]))
    c = [(s + e) / 2 for r in roll > max(otsu(roll[roll > 15]), 40) for s, e in runs(r) if 0.4 * ww < e - s < 1.3 * ww]  # one bar wide
    h = np.convolve(np.bincount(np.round(c).astype(int), minlength=roll.shape[1] + 1).astype(float), np.ones(3) / 3, 'same')
    L = np.arange(int(0.95 * 7 * ww), int(1.05 * 7 * ww) + 1)
    ac = np.array([(h[:-l] * h[l:]).sum() for l in L]); k = int(np.argmax(ac))
    if not 0 < k < len(L) - 1: return keys
    d = ac[k - 1] - 2 * ac[k] + ac[k + 1]
    a = (L[k] + ((ac[k - 1] - ac[k + 1]) / (2 * d) if d else 0)) / (7 * ww)
    if abs(a - 1) * white.sum() / 2 < 0.25: return keys
    mid = centers.mean(); g = np.sqrt(h)
    b = max(np.arange(-0.25 * ww, 0.25 * ww, 0.5), key=lambda b: g[np.clip(np.round(mid + a * (centers - mid) + b).astype(int), 0, len(g) - 1)].sum())
    log(f'key centres fitted to the bars: scale {a:.3f}, shift {b:+.1f} px')
    return [(p, mid + a * (x - mid) + b, bl) for p, x, bl in keys]


def crosses_junk(start, end, center, junk):
    return any(a <= end and start < b and x0 <= center < x1 for a, b, x0, x1 in junk)


def reconnect_fragmented_bars(notes, lanes, fps, th, junk, evidence, offset):
    """Reconnect notes only when light joins both edges across a short missing section."""
    limit = max(1, round(.045 * fps))
    phases = evidence.phases
    repaired = []
    for start, end, pitch in notes:
        if repaired and repaired[-1][2] == pitch:
            previous_start, previous_end, _ = repaired[-1]
            center, width = lanes[pitch]
            if 0 < start - previous_end <= limit and not crosses_junk(previous_end, start, center, junk):
                first = max(previous_start, previous_end - 2)
                last = min(end, start + 2)
                if evidence.bridges(first + offset, last + offset, center, width,
                                    (previous_end - first) * phases, (start - first) * phases, th):
                    repaired[-1] = (previous_start, end, pitch)
                    continue
        repaired.append((start, end, pitch))
    return repaired


def split_repeated_bars(notes, lanes, fps, th, junk, evidence, offset, weak_seams=None):
    """Split a held candidate only when several source rows agree on a brief dark seam."""
    phases = evidence.phases
    minimum = max(2, round(0.035 * fps))
    repaired = []
    for start, end, pitch in notes:
        center, width = lanes[pitch]
        cuts = []
        if end - start >= 2 * minimum:
            lane = evidence.lane(start + offset, end + offset, center, width)
            if lane is not None:
                values, valid = lane
                strong = repeat_boundaries(values, valid, phases, th)
                cuts = [(left, right, True) for left, right in strong]
                if weak_seams is not None:
                    tentative = repeat_boundaries(values, valid, phases, th, tentative=True)
                    cuts.extend((left, right, False) for left, right in tentative
                                if not any(left < stop and begin < right for begin, stop in strong))
        last = start
        for left, right, strong in sorted(cuts):
            off = start + round(left / phases - .5)
            on = start + round(right / phases - .5)
            if off - last < minimum or end - on < minimum:
                continue
            if crosses_junk(off, on, center, junk) or evidence.bridges(
                start + offset, end + offset, center, width, left, right, th,
            ):
                continue
            if not strong:
                # A shallow or very brief dip needs independent audio evidence.
                weak_seams.setdefault(pitch, []).append((off, on))
                continue
            repaired.append((last, off, pitch))
            last = on
        repaired.append((last, end, pitch))
    return repaired


def repeat_boundaries(values, valid, phases, threshold, *, tentative=False):
    """Find dark subframe intervals surrounded by the bright body of the same bar."""
    if not valid.any():
        return []
    body = np.percentile(values[valid], 75)
    if body < threshold:
        return []
    bright = valid & (values >= .65 * body)
    cuts = []
    dark = min(.50 * body, max(20, .65 * threshold)) if tentative else min(.38 * body, max(20, .55 * threshold))
    minimum_phases = 1 if tentative else 2
    for left, right in runs(valid & (values < dark)):
        if right - left < minimum_phases or right - left > 2 * phases:
            continue
        before = bright[max(0, left - 2 * phases):left]
        after = bright[right:right + 2 * phases]
        if before.sum() < phases or after.sum() < phases or not (before[-2:].any() and after[:2].any()):
            continue
        cuts.append((left, right))
    return cuts


def bars_to_notes(roll, keys, fps, th=None, *, evidence=None, offset=0, progress=None, report=None, weak_seams=None):
    """Notes (start frame, end frame, midi) from the roll. Each row's bright runs go to the key whose centre is nearest; a run too wide for one bar is split over the set of keys whose bars fit it best."""
    centers = np.array([x for _, x, _ in keys]); black = np.array([b for _, _, b in keys])
    ww = np.median(np.diff(centers[~black]))
    junk = junk_boxes(roll > max(otsu(roll[roll > 15]), 40), ww, fps)
    if not th:  # measured without the junk, which can be far brighter than any bar
        ok = np.ones(roll.shape, bool)
        for a, b, x0, x1 in junk: ok[a:b, x0:x1] = False
        v = roll[ok]; th = bar_threshold(v[v > 15]); del ok, v
    # Hysteresis: a bar is a bright core plus whatever dimmer pixels connect to it (some bars start dim, or dim on one side, where the background was bright)
    n, lab = cv2.connectedComponents((roll > 0.55 * th).astype(np.uint8), connectivity=4)
    keep = np.zeros(n, bool); keep[np.unique(lab[roll > th])] = True; keep[0] = False
    mask = keep[lab]; del lab
    for a, b, x0, x1 in junk:  # inside a box only what is held straight through it survives
        mask[a:b, x0:x1] = (mask[a - 1, x0:x1] if a > 0 else False) & (mask[b, x0:x1] if b < len(mask) else False)
    width = {False: 1.1 * ww, True: 0.65 * ww}                 # first guess of bar widths, measured below
    def joined(rr):
        # a letter printed on a bar splits it into pieces; pieces that together fit one bar are one bar
        out = []
        for s, e in rr:
            if out and e - out[-1][0] <= 1.1 * ww: out[-1] = (out[-1][0], e)
            else: out.append((s, e))
        return out
    rows = [[(s, e) for s, e in joined(runs(r)) if e - s > 0.3 * ww] for r in mask]
    singles = {False: [], True: []}
    for rr in rows:
        for s, e in rr:
            if e - s < 1.45 * ww:
                singles[bool(black[np.argmin(np.abs(centers - (s + e) / 2))])].append(e - s)
    for b in (False, True):
        if len(singles[b]) > 20: width[b] = np.percentile(singles[b], 75)  # upper quartile: bar ends taper

    def keys_for(s, e):
        if e - s < min(1.45 * ww, 1.15 * width[False]): return [int(np.argmin(np.abs(centers - (s + e) / 2)))]
        near = [i for i in range(len(keys)) if s - 0.3 * ww < centers[i] < e + 0.3 * ww]
        best = min((c for r in (1, 2, 3, 4) for c in itertools.combinations(near, r)),
                   key=lambda c: abs(s - min(centers[i] - width[black[i]] / 2 for i in c))
                   + abs(e - max(centers[i] + width[black[i]] / 2 for i in c)) + 0.2 * ww * len(c))
        return list(best)

    on = np.zeros((len(roll), len(keys)), bool); owner = {}
    if progress:
        progress('match', 0, len(rows))
    for T, rr in enumerate(rows):
        for s, e in rr:
            ks = keys_for(s, e)
            on[T, ks] = True
            for i in ks: owner[T, i] = (s, e, tuple(ks))
        if progress and ((T + 1) % 600 == 0 or T + 1 == len(rows)):
            progress('match', T + 1, len(rows))
    notes = []
    if progress:
        progress('notes', 0, len(keys))
    for i in range(len(keys)):
        for s, e in runs(on[:, i]):
            if e - s < 3:
                # a short piece where two bars touch end to start belongs to the neighbour, not to this key, unless every row of it is one whole bar of this key (fast notes last 2 frames at 25 fps)
                x0, x1, ks = owner[s, i]
                touch = [T for T in (s - 1, e) if 0 <= T < len(rows) and any(
                    a < x1 and x0 < b and keys_for(a, b) != list(ks) for a, b in rows[T])]
                whole = all(len(owner[T, i][2]) == 1 and abs(sum(owner[T, i][:2]) / 2 - centers[i]) < 0.25 * ww
                            and 0.7 < (owner[T, i][1] - owner[T, i][0]) / width[black[i]] < 1.3 for T in range(s, e))
                # one frame: only a clean full-brightness bar, and only while a frame is long enough to be a note (staccato at 30 fps; a 60 fps frame is a glitch)
                if (touch and not whole) or (e - s < 2 and (touch or not whole or fps > 32 or roll[s, x0:x1].max() < 1.3 * th)): continue
            single = [owner[T, i][1] - owner[T, i][0] for T in range(s, e) if len(owner[T, i][2]) == 1]
            if len(single) > (e - s) / 2 and np.median(single) < 0.6 * width[black[i]]: continue  # thinner than any bar: text, sparks
            if not single:
                # Only ever seen as part of a wider run, in the middle of a neighbour's bar that sticks out on both sides by more than this piece is long: the neighbour's glow, not a bar.
                # ponytail: also drops a real short note under a held neighbour key (a trill on a held note)
                partners = {j for T in range(s, e) for j in owner[T, i][2] if j != i}
                d = max(3, e - s)
                if any(s >= d and on[s - d:s, j].all() and on[e:e + d, j].all() for j in partners): continue
            notes.append((s, e, keys[i][0]))
        if progress and ((i + 1) % 5 == 0 or i + 1 == len(keys)):
            progress('notes', i + 1, len(keys))
    log(f'threshold {th}, {len(junk)} pop-ups/flashes skipped, bar widths white {width[False]:.0f} black {width[True]:.0f} px, {len(notes)} notes')
    if evidence is not None and notes:
        if progress:
            progress('verify')
        lanes = {pitch: (center, width[black]) for pitch, center, black in keys}
        joined = reconnect_fragmented_bars(notes, lanes, fps, th, junk, evidence, offset)
        verified = split_repeated_bars(joined, lanes, fps, th, junk, evidence, offset, weak_seams)
        recovered, merged = len(verified) - len(joined), len(notes) - len(joined)
        log(f'visual repeat check: {recovered} attacks recovered, {merged} false cuts removed')
        if report is not None:
            report.update(visual_recovered=recovered, visual_merged=merged)
        notes = verified
    return sorted(notes)


def add_midi_events(track, notes, velocity, channel=0):
    ev = []
    for s, e, p in notes:
        ev += [(s, 1, mido.Message('note_on', channel=channel, note=p, velocity=velocity)),
               (e, 0, mido.Message('note_off', channel=channel, note=p, velocity=0))]
    ev.sort(key=lambda x: (x[0], x[1]))
    last = 0  # 960 ticks per second
    for t, _, msg in ev:
        tick = int(round(max(t, 0) * 960)); track.append(msg.copy(time=tick - last)); last = tick


def write_midi(notes, path, velocity=80, *, families=None):
    """Write the legacy track or one track per color family plus an unassigned track."""
    out = mido.MidiFile(ticks_per_beat=480)
    conductor = out.add_track()
    conductor.append(mido.MetaMessage('set_tempo', tempo=500000))
    if families is None:
        add_midi_events(conductor, notes, velocity)
    else:
        groups = {}
        for s, e, p, color in notes:
            groups.setdefault(color, []).append((s, e, p))
        ordered = sorted(groups, key=lambda group: families[group]['position'] if group is not None else float('inf'))
        channels = (channel for channel in range(16) if channel != 9)
        info = []
        for group, channel in zip(ordered, channels, strict=False):
            family = families[group] if group is not None else {'color': None, 'hand': ''}
            track = out.add_track(HAND_NAMES.get(family['hand']))
            add_midi_events(track, groups[group], velocity, channel)
            info.append({'track': len(out.tracks) - 1, 'color': family['color'], 'hand': family['hand']})
        if len(info) != len(groups):
            raise ValueError('too many color tracks for separate MIDI channels')
        with open(os.path.splitext(path)[0] + '.tracks.json', 'w', encoding='utf-8') as sidecar:
            json.dump(info, sidecar, indent=2)
        log(f'MIDI: {len(info)} note track(s), {len(groups.get(None, []))} notes without a color assignment')
    out.save(path)


def note_number(text):
    """'A0', 'C#4', 'Bb3' (middle C is C4) or a MIDI number"""
    m = re.fullmatch(r'([A-Ga-g])([#b]?)(-?\d)', text.strip())
    if not m: return int(text)
    return NAMES.index(m[1].upper()) + {'#': 1, 'b': -1, '': 0}[m[2]] + 12 * (int(m[3]) + 1)


def key_range(spec):
    """'61' or 'C2-C7' -> (lowest, highest) MIDI note"""
    spec = spec.strip()
    if spec in KEYBOARDS: spec = '-'.join(KEYBOARDS[spec])
    m = re.fullmatch(r'(.+?\d)\s*-\s*(.+)', spec)
    if not m: raise ValueError(f'keyboard {spec!r}: use one of {", ".join(KEYBOARDS)} or a range like C2-C7')
    lo, hi = note_number(m[1]), note_number(m[2])
    if hi - lo < 11: raise ValueError(f'keyboard {spec!r} is smaller than an octave')
    return lo, hi


def calibration_note(text):
    p = note_number(text)
    if not 0 <= p <= 127:
        raise ValueError('expected a note in MIDI range 0–127')
    return p


def keyboard_anchor(text):
    try:
        note, x = text.rsplit('@', 1)
        p, x = calibration_note(note), float(x)
        if np.isfinite(x) and x >= 0:
            return p, x
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('use NOTE@X, e.g. C4@622, with X in source-image pixels from the left')


def keyboard_band(text):
    """Parse two vertical image positions in pixels or in percent of the source height."""
    coord = r'([0-9]+(?:[.,][0-9]+)?%|[0-9]+)'
    match = re.fullmatch(rf'{coord}\s*:\s*{coord}', text.strip())
    if match:
        first, last = match.groups()
        try:
            if first.endswith('%') and last.endswith('%'):
                start, stop = (float(part[:-1].replace(',', '.')) for part in (first, last))
                if 0 <= start < stop <= 100:
                    return start, stop, True
            elif not first.endswith('%') and not last.endswith('%'):
                start, stop = int(first), int(last)
                if start < stop:
                    return start, stop, False
        except ValueError:
            pass
    raise argparse.ArgumentTypeError('use TOP:BOTTOM in source pixels (222:450) or percent (30.5%:62%)')


def fold(notes, lo, hi):
    """Move notes outside lo..hi by whole octaves until they fit (same note name, so the harmony stays); a note landing on the same key while it is already down merges into it."""
    moved = [[s, e, p + 12 * max(0, -((p - lo) // 12)) - 12 * max(0, -((hi - p) // 12)), *attributes]
             for s, e, p, *attributes in notes]
    moved.sort(key=lambda n: (n[2], n[0])); out = []
    for n in moved:
        if out and out[-1][2] == n[2] and n[0] < out[-1][1]:
            out[-1][1] = max(out[-1][1], n[1])
            if len(n) == 4 and out[-1][3] != n[3]:
                out[-1][3] = None  # a folded collision has no single source color
        else: out.append(n)
    log(f'keyboard {name(lo)}-{name(hi)}: {sum(not lo <= p <= hi for _, _, p, *_ in notes)} notes moved by octaves, '
        f'{len(notes) - len(out)} merged into a note already sounding')
    return sorted((tuple(n) for n in out), key=lambda n: n[:3])


def find_mscore():
    for c in MSCORE:
        if c and (shutil.which(c) or os.path.isfile(c)): return shutil.which(c) or c


def soundfont():
    for p in (os.environ.get('YTPIANO2SHEET_SF2', ''), os.path.join(CACHE, os.path.basename(SF2_URL))):
        if p and os.path.isfile(p): return p


def missing(formats):
    """What the requested formats need and this machine lacks: {name: install command, 'download' or None}"""
    brew = sys.platform == 'darwin' and shutil.which('brew'); apt = shutil.which('apt-get')
    pkg = lambda b, a: ['brew', 'install'] + b.split() if brew else ['sudo', 'apt-get', 'install', '-y', a] if apt else None
    need = {}
    if {'pdf', 'mscz'} & formats and not find_mscore(): need['MuseScore'] = pkg('--cask musescore', 'musescore3')
    if {'wav', 'm4a'} & formats:
        if not shutil.which('fluidsynth'): need['fluidsynth'] = pkg('fluid-synth', 'fluidsynth')
        if not soundfont(): need['soundfont'] = 'download'
    if 'm4a' in formats and not shutil.which('ffmpeg'): need['ffmpeg'] = pkg('ffmpeg', 'ffmpeg')
    return need


def describe(need):
    for what, cmd in need.items():
        how = f'download {SF2_URL} to {CACHE}' if cmd == 'download' else ' '.join(cmd) if cmd else f'install by hand: {HINTS[what]}'
        log(f'missing: {what} ({how})')


def install(need):
    import urllib.request
    for what, cmd in need.items():
        if cmd == 'download':
            os.makedirs(CACHE, exist_ok=True); dst = os.path.join(CACHE, os.path.basename(SF2_URL))
            log(f'downloading the soundfont (32 MB) to {dst}')
            urllib.request.urlretrieve(SF2_URL, dst + '.part'); os.replace(dst + '.part', dst)
        elif cmd:
            log('running: ' + ' '.join(cmd)); subprocess.run(cmd, check=True)
        else:
            sys.exit(f'{what} has to be installed by hand: {HINTS[what]}')


def render(notes, stem, formats):
    """Audio of the notes. The bars show key presses, not the sustain pedal, so for listening each note rings on until the next note in the same hand (split at middle C), for at most 2 s."""
    import tempfile
    ring = []
    for right in (True, False):
        hand = [n for n in notes if (n[2] >= 60) == right]; starts = sorted({n[0] for n in hand})
        for s, e, p in hand:
            k = bisect.bisect_right(starts, s + 1e-6); nxt = starts[k] if k < len(starts) else e
            ring.append((s, max(e, min(nxt, s + 2.0)), p))
    wav = stem + '.wav'
    with tempfile.TemporaryDirectory() as tmp:
        write_midi(ring, os.path.join(tmp, 'ring.mid'))
        subprocess.run(['fluidsynth', '-ni', '-g', '0.8', '-r', '44100', '-F', wav, soundfont(), os.path.join(tmp, 'ring.mid')],
                       check=True, capture_output=True)
    if 'm4a' in formats:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', wav, '-c:a', 'aac', '-b:a', '192k', stem + '.m4a'], check=True)
    if 'wav' not in formats: os.remove(wav)


def ask(question, default):
    """Ask on a terminal; anywhere else (scripts, Claude) take the default."""
    if not (sys.stdin.isatty() and sys.stderr.isatty()): return default
    print(f'{question} [{default}]: ', end='', file=sys.stderr, flush=True)
    try:
        return input().strip() or default
    except EOFError:
        return default


def review(roll, notes, keys, fps, t0, folder, seconds=8):
    """Images of the roll with the notes drawn on, for checking by eye."""
    os.makedirs(folder, exist_ok=True)
    pos = {p: x for p, x, _ in keys}; lo, hi = min(n[2] for n in notes), max(n[2] for n in notes)
    x0, x1 = max(0, int(pos[lo]) - 40), int(pos[hi]) + 40; step = int(seconds * fps); sy = max(1, round(720 / step))
    for k, f0 in enumerate(range(max(0, notes[0][0] - int(fps)), notes[-1][1] + 1, step)):
        img = cv2.cvtColor(cv2.resize(roll[f0:f0 + step, x0:x1], None, fx=1, fy=sy, interpolation=cv2.INTER_NEAREST), cv2.COLOR_GRAY2BGR) // 4 * 3
        for s, e, p in notes:
            if e > f0 and s < f0 + step:
                c = (0, 140, 255) if p % 12 in BLACK else (0, 220, 0); x = int(pos[p]) - x0
                cv2.rectangle(img, (x - 9, (s - f0) * sy), (x + 9, (e - f0) * sy), c, 1)
                cv2.putText(img, name(p), (x - 9, (s - f0) * sy - 2), 0, 0.3, c, 1)
        for sec in range(int((f0 + t0) / fps) + 1, int((f0 + step + t0) / fps) + 1):
            y = int((sec * fps - t0 - f0) * sy); cv2.line(img, (0, y), (10, y), (255, 255, 255), 1)
            cv2.putText(img, f'{sec // 60}:{sec % 60:02d}', (12, y + 4), 0, 0.4, (255, 255, 255), 1)
        cv2.imwrite(os.path.join(folder, f'{k:03d}.png'), img)


def keyboard_review(img, keys, top, path):
    """Mark key centres at the keyboard top, with black and white names on separate rows."""
    img = img.copy()
    ww = np.median(np.diff([x for _, x, black in keys if not black]))
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = float(np.clip(ww / 52, 0.30, 0.65))
    for p, centre, black in keys:
        x = int(np.clip(round(centre), 0, img.shape[1] - 1))
        y = int(np.clip(top + (0.65 if black else 1.4) * ww + 10, 10, img.shape[0] - 4))
        color = (0, 170, 255) if black else (115, 245, 120)
        cv2.line(img, (x, top), (x, y - 10), (15, 15, 15), 3, cv2.LINE_AA)
        cv2.line(img, (x, top), (x, y - 10), color, 1, cv2.LINE_AA)
        label = name(p)
        width = cv2.getTextSize(label, font, scale, 1)[0][0]
        origin = (int(np.clip(x - width // 2, 0, max(0, img.shape[1] - width - 1))), y)
        cv2.putText(img, label, origin, font, scale, (15, 15, 15), 3, cv2.LINE_AA)
        cv2.putText(img, label, origin, font, scale, color, 1, cv2.LINE_AA)
    if not cv2.imwrite(path, img):
        raise OSError(f'could not write keyboard diagnostic: {path}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('src', nargs='?', help='YouTube (or any yt-dlp) link, or a video file')
    ap.add_argument('-f', '--formats', help=f'comma separated, any of: {", ".join(FORMATS)} (asked when run in a terminal, else mid,musicxml,pdf)')
    ap.add_argument('-k', '--keys', help='fold the notes onto your keyboard: ' + ', '.join(KEYBOARDS) + ' keys, or a range like C2-C7 (middle C = C4); default 88')
    ap.add_argument('-o', '--out', default='out', help='output folder (default: out)')
    ap.add_argument('--install', action='store_true', help='install missing prerequisites without asking')
    ap.add_argument('--check', action='store_true', help='only check the prerequisites for --formats, then exit')
    ap.add_argument('--lowest', type=calibration_note, help='lowest white key calibrated in the image, e.g. A0 or C2')
    ap.add_argument('--anchor', type=keyboard_anchor, help='labelled key centre as NOTE@X, e.g. C4@622 (source pixels from the left)')
    ap.add_argument('--keyboard-band', type=keyboard_band, help='select a keyboard when several are visible: strike line and bottom as TOP:BOTTOM (222:450 or 30.5%%:62%%)')
    ap.add_argument('--calibrate-only', action='store_true', help='diagnose the keyboard from a video or image without reading the bars')
    ap.add_argument('--strict-calibration', action='store_true', help='require a note reference if the keyboard could fit at several octaves')
    ap.add_argument('--color-tracks', action='store_true', help='export one MIDI track per bar color family')
    ap.add_argument('--no-audio-check', action='store_true', help='use visual verification only, even when the file has audio')
    ap.add_argument('--verification-report', help=argparse.SUPPRESS)
    ap.add_argument('--progress', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--meter', help='meter for the sheet: 3 or 4 (quarters per bar), or 6/8, 9/8, 12/8 (default: guessed, 3 or 4)')
    ap.add_argument('--key', help='key for the sheet, e.g. D, or d for D minor (default: guessed)')
    ap.add_argument('--start', type=float, default=0, help='skip the first SECONDS of the video (an intro, logo or title card)')
    ap.add_argument('--end', type=float, help='stop at SECONDS of the video (an outro, end card or credits)')
    ap.add_argument('--threshold', type=int, help='brightness a bar must reach (default: measured); lower it when dark bars are missed')
    a = ap.parse_args()
    progress = report_progress if a.progress else None
    if not a.src and not a.check: ap.error('give a link or a video file')
    requested = a.formats or ('review' if a.calibrate_only else
                              ask('Outputs, comma separated (' + ', '.join(FORMATS) + ')', 'mid,musicxml,pdf'))
    formats = {f.strip().lower().lstrip('.') for f in requested.split(',') if f.strip()}
    formats = {'mid' if f in ('midi', 'mid') else 'musicxml' if f in ('xml', 'mxl') else f for f in formats}
    if formats - set(FORMATS): ap.error(f'unknown format(s) {", ".join(sorted(formats - set(FORMATS)))}; pick from {", ".join(FORMATS)}')
    need = missing({'review'} if a.calibrate_only else formats)
    if a.check:
        describe(need); log('all prerequisites present' if not need else 'rerun with --install to install them')
        sys.exit(1 if need else 0)
    if not a.calibrate_only:
        try:
            lo, hi = key_range(a.keys or ask('Your keyboard: number of keys (' + ', '.join(KEYBOARDS) + ') or a range like C2-C7', '88'))
        except ValueError as err:
            ap.error(str(err))
    if need:
        describe(need)
        if not (a.install or ask('Install them now? (y/n)', 'n').lower().startswith('y')):
            sys.exit('stopped: missing prerequisites. Rerun with --install, or leave out the formats that need them.')
        install(need)
        if missing(formats): describe(missing(formats)); sys.exit('still missing after installing')

    path, title = fetch(a.src, os.path.join(CACHE, 'videos'))
    # One folder per song. yt-dlp writes | : ? as fullwidth in file names, so a cached file and its link name the same folder
    song = re.sub(r'\s+', ' ', re.sub(r'[\\/:*?"<>|｜：？＂／＼＊＜＞]', '', title)).strip()
    folder = os.path.join(a.out, song); os.makedirs(folder, exist_ok=True)
    is_image = a.calibrate_only and os.path.splitext(path)[1].lower() in ('.png', '.jpg', '.jpeg', '.webp', '.bmp')
    log(f'{"image" if is_image else "video"}: {path}')
    diagnostic = None
    with_diagnostic = a.calibrate_only or 'review' in formats
    if is_image:
        diagnostic = cv2.imread(path)
        if diagnostic is None:
            sys.exit('could not read the keyboard image')
        still = value(diagnostic)
    else:
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS)
        if progress:
            progress('sample', 0, 60)
        samples = sample_frames(cap, progress=progress)
        if not len(samples) or fps <= 0:
            cap.release()
            sys.exit('could not read video frames')
        still = np.median(samples, 0, overwrite_input=True).astype(np.uint8)
        del samples
        if with_diagnostic:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) // 2)
            ok, frame = cap.read()
            diagnostic = frame if ok else cv2.cvtColor(still, cv2.COLOR_GRAY2BGR)
    if progress:
        progress('keyboard')
    try:
        keys, top = keyboard(still, a.lowest, anchor=a.anchor, strict=a.strict_calibration, band=a.keyboard_band)
    except ValueError as err:
        sys.exit(f'keyboard calibration: {err}')
    detail = '' if is_image else f', {fps:g} fps'
    log(f'keyboard in the {"image" if is_image else "video"}: {len(keys)} keys {name(keys[0][0])}-{name(keys[-1][0])}, top at row {top}{detail}')
    if with_diagnostic:
        destination = folder if a.calibrate_only else os.path.join(folder, 'review')
        os.makedirs(destination, exist_ok=True)
        before = os.path.join(destination, 'keyboard-before-fit.png')
        keyboard_review(diagnostic, keys, top, before)
    if a.calibrate_only:
        if not is_image:
            cap.release()
        log(f'wrote {before} (before fitting to the bars)')
        return
    stem = os.path.join(folder, song + ('' if (lo, hi) == (21, 108) else f' ({hi - lo + 1} keys)'))
    ys = bar_rows(still, top)
    if a.keyboard_band is not None and len(ys) < 2:
        sys.exit('keyboard calibration: the chosen strike line leaves too little room above the keyboard to read the bars')
    bg = still[ys].astype(int)
    try:
        v = bar_speed(cap, fps, ys, bg, progress=progress)
    except AssertionError as err:
        sys.exit(str(err))
    with_colors = a.color_tracks and 'mid' in formats
    evidence = BarEvidence()
    roll, t0, *color_data = read_roll(cap, ys, bg, v, top, color=with_colors, evidence=evidence, progress=progress)
    cap.release()
    cut = max(0, int(a.start * fps) - t0); roll, t0 = roll[cut:], t0 + cut
    if a.end: roll = roll[:max(1, int(a.end * fps) - t0)]
    if progress:
        progress('align')
    keys = fit_keys(roll, keys)
    if 'review' in formats:
        keyboard_review(diagnostic, keys, top, os.path.join(destination, 'keyboard-after-fit.png'))
    if progress:
        progress('detect')
    report = {'audio_state': 'disabled', 'video_width': still.shape[1], 'video_height': still.shape[0],
              'video_fps': round(fps, 3)}
    weak_seams = None if a.no_audio_check else {}
    frames = bars_to_notes(roll, keys, fps, a.threshold, evidence=evidence, offset=cut,
                          progress=progress, report=report, weak_seams=weak_seams)
    del evidence
    if not frames: sys.exit('found the keyboard but no bars reaching it: no notes to write')
    if not a.no_audio_check:
        from audio_check import verify_attacks
        color_change = None
        if with_colors:
            from color_tracks import hue_distance
            visual_frames = frames

            def color_change(left, right):
                hues = color_data[0].note_hues((visual_frames[left], visual_frames[right]), keys, cut)
                first, second = hues
                return first is not None and second is not None and hue_distance(first, second) > 24

        frames, audio = verify_attacks(frames, path, fps, t0, color_change=color_change,
                                      progress=progress, weak_seams=weak_seams)
        report.update(audio)
        if audio['audio_state'] != 'no_candidates':
            status = {'not_enough_anchors': 'not enough clear notes to align sound and image',
                      'no_audio': 'no usable soundtrack', 'unaligned': 'sound and image did not align reliably'}
            detail = status.get(audio['audio_state'], f"{audio.get('audio_merged', 0)} unsupported cuts removed, "
                                f"{audio.get('audio_recovered', 0)} attacks recovered")
            log(f'audio repeat check: {detail}')
    notes = [((s + t0) / fps, (e + t0) / fps, p) for s, e, p in frames]
    families = None
    if with_colors:
        from color_tracks import color_families
        if progress:
            progress('colors')
        hues = list(color_data[0].note_hues(frames, keys, cut))
        groups, families = color_families(hues, notes)
        midi_notes = [(*note, group) for note, group in zip(notes, groups, strict=True)]
    else:
        midi_notes = notes
    if (lo, hi) != (21, 108) or not all(lo <= p <= hi for _, _, p in notes):
        midi_notes = fold(midi_notes, lo, hi)
        notes = [note[:3] for note in midi_notes] if with_colors else midi_notes
    if progress:
        progress('write')
    written = []
    if 'mid' in formats:
        write_midi(midi_notes, stem + '.mid', families=families); written.append(stem + '.mid')
        if with_colors:
            written.append(stem + '.tracks.json')
    if 'review' in formats:
        review(roll, frames, keys, fps, t0, os.path.join(folder, 'review')); written.append(os.path.join(folder, 'review/'))
    if {'musicxml', 'pdf', 'mscz'} & formats:
        import sheet
        written += sheet.write([(s, e, p, 80) for s, e, p in notes], stem, title, formats, find_mscore(), a.meter, a.key)
    if {'wav', 'm4a'} & formats:
        render(notes, stem, formats); written += [f'{stem}.{f}' for f in ('wav', 'm4a') if f in formats]
    if a.verification_report:
        with open(a.verification_report, 'w', encoding='utf-8') as file:
            json.dump(report, file)
    log('wrote:\n  ' + '\n  '.join(written))


if __name__ == '__main__':
    main()
