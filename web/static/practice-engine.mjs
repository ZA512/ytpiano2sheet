const CHORD_WINDOW = 0.025;

export function lowerBound(items, time, startOf) {
  let left = 0;
  let right = items.length;
  while (left < right) {
    const middle = Math.floor((left + right) / 2);
    if (startOf(items[middle]) < time) left = middle + 1;
    else right = middle;
  }
  return left;
}

export class PracticeTransport {
  constructor(notes) {
    this.groups = [];
    for (const note of notes) {
      const current = this.groups.at(-1);
      if (current && note.start - current.time <= CHORD_WINDOW &&
          !current.notes.some(previous => previous.pitch === note.pitch && previous.start < note.start)) {
        current.notes.push(note);
      } else {
        this.groups.push({ time: note.start, notes: [note] });
      }
    }
    this.duration = notes.reduce((end, note) => Math.max(end, note.end), 0);
    this.position = 0;
    this.minimumStart = 0;
    this.mode = "listen";
    this.muted = new Set();
    this.speed = 1;
    this.playing = false;
    this.expected = [];
    this.pressed = new Map();
    this.used = new Map();
    this.pressNumber = 0;
    this.nextGroup = 0;
    this.loop = null;
  }

  seek(time) {
    this.position = Math.min(this.duration, Math.max(0, time));
    this.nextGroup = lowerBound(this.groups, this.position, group => group.time);
    if (this.groups[this.nextGroup - 1]?.notes.at(-1).start >= this.position) this.nextGroup--;
    this.minimumStart = this.position;
    this.expected = [];
  }

  play() {
    if (this.loop && (this.position < this.loop.start || this.position >= this.loop.end)) {
      this.seek(this.loop.start);
    } else if (this.position >= this.duration) {
      this.seek(0);
    }
    this.playing = true;
    this.checkChord();
  }

  press(pitch) {
    this.pressed.set(pitch, ++this.pressNumber);
    this.checkChord();
  }

  release(pitch) {
    this.pressed.delete(pitch);
  }

  checkChord() {
    if (!this.playing || !this.expected.length) return;
    if (this.expected.every(pitch => this.pressed.has(pitch) && this.pressed.get(pitch) !== this.used.get(pitch))) {
      for (const pitch of this.expected) this.used.set(pitch, this.pressed.get(pitch));
      this.expected = [];
    }
  }

  advance(seconds) {
    const notes = [];
    if (this.playing && this.loop && this.position < this.loop.start) {
      this.seek(this.loop.start);
    }
    if (!this.playing || this.expected.length) return { notes, looped: false };
    const end = this.loop?.end ?? this.duration;
    const target = Math.min(end, this.position + seconds * this.speed);
    while (this.nextGroup < this.groups.length) {
      const group = this.groups[this.nextGroup];
      if (group.time > target || (this.loop && group.time >= end)) break;
      this.nextGroup++;
      const required = new Set();
      for (const note of group.notes) {
        if (this.muted.has(note.hand) || note.start < this.minimumStart || (this.loop && note.start >= end)) continue;
        if (this.mode === "both" || this.mode === note.hand) required.add(note.pitch);
        else notes.push(this.loop && note.end > end ? { ...note, end } : note);
      }
      this.expected = [...required];
      this.checkChord();
      if (this.expected.length) {
        this.position = Math.max(this.minimumStart, group.time);
        return { notes, looped: false };
      }
    }
    this.position = target;
    if (target < end) return { notes, looped: false };
    if (this.loop) {
      this.seek(this.loop.start);
      return { notes: [], looped: true };
    }
    this.playing = false;
    return { notes, looped: false };
  }
}

export function midiKey(data) {
  const [status, pitch, velocity] = data;
  const type = status & 0xf0;
  if (data.length < 3 || (type !== 0x80 && type !== 0x90) || pitch > 127 || velocity > 127) return null;
  return { pitch, velocity: type === 0x90 ? velocity : 0 };
}

export function bluetoothKeys(bytes) {
  const notes = [];
  if (!(bytes[0] & 0x80) || !(bytes[1] & 0x80)) return notes;
  let status = 0;
  let index = 1;
  while (index < bytes.length) {
    // At a message boundary a high bit marks the BLE timestamp preceding a status or running-status data.
    if (bytes[index] & 0x80) {
      index++;
      if (index >= bytes.length) break;
      if (bytes[index] & 0x80) {
        const next = bytes[index++];
        if (next >= 0xf8) continue;
        status = next;
      }
    }
    if (status < 0x80 || status >= 0xf0) break;
    const type = status & 0xf0;
    const length = type === 0xc0 || type === 0xd0 ? 1 : 2;
    if (index + length > bytes.length) break;
    if (bytes[index] & 0x80 || (length === 2 && bytes[index + 1] & 0x80)) break;
    const note = midiKey([status, ...bytes.slice(index, index + length)]);
    if (note) notes.push(note);
    index += length;
  }
  return notes;
}
