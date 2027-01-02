#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["numpy", "opencv-python-headless", "mido"]
# ///
"""Self-test: draw a falling-bars video with known notes, read it back, compare. Also checks the keyboard fold."""
import json, os, shutil, subprocess, sys, tempfile, wave
from collections import Counter
from unittest.mock import patch
import cv2, mido, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio_check import RATE, verify_attacks
import ytpiano2sheet as B
from color_tracks import color_families

W, H, FPS, V, TOP = 1280, 720, 30, 5.0, 600          # frame size, fps, bar speed px/frame, keyboard top row
WW = W / 52                                           # white key width; 88 keys, A0 at the left edge
NOTES = [  # (start s, length s, midi): a tune plus the hard cases
    (1.0, 0.5, 62), (1.5, 0.5, 64), (2.0, 0.5, 66), (2.5, 1.0, 67),             # stepwise, bars end to start
    (1.0, 1.5, 38), (1.0, 1.5, 45), (2.5, 1.0, 43),                              # bass
    (3.5, 0.6, 62), (3.5, 0.6, 64),                                              # adjacent whites at once
    (4.2, 0.6, 73), (4.2, 0.6, 74),                                              # black and white neighbours at once
    (5.0, 0.2, 69), (5.3, 0.2, 69), (5.6, 0.2, 69),                              # repeated note
    (6.0, 0.1, 70), (6.2, 1.2, 54), (6.2, 1.2, 58), (6.2, 1.2, 61),              # short black note, black chord
    (7.5, 0.5, 24), (7.5, 0.5, 100), (8.2, 0.8, 21), (8.2, 0.8, 108),            # keyboard ends
    (9.0, 2 / FPS, 83), (9.0 + 2 / FPS, 2 / FPS, 82), (9.0 + 4 / FPS, 2 / FPS, 84), (9.0 + 6 / FPS, 2 / FPS, 81),  # 2-frame notes, end to start
]


def white_index(p):  # white keys counted from A0
    return sum(1 for q in range(21, p) if q % 12 not in B.BLACK)


def key_x(p):
    if p % 12 not in B.BLACK: return (white_index(p) + 0.5) * WW
    off = {1: -0.12, 3: 0.12, 6: -0.15, 8: 0.0, 10: 0.15}[p % 12]  # black keys sit a little off the boundary, as on a piano
    return (white_index(p - 1) + 1 + off) * WW


def frame(f, rng, two_colors=False):
    img = np.full((H, W, 3), 8, np.uint8)
    t = f / FPS
    for s, d, p in NOTES:                              # bars: bottom reaches TOP at the onset
        bottom = TOP - (s - t) * FPS * V; top = bottom - d * FPS * V
        if bottom < 0 or top > TOP: continue
        w = (0.85 if p % 12 not in B.BLACK else 0.55) * WW; x = key_x(p)
        color = (255, 170, 45) if two_colors and p < 59 else (70, 90, 255)
        cv2.rectangle(img, (int(x - w / 2), int(max(top, 0))), (int(x + w / 2), int(min(bottom, TOP - 1))), color, -1)
    for s in (2.0, 4.0, 6.0):                          # bar lines: thin, full width, moving with the bars across held notes
        y = int(TOP - (s - t) * FPS * V)
        if 0 <= y < TOP - 2: img[y:y + 2] = 200
    if t < 0.2: img[:TOP] = 230                        # a flash over the whole bar area
    cv2.putText(img, 'TUTORIAL', (W - 260, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (230, 230, 230), 3)   # static overlay
    for _ in range(60):                                # particles
        y, x = rng.integers(0, TOP), rng.integers(0, W); cv2.circle(img, (int(x), int(y)), 2, (60, 140, 255), -1)
    img[TOP:] = 225                                    # keyboard
    img[TOP:TOP + 3] = (40, 120, 255)                  # glow line on the keys
    for k in range(1, 52): img[TOP + 3:, int(k * WW)] = 70
    for p in range(21, 109):
        if p % 12 in B.BLACK:
            x = key_x(p); img[TOP + 3:TOP + 75, int(x - 0.3 * WW):int(x + 0.3 * WW)] = 25
    return img


def keyboard_image(low, high, *, missing=(), extra=(), separators=True):
    """Draw a keyboard band with the centres displaced as on physical keys."""
    width = 30
    whites = [p for p in range(low, high + 1) if p % 12 not in B.BLACK]
    img = np.full((240, width * len(whites)), 12, np.uint8)
    img[120:, :] = 225
    centers = {}
    for i, p in enumerate(whites):
        centers[p] = (i + 0.5) * width
        x = (i + 1) * width
        if separators and i + 1 < len(whites):
            img[120:, x] = 62
        if i + 1 < len(whites) and (p + 1) % 12 in B.BLACK:
            offset = {1: -3, 3: 3, 6: -4, 8: 0, 10: 4}[p % 12 + 1]
            centers[p + 1] = x + offset
            if p + 1 not in missing:
                img[120:200, x + offset - 9:x + offset + 9] = 26
        if p in extra:
            img[122:198, x - 9:x + 9] = 24
    return img, centers


def check_keyboard():
    def assert_keys(keys, centers, exact=True):
        expected = list(sorted(centers))
        got = [p for p, _, _ in keys]
        assert len(got) == len(expected), (got, expected)
        assert (got == expected if exact else [p % 12 for p in got] == [p % 12 for p in expected]), (got, expected)
        assert max(abs(x - centers[p]) for (_, x, _), p in zip(keys, expected)) < 8

    for size in ('25', '49', '61', '88'):
        lo, hi = B.key_range(size)
        img, centers = keyboard_image(lo, hi)
        keys, top = B.keyboard(img)
        assert top == 120
        assert_keys(keys, centers)
    for lo in (48, 50, 52, 53, 55, 57, 59):
        img, centers = keyboard_image(lo, lo + 24, separators=False)
        assert_keys(B.keyboard(img)[0], centers, exact=False)

    img, centers = keyboard_image(43, 79, missing=(46, 61, 70), extra=(47, 59))
    img = img[:, 5:-4].copy()
    rng = np.random.default_rng(42)
    img = np.clip(img.astype(int) + rng.integers(-10, 11, img.shape), 0, 255).astype(np.uint8)
    centers = {p: x - 5 for p, x in centers.items()}
    assert_keys(B.keyboard(img, anchor=(60, centers[60]), strict=True)[0], centers)
    assert_keys(B.keyboard(img, lowest=43)[0], centers)

    def assert_calibration_error(text, image, **options):
        try:
            B.keyboard(image, **options)
        except ValueError as err:
            assert text in str(err), err
        else:
            raise AssertionError(f'expected calibration error: {text}')

    assert_calibration_error('ambiguous black-key pattern', img)
    assert_calibration_error('octave is uncertain', keyboard_image(43, 79)[0], strict=True)
    assert_calibration_error('does not match', img, lowest=44)
    assert_calibration_error('does not match', img, lowest=43, anchor=(72, centers[60]))

    img, centers = keyboard_image(60, 71, missing=(68, 70))
    assert_calibration_error('ambiguous black-key pattern', img)
    assert_keys(B.keyboard(img, lowest=60)[0], centers)

    upper, centers = keyboard_image(36, 84)
    lower = upper[114:] * 0.8
    stacked = np.vstack((upper, lower)).astype(np.uint8)
    assert B.keyboard(stacked)[1] == 246
    keys, top = B.keyboard(stacked, band=B.keyboard_band('120:240'))
    assert top == 120
    assert_keys(keys, centers)
    keys, top = B.keyboard(stacked, band=B.keyboard_band('33%:65%'))
    assert top == 121
    assert_keys(keys, centers)
    assert_calibration_error('inside the 366-pixel image', stacked, band=B.keyboard_band('120:380'))


def check_color_export(folder):
    notes = [(i / 10, i / 10 + 0.24, pitch) for i, pitch in
             enumerate((40, 42, 44, 58, 60, 63, 76, 80, 83, 87))]
    groups, families = color_families([104, 109, 112, 175, 2, 4, 43, 48, 47, None], notes)
    assert len(set(groups)) == 4 and len(set(groups[:3])) == 1 and len(set(groups[3:6])) == 1
    assert [families[group]['hand'] for group in (groups[0], groups[3], groups[6])] == ['left', '', 'right']
    assert groups[-1] is None

    plain = os.path.join(folder, 'plain.mid')
    colored = os.path.join(folder, 'colored.mid')
    B.write_midi(notes, plain)
    B.write_midi([(*note, group) for note, group in zip(notes, groups, strict=True)], colored, families=families)

    def events(path):
        counts = Counter()
        for track in mido.MidiFile(path).tracks:
            tick = 0
            for event in track:
                tick += event.time
                if event.type in ('note_on', 'note_off'):
                    counts[tick, event.type, event.note, event.velocity] += 1
        return counts

    assert events(plain) == events(colored)
    midi = mido.MidiFile(colored)
    assert [track.name for track in midi.tracks] == ['', 'Left hand', '', 'Right hand', '']
    assert len({event.channel for track in midi.tracks for event in track if event.type == 'note_on'}) == 4
    with open(os.path.join(folder, 'colored.tracks.json'), encoding='utf-8') as file:
        info = json.load(file)
    assert [track['track'] for track in info] == [1, 2, 3, 4] and info[-1]['color'] is None
    assert B.fold([(0, 1, 24, 10), (0.5, 2, 36, 20)], 36, 96) == [(0, 2, 36, None)]


def check_close_repetitions(tmp):
    """A half-frame gap can disappear in both frame medians, but not in the source rows."""
    height, top, speed = 140, 120, 7.3
    ys = np.arange(10, 106)
    keys = [(pitch, key_x(pitch), pitch % 12 in B.BLACK) for pitch in range(21, 109)]
    path = os.path.join(tmp, 'short-gap.mp4')
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, height))
    for frame_index in range(58):
        image = np.full((height, W, 3), 8, np.uint8)
        arrival = frame_index + (top - ys) / speed
        body = (arrival >= 22.1) & (arrival < 41.2)
        seam = ((arrival >= 31.23) & (arrival < 31.77)) | ((arrival >= 34.23) & (arrival < 34.77))
        for pitch in (61, 69):
            x = round(key_x(pitch))
            half_width = 7 if pitch == 61 else 10
            image[ys[body], x - half_width:x + half_width] = (32, 215, 54)
            if pitch == 61:
                # Almost touching bars in one lane.
                image[ys[body & seam], x - half_width:x + half_width] = 8
            else:
                # A dark label inside a held note is not a full-width interruption.
                image[ys[body & seam], x - 3:x + 4] = 8
        writer.write(image)
    writer.release()
    cap = cv2.VideoCapture(path)
    evidence = B.BarEvidence()
    roll, offset = B.read_roll(cap, ys, np.full((len(ys), W), 8), speed, top, evidence=evidence)
    cap.release()
    single_pass = B.bars_to_notes(roll, keys, FPS)
    assert Counter(pitch for _, _, pitch in single_pass) == {61: 1, 69: 1}, single_pass
    crop = 4
    verified = B.bars_to_notes(roll[crop:], keys, FPS, evidence=evidence, offset=crop)
    assert Counter(pitch for _, _, pitch in verified) == {61: 3, 69: 1}, verified
    attacks = [start + crop + offset for start, _, pitch in verified if pitch == 61]
    assert all(abs(actual - expected) < 1
               for actual, expected in zip(attacks, (22.1, 31.77, 34.77), strict=True)), attacks
    midi_path = os.path.join(tmp, 'short-gap.mid')
    notes = [((start + crop + offset) / FPS, (end + crop + offset) / FPS, pitch)
             for start, end, pitch in verified]
    B.write_midi(B.fold(notes, *B.key_range('61')), midi_path)
    attacks = Counter(event.note for event in mido.MidiFile(midi_path).tracks[0]
                      if event.type == 'note_on' and event.velocity)
    assert attacks == {61: 3, 69: 1}, attacks


def check_fragmented_bar(tmp, style='two edges'):
    """Keep real repeats and rejoin brief changes in the bar's appearance."""
    height, top, speed = 140, 120, 7.3
    ys = np.arange(10, 106)
    keys = [(pitch, key_x(pitch), pitch % 12 in B.BLACK) for pitch in range(21, 109)]
    x = round(key_x(66))
    path = os.path.join(tmp, 'fragmented-bar.mp4')
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, height))
    for frame_index in range(58):
        image = np.full((height, W, 3), 8, np.uint8)
        arrival = frame_index + (top - ys) / speed
        body = ((arrival >= 20.25) & (arrival < 28.5)) | ((arrival >= 29.5) & (arrival < 37.75))
        if style == 'one edge':
            label = (arrival >= 23.5) & (arrival < 24.5)
            image[ys[body & ~label], x - 7:x + 7] = (18, 134, 25)
            image[ys[body & ~label], x + 1:x + 5] = (30, 211, 45)
            image[ys[body & label], x - 7:x + 2] = (13, 89, 25)
        elif style == 'dark band':
            label = (arrival >= 23.5) & (arrival < 24.5)
            image[ys[body & ~label], x - 7:x + 7] = (32, 215, 54)
            image[ys[body & label], x - 7:x + 7] = (9, 48, 14)
        else:
            label = (arrival >= 23.6) & (arrival < 24.4)
            image[ys[body], x - 8:x + 8] = (16, 73, 22)
            image[ys[body & ~label], x - 5:x + 5] = (32, 215, 54)
        writer.write(image)
    writer.release()
    cap = cv2.VideoCapture(path)
    evidence = B.BarEvidence()
    roll, offset = B.read_roll(cap, ys, np.full((len(ys), W), 8), speed, top, evidence=evidence)
    cap.release()
    threshold = 155 if style == 'one edge' else 140
    assert len(B.bars_to_notes(roll, keys, FPS, th=threshold)) == 3
    if style == 'dark band':
        with patch.object(evidence, 'hues', np.full_like(evidence.hues, 255)):
            assert len(B.bars_to_notes(roll, keys, FPS, th=threshold, evidence=evidence)) == 3
    verified = B.bars_to_notes(roll, keys, FPS, th=threshold, evidence=evidence)
    assert [pitch for _, _, pitch in verified] == [66, 66], verified
    assert abs((verified[0][1] - verified[0][0]) - (verified[1][1] - verified[1][0])) <= 1, verified
    assert all(abs(start + offset - expected) < 1
               for (start, _, _), expected in zip(verified, (20.25, 29.5), strict=True)), verified


def check_audio_verification(tmp):
    brightness = np.full(24, 200, dtype=np.uint8)
    brightness[11] = 92
    valid = np.ones(24, dtype=bool)
    assert B.repeat_boundaries(brightness, valid, 4, 165) == []
    assert B.repeat_boundaries(brightness, valid, 4, 165, tentative=True) == [(11, 12)]
    anchors = [(12, 18, 60), (24, 30, 67), (37, 43, 76), (51, 57, 65), (65, 71, 72), (77, 83, 75), (89, 95, 75)]
    fragments = [(108, 111, 75), (112, 115, 75), (116, 123, 75)]
    true_repeats = [(133, 135, 80), (136, 138, 80), (139, 142, 80)]
    other_pitch = (112, 117, 69)  # Its attack must not confirm the false boundary on pitch 75.
    seen = sorted([*anchors, *fragments, *true_repeats, other_pitch])
    expected = sorted([*anchors, (108, 115, 75), fragments[-1], *true_repeats, other_pitch])
    origin = 4
    signal = np.zeros(6 * RATE, np.float32)
    for onset, release, pitch in expected:
        start = round(((onset + origin) / FPS + .08) * RATE)
        duration = (release - onset) / FPS
        t = np.arange(round((duration + .035) * RATE)) / RATE
        envelope = np.minimum(t / .005, 1) * np.exp(-1.3 * t - 90 * np.maximum(t - duration, 0))
        frequency = 440 * 2 ** ((pitch - 69) / 12)
        signal[start:start + len(t)] += .2 * envelope * np.sin(2 * np.pi * frequency * t)

    with patch('audio_check.decode_audio', return_value=signal):
        repaired, _ = verify_attacks(seen, 'unused.mp4', FPS, origin)
        assert repaired == expected, repaired
        separate_colors, _ = verify_attacks(seen, 'unused.mp4', FPS, origin, color_change=lambda *_: True)
        assert separate_colors == seen, separate_colors
        # A visible release before the next real attack can leave the two
        # fragments isolated from the rest of the group.
        pair = sorted((set(seen) - {fragments[1]}) | {(112, 113, 75)})
        expected_pair = sorted((set(expected) - {(108, 115, 75)}) | {(108, 113, 75)})
        repaired_pair, _ = verify_attacks(pair, 'unused.mp4', FPS, origin)
        assert repaired_pair == expected_pair, repaired_pair
        sparse_reference = [note for note in pair if note != anchors[-1]]
        unchanged_pair, _ = verify_attacks(sparse_reference, 'unused.mp4', FPS, origin)
        assert unchanged_pair == sparse_reference, unchanged_pair
        held = sorted((set(seen) - set(fragments)) | {(108, 123, 75)})
        reattacked, report = verify_attacks(
            held, 'unused.mp4', FPS, origin, weak_seams={75: [(112, 112), (116, 116)]},
        )
        expected_reattacked = sorted((set(expected) - {(108, 115, 75)}) | {(108, 116, 75)})
        assert reattacked == expected_reattacked and report['audio_recovered'] == 1, (reattacked, report)
    with patch('audio_check.decode_audio', return_value=np.roll(signal, RATE)):
        unaligned, _ = verify_attacks(seen, 'unused.mp4', FPS, origin)
        assert unaligned == seen, unaligned
    with patch('audio_check.decode_audio', return_value=None):
        no_audio, _ = verify_attacks(seen, 'unused.mp4', FPS, origin)
        assert no_audio == seen, no_audio

    if shutil.which('ffmpeg'):
        sound_path = os.path.join(tmp, 'attacks.wav')
        path = os.path.join(tmp, 'attacks.mp4')
        with wave.open(sound_path, 'wb') as sound:
            sound.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            sound.writeframes((signal * 32767).astype('<i2').tobytes())
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=128x144:r=30',
                        '-i', sound_path, '-c:v', 'mpeg4', '-c:a', 'aac', '-shortest', path], check=True)
        repaired, status = verify_attacks(seen, path, FPS, origin)
        assert repaired == expected, (status, repaired)


def main():
    check_keyboard()
    rng = np.random.default_rng(0)
    with tempfile.TemporaryDirectory() as tmp:
        check_color_export(tmp)
        check_close_repetitions(tmp)
        check_fragmented_bar(tmp)
        check_fragmented_bar(tmp, 'one edge')
        check_fragmented_bar(tmp, 'dark band')
        check_audio_verification(tmp)
        path = os.path.join(tmp, 'synthetic.mp4')
        out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, H))
        for f in range(int(10 * FPS)): out.write(frame(f, rng))
        out.release()
        cap = cv2.VideoCapture(path)
        still = np.median(B.sample_frames(cap), 0).astype(np.uint8)
        keys, top = B.keyboard(still)
        assert (len(keys), keys[0][0], keys[-1][0]) == (88, 21, 108), f'keyboard read as {len(keys)} keys {keys[0][0]}-{keys[-1][0]}'
        err = max(abs(x - key_x(p)) for p, x, _ in keys)
        assert err < 0.25 * WW, f'key positions off by up to {err:.1f} px'
        ys = B.bar_rows(still, top); bg = still[ys].astype(int)
        v = B.bar_speed(cap, FPS, ys, bg)
        assert abs(v - V) < 0.05, f'bar speed {v}'
        v2 = B.bar_speed(cap, FPS, ys, bg, seconds=8.35)   # 250 frames, not a multiple of 3: once biased every lag by a frame
        assert abs(v2 - V) < 0.05, f'bar speed {v2} on a 250-frame window'
        evidence = B.BarEvidence()
        roll, t0, colors = B.read_roll(cap, ys, bg, v, top, color=True, evidence=evidence)
        detected = B.bars_to_notes(roll, keys, FPS, evidence=evidence)
        got = [((s + t0) / FPS, (e + t0) / FPS, p) for s, e, p in detected]
        hues = [hue for hue in colors.note_hues(detected, keys, 0) if hue is not None]
        assert len(hues) >= len(got) - 2 and max(hues) - min(hues) <= 5, hues
    # Onsets are measured at the keyboard band's top, a fixed few frames from TOP: take the best common offset
    want = sorted((s, s + d, p) for s, d, p in NOTES)
    def match(off):
        return [(w, min((g for g in got if g[2] == w[2] and abs(g[0] + off - w[0]) < 1.5 / FPS), default=None, key=lambda g: abs(g[0] + off - w[0]))) for w in want]
    off = max(np.arange(-0.5, 0.5, 1 / FPS / 4), key=lambda o: sum(g is not None for _, g in match(o)))
    pairs = match(off)
    missing = [w for w, g in pairs if g is None]
    extra = [g for g in got if not any(g is h for _, h in pairs)]
    long_err = max(abs((g[1] - g[0]) - (w[1] - w[0])) for w, g in pairs if g)
    print(f'{len(want)} notes drawn, {len(got)} read, missing {missing}, extra {extra}, worst length error {long_err * FPS:.1f} frames')
    assert not missing and not extra and long_err < 2.5 / FPS

    # A pop-up lit across more than 6 white keys is boxed (with a margin, it is long); separate bars of a chord are not
    m = np.zeros((100, W), bool); m[40:60, 100:400] = True
    for k in range(6): m[:, int((20 + k) * WW + 2):int((21 + k) * WW - 2)] = True
    assert B.junk_boxes(m, WW, FPS) == [(25, 75, int(100 - WW), int(400 + WW))], B.junk_boxes(m, WW, FPS)

    # Keyboard fold onto 61 keys: everything inside C2-C7, same note names
    lo, hi = B.key_range('61')
    folded = B.fold([(s, s + d, p) for s, d, p in NOTES], lo, hi)
    assert (lo, hi) == (36, 96) and all(lo <= p <= hi for _, _, p in folded)
    assert sorted({p % 12 for _, _, p in folded}) == sorted({p % 12 for _, _, p in NOTES})
    touching = [(0.1, 0.2, 102), (0.2, 0.3, 102)]
    assert B.fold(touching, lo, hi) == [(0.1, 0.2, 90), (0.2, 0.3, 90)]
    assert B.key_range('C3-C5') == (48, 72) and B.note_number('Bb3') == 58 and B.note_number('A0') == 21
    print('SELFTEST OK')


if __name__ == '__main__':
    main()
