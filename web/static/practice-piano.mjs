import { lowerBound } from "./practice-engine.mjs?v=3";

const BLACK = new Set([1, 3, 6, 8, 10]);
const PITCH_NAMES = ["C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B"];
const PALETTE = { left: "#5bd0ff", right: "#ffbc62" };

export function noteName(pitch) {
  return PITCH_NAMES[pitch % 12] + (Math.floor(pitch / 12) - 1);
}

export class PianoView {
  constructor(canvas, notes) {
    this.canvas = canvas;
    this.ahead = 3.2;
    this.labels = true;
    this.notes = notes;
    this.longest = notes.reduce((duration, note) => Math.max(duration, note.end - note.start), 0);
    const lowest = notes.reduce((pitch, note) => Math.min(pitch, note.pitch), 48);
    const highest = notes.reduce((pitch, note) => Math.max(pitch, note.pitch), 72);
    const first = Math.max(lowest < 21 ? 0 : 21, Math.floor(lowest / 12) * 12);
    const last = Math.min(highest > 108 ? 127 : 108, Math.ceil((highest + 1) / 12) * 12);
    this.keys = [];
    this.widthInKeys = 0;
    for (let pitch = first; pitch <= last; pitch++) {
      const black = BLACK.has(pitch % 12);
      this.keys.push({ pitch, black, x: this.widthInKeys - (black ? 0.31 : 0), width: black ? 0.62 : 1 });
      if (!black) this.widthInKeys++;
    }
    this.keyForPitch = new Map(this.keys.map(key => [key.pitch, key]));
    this.context = canvas.getContext("2d");
  }

  position(event) {
    const rect = this.canvas.getBoundingClientRect();
    const x = (event.clientX - rect.left) * this.widthInKeys / rect.width;
    const y = event.clientY - rect.top;
    const bottom = rect.height - this.strikeAt(rect.height);
    if (y < rect.height - bottom || y > rect.height) return null;
    const within = key => x >= key.x && x < key.x + key.width;
    const black = y < rect.height - bottom * 0.36 ? this.keys.find(key => key.black && within(key)) : null;
    return (black ?? this.keys.find(key => !key.black && within(key)))?.pitch ?? null;
  }

  strikeAt(height) {
    return height - Math.min(70, height * 0.2);
  }

  markerY(time, position) {
    const strike = this.strikeAt(this.canvas.clientHeight);
    const y = strike * (1 - (time - position) / this.ahead);
    return Math.max(12, Math.min(strike - 15, y));
  }

  timeOffset(pixels) {
    return pixels * this.ahead / this.strikeAt(this.canvas.getBoundingClientRect().height);
  }

  draw(position, pressed, expected, muted = new Set(), guides = []) {
    const w = this.canvas.clientWidth;
    const h = this.canvas.clientHeight;
    if (!w || !h) return;
    const scale = Math.min(window.devicePixelRatio || 1, 2, 4096 / Math.max(w, h));
    const width = Math.max(1, Math.round(w * scale));
    const height = Math.max(1, Math.round(h * scale));
    // Resize the bitmap only when CSS gives the canvas a size independent of that bitmap.
    if ((this.canvas.width !== width || this.canvas.height !== height) &&
        window.getComputedStyle(this.canvas).position === "absolute") {
      this.canvas.width = width;
      this.canvas.height = height;
    }
    const ctx = this.context;
    ctx.setTransform(this.canvas.width / w, 0, 0, this.canvas.height / h, 0, 0);
    ctx.fillStyle = "#10141d";
    ctx.fillRect(0, 0, w, h);
    const strike = this.strikeAt(h);
    const keyHeight = h - strike;
    const unit = w / this.widthInKeys;
    const ahead = this.ahead;
    const pixelsPerSecond = strike / ahead;
    ctx.fillStyle = "#283244";
    for (const key of this.keys) {
      if (key.pitch % 12 === 0) ctx.fillRect(key.x * unit, 0, 1, strike);
    }
    for (const guide of guides) {
      ctx.fillStyle = guide.accent ? "#394960" : "#1d2736";
      ctx.fillRect(0, strike - (guide.time - position) * pixelsPerSecond, w, 1);
    }

    const active = new Map();
    const first = lowerBound(this.notes, position - this.longest, note => note.start);
    ctx.textAlign = "center";
    for (let index = first; index < this.notes.length; index++) {
      const note = this.notes[index];
      if (note.start > position + ahead) break;
      if (note.end <= position || muted.has(note.hand)) continue;
      const key = this.keyForPitch.get(note.pitch);
      if (!key) continue;
      if (note.start <= position) active.set(note.pitch, PALETTE[note.hand]);
      const top = Math.max(0, strike - (note.end - position) * pixelsPerSecond);
      const bottom = Math.min(strike, strike - (note.start - position) * pixelsPerSecond);
      ctx.fillStyle = PALETTE[note.hand];
      const x = key.x * unit + 1;
      const width = Math.max(1, key.width * unit - 2);
      ctx.fillRect(x, top, width, Math.max(1, bottom - top));
      if (this.labels && width >= 8 && bottom - top >= 11) {
        const label = width >= 18 ? noteName(note.pitch) : PITCH_NAMES[note.pitch % 12];
        ctx.fillStyle = "#102130";
        ctx.font = `bold ${Math.min(13, Math.floor(bottom - top - 3))}px monospace`;
        ctx.fillText(label, x + width / 2, bottom - 3, width - 2);
      }
    }

    ctx.textAlign = "start";
    ctx.fillStyle = "#7c91b0";
    ctx.fillRect(0, strike - 2, w, 2);
    const drawKey = key => {
      const x = key.x * unit;
      const height = key.black ? keyHeight * 0.64 : keyHeight;
      ctx.fillStyle = pressed.has(key.pitch) ? "#9deaff" : expected.includes(key.pitch) ? "#ffd28b"
        : (active.get(key.pitch) ?? (key.black ? "#10141d" : "#edf2fb"));
      ctx.fillRect(x, strike, key.width * unit - 0.6, height);
      if (key.pitch % 12 === 0 && unit >= 11) {
        ctx.fillStyle = "#35455d";
        ctx.font = "10px sans-serif";
        ctx.fillText(noteName(key.pitch), x + 1, h - 5);
      }
    };
    this.keys.filter(key => !key.black).forEach(drawKey);
    this.keys.filter(key => key.black).forEach(drawKey);
  }
}
