"""Read a MIDI piano roll for the browser using the existing MIDI library."""

from collections import defaultdict, deque
from heapq import merge

from mido import tick2second

TRACK_HANDS = {'left hand': 'left', 'right hand': 'right', 'main gauche': 'left', 'main droite': 'right'}


def track_events(track_index, track):
    tick = 0
    for order, message in enumerate(track):
        tick += message.time
        yield tick, track_index, order, message


def piano_roll(midi, hands):
    hands = {index: hands.get(index, TRACK_HANDS.get(track.name.casefold().strip(), ''))
             for index, track in enumerate(midi.tracks)}
    tracks = [track_events(index, track) for index, track in enumerate(midi.tracks)]
    sequences = tracks if midi.type == 2 else [merge(*tracks)]
    notes = []
    division = midi.ticks_per_beat
    has_grid = division > 0 and midi.type != 2
    tempos = [{'time': 0, 'beat': 0, 'microseconds': 500000}]
    meters = [{'time': 0, 'beat': 0, 'numerator': 4, 'denominator': 4}]
    written_tempo = written_meter = False
    for events in sequences:
        active = defaultdict(deque)
        previous_tick = seconds = 0
        tempo = 500000
        for tick, index, _, message in events:
            if division > 0:
                seconds += tick2second(tick - previous_tick, division, tempo)
            else:
                fps, frames = -(division >> 8), division & 255
                seconds += (tick - previous_tick) / ((30000 / 1001 if fps == 29 else fps) * frames)
            previous_tick = tick
            if message.type == 'set_tempo':
                tempo = max(1, message.tempo)
                if has_grid:
                    written_tempo = True
                    append_at_time(tempos, {'time': seconds, 'beat': tick / division, 'microseconds': tempo})
            if message.type == 'time_signature' and has_grid and message.numerator > 0:
                written_meter = True
                append_at_time(meters, {'time': seconds, 'beat': tick / division, 'numerator': message.numerator,
                                        'denominator': message.denominator})
            if message.type not in ('note_on', 'note_off') or message.channel == 9:
                continue
            pitch = message.note
            held = active[index, message.channel, pitch]
            if message.type == 'note_on' and message.velocity:
                held.append({
                    'start': seconds, 'end': seconds, 'pitch': pitch, 'velocity': message.velocity,
                    'hand': hands[index] or ('left' if pitch < 60 else 'right'),
                })
            elif held:
                note = held.popleft()
                note['end'] = max(note['start'] + 0.015, seconds)
                notes.append(note)
        for held in active.values():
            for note in held:
                note['end'] = max(note['start'] + 0.015, seconds)
                notes.append(note)
    return {
        'notes': sorted(notes, key=lambda note: note['start']),
        'timing': dict(tempos=tempos, meters=meters, writtenTempo=written_tempo, writtenMeter=written_meter)
        if has_grid else None,
    }


def append_at_time(events, event):
    if events[-1]['time'] == event['time']:
        events[-1] = event
    else:
        events.append(event)
