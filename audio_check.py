"""Use a video's own soundtrack to verify ambiguous same-pitch repetitions."""

import subprocess

import numpy as np

RATE = 12000
HOP = 120
STEP = HOP / RATE
WINDOW = 960
FFT_SIZE = 4096
PITCH_RANGE = range(48, 101)


def decode_audio(path, seconds):
    """Return mono samples on the video timeline, or None without a usable stream."""
    try:
        decoded = subprocess.run(
            ['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path), '-map', '0:a:0', '-vn',
             '-ac', '1', '-ar', str(RATE), '-af', 'aresample=async=1:first_pts=0',
             '-t', f'{seconds:.3f}', '-f', 'f32le', 'pipe:1'],
            capture_output=True, timeout=120, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return np.frombuffer(decoded.stdout, dtype='<f4')


def pitch_energy(signal, pitches):
    """Measure each pitch's fundamental against the neighboring spectrum."""
    pitches = np.asarray(pitches, dtype=float)
    centers = (440 * FFT_SIZE / RATE) * 2 ** ((pitches - 69) / 12)
    positions = centers[:, None] * 2 ** (np.array([-.8, 0, .8]) / 12)
    bins = positions.astype(int)
    fraction = positions - bins
    window = np.hanning(WINDOW).astype(np.float32)
    samples = np.pad(signal, (WINDOW // 2, WINDOW // 2))
    frames = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    energy = np.empty((len(frames), len(pitches)), np.float32)
    for start in range(0, len(frames), 512):
        chunk = frames[start:start + 512]
        spectrum = np.abs(np.fft.rfft(chunk * window, n=FFT_SIZE, axis=1))
        bands = spectrum[:, bins] * (1 - fraction) + spectrum[:, bins + 1] * fraction
        low, center, high = bands.transpose(2, 0, 1)
        energy[start:start + len(chunk)] = np.maximum(center - .65 * (low + high) / 2, 0)
    return energy


def attack_times(energy):
    """Find frames with a positive local change in energy at the same pitch."""
    if len(energy) < 9:
        return np.empty(0)
    early, late = energy[:-4], energy[4:]
    rise = late - early
    floor = max(.01, np.percentile(energy, 98) * .045)
    peaks = np.lib.stride_tricks.sliding_window_view(rise, 5)
    local = (peaks.argmax(axis=1) == 2) & (rise[2:-2] > floor) & (rise[2:-2] > .20 * late[2:-2])
    return (np.flatnonzero(local) + 4) * STEP


def nearest_offset(times, clock):
    if not len(times):
        return np.full_like(clock, np.inf, dtype=float)
    end = np.searchsorted(times, clock)
    before = times[np.clip(end - 1, 0, len(times) - 1)] - clock
    after = times[np.clip(end, 0, len(times) - 1)] - clock
    return np.where(np.abs(before) <= np.abs(after), before, after)


def alignment(anchors, attacks, tolerance):
    """Find one stable AV offset using several clearly separated visible notes."""
    if len(anchors) < 6:
        return None
    delays = np.arange(-.26, .261, STEP)
    errors = np.array([nearest_offset(attacks[pitch], time + delays) for pitch, time in anchors])
    matches = np.abs(errors) <= tolerance
    scores = matches.sum(axis=0)
    best = int(np.argmax(scores - (np.where(matches, np.abs(errors), 0).sum(axis=0) / len(anchors))))
    selected = matches[:, best]
    if (scores[best] < max(6, .75 * len(anchors))
            or len({pitch % 12 for (pitch, _), hit in zip(anchors, selected) if hit}) < 3
            or scores[np.abs(delays - delays[best]) > .075].max() >= scores[best] - 1):
        return None
    return delays[best] + np.median(errors[selected, best])


def adjacent_groups(notes, fps):
    """Return lanes and groups of short-gap visual notes worth verifying."""
    lanes = {}
    for index, (_, _, pitch) in enumerate(notes):
        if pitch in PITCH_RANGE:
            lanes.setdefault(pitch, []).append(index)
    groups = []
    max_gap = max(1, round(.045 * fps))
    short_note = max(2, round(.13 * fps))
    for lane in lanes.values():
        group = []
        for index in lane:
            if group and not 0 <= notes[index][0] - notes[group[-1]][1] <= max_gap:
                groups.append(group)
                group = []
            group.append(index)
        groups.append(group)
    return lanes, [group for group in groups if len(group) >= 2
                   and min(notes[index][1] - notes[index][0] for index in group) <= short_note]


def steady_at(energy, time):
    index = round(time / STEP)
    if not 4 <= index < len(energy) - 4:
        return False
    before = np.median(energy[index - 4:index - 1])
    after = np.median(energy[index + 1:index + 4])
    around = energy[index - 2:index + 3]
    # A quiet, fading or reattacked note is weak evidence. Require audible,
    # almost unchanged energy through the disputed boundary.
    return (before > .05 and .75 * before <= after <= 1.10 * before
            and around.min() >= .65 * before and around.max() <= 1.18 * before)


def recover_attacks(notes, weak_seams, attacks, fps, origin, delay, tolerance):
    """Split a held bar only where a weak visual seam and an audio attack agree."""
    recovered = []
    minimum = max(2, round(.06 * fps))
    for start, end, pitch in notes:
        current = start
        if pitch in weak_seams and pitch in attacks:
            clock = (start + origin) / fps + delay
            error = float(nearest_offset(attacks[pitch], np.array(clock)))
            if abs(error) <= tolerance:
                previous_attack = clock + error
                for off, on in weak_seams[pitch]:
                    if end - on < minimum:
                        break
                    if off - current < minimum:
                        continue
                    clock = (on + origin) / fps + delay
                    error = float(nearest_offset(attacks[pitch], np.array(clock)))
                    if abs(error) > tolerance or clock + error - previous_attack < .05:
                        continue
                    shift = round(error * fps)
                    if off + shift - current >= minimum and end - on - shift >= minimum:
                        recovered.append((current, off + shift, pitch))
                        current = on + shift
                        previous_attack = clock + error
        recovered.append((current, end, pitch))
    return sorted(recovered)


def verify_attacks(notes, path, fps, origin, *, color_change=None, progress=None, weak_seams=None):
    """Compare disputed bar transitions against independently heard attacks."""
    lanes, groups = adjacent_groups(notes, fps)
    weak_seams = {pitch: sorted(seams) for pitch, seams in (weak_seams or {}).items() if pitch in lanes}
    if not groups and not weak_seams:
        return notes, {'audio_state': 'no_candidates'}
    def clock(frame):
        return (frame + origin) / fps

    anchors = []
    for pitch, lane in lanes.items():
        prev_end = -fps
        for index in lane:
            start, end, _ = notes[index]
            if start - prev_end >= .10 * fps and end - start >= .12 * fps:
                anchors.append((pitch, clock(start)))
            prev_end = end
    if len(anchors) < 6:
        return notes, {'audio_state': 'not_enough_anchors'}
    if progress:
        progress('audio')
    signal = decode_audio(path, clock(max(end for _, end, _ in notes)) + .4)
    if signal is None or len(signal) < RATE // 2 or not np.isfinite(signal).all():
        return notes, {'audio_state': 'no_audio'}
    pitches = sorted(lanes)
    energies = dict(zip(pitches, pitch_energy(signal, pitches).T))
    attacks = {pitch: attack_times(energy) for pitch, energy in energies.items()}
    tolerance = max(.023, .9 / fps)
    delay = alignment(anchors, attacks, tolerance)
    if delay is None:
        return notes, {'audio_state': 'unaligned'}
    references = {}
    for pitch, timestamp in anchors:
        time = timestamp + delay
        if abs(nearest_offset(attacks[pitch], np.array(time))) <= tolerance:
            references.setdefault(pitch, []).append(time)
    result = list(notes)
    merged = 0
    short_note = max(2, round(.13 * fps))
    for group in groups:
        pitch = notes[group[0]][2]
        times = np.array([clock(notes[index][0]) + delay for index in group])
        errors = np.abs(nearest_offset(attacks[pitch], times))
        confirmed = errors <= tolerance
        if not confirmed[0]:
            continue
        if confirmed.sum() < 2:
            # The next real attack may be farther away than the short-gap
            # grouping limit. Accept a disputed pair only if the soundtrack
            # reliably identifies other nearby attacks on this same key.
            if len(group) != 2 or sum(.18 < abs(time - times[1]) <= 3
                                      for time in references.get(pitch, ())) < 2:
                continue
        first = group[0]
        for position, (prev, index) in enumerate(zip(group, group[1:]), 1):
            start, end, _ = notes[index]
            prev_start, prev_end, _ = notes[prev]
            short = min(prev_end - prev_start, end - start) <= short_note
            different_colors = color_change is not None and color_change(prev, index)
            if (short and not different_colors and errors[position] > tolerance + .012
                    and steady_at(energies[pitch], times[position])):
                result[first] = (result[first][0], end, pitch)
                result[index] = None
                merged += 1
            else:
                first = index
    verified = [note for note in result if note is not None]
    recovered = recover_attacks(verified, weak_seams, attacks, fps, origin, delay, tolerance)
    return recovered, {'audio_state': 'checked', 'audio_merged': merged, 'audio_recovered': len(recovered) - len(verified)}
