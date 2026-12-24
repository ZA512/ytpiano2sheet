import assert from "node:assert/strict";
import test from "node:test";
import { PracticeTransport, bluetoothKeys, midiKey } from "./static/practice-engine.mjs";
import { PianoView } from "./static/practice-piano.mjs";
import { PracticeClock, nudgeTime } from "./static/practice-clock.mjs";

function note(start, pitch, hand = "right", end = start + 0.3) {
  return { start, end, pitch, hand, velocity: 80 };
}

test("wheel nudges are independent of song length", () => {
  assert.equal(nudgeTime(2, 1), 2.1);
  assert.equal(nudgeTime(212, 1), 212.1);
  assert.equal(nudgeTime(212, -1, true), 211.99);
});

test("the clock follows tempo and time-signature changes and allows manual BPM", () => {
  const timing = {
    writtenTempo: true, writtenMeter: true,
    tempos: [{ time: 0, beat: 0, microseconds: 500000 }, { time: 1, beat: 2, microseconds: 1000000 }],
    meters: [{ time: 0, beat: 0, numerator: 4, denominator: 4 },
      { time: 3, beat: 4, numerator: 3, denominator: 8 }],
  };
  const clock = new PracticeClock(timing);
  assert.equal(clock.at(.75).bpm, 120);
  assert.equal(clock.at(1.25).bpm, 60);
  assert.equal(clock.at(3).signature, "3/8");
  assert.equal(clock.at(3).measure, 2);
  assert.equal(clock.at(3.5).accent, false);
  assert.equal(clock.at(4.5).measure, 3);
  assert.deepEqual(clock.grid(.7, 3.6), [
    { time: 1, accent: false }, { time: 2, accent: false }, { time: 3, accent: true },
    { time: 3.5, accent: false },
  ]);
  assert.equal(new PracticeClock(timing, 90).at(5).bpm, 90);
  assert.equal(new PracticeClock(null).at(0), null);
});

test("a muted hand neither sounds nor holds up chord practice", () => {
  const song = new PracticeTransport([note(1, 60), note(1, 48, "left")]);
  song.mode = "both";
  song.muted.add("left");
  song.play();
  assert.deepEqual(song.advance(1.1).notes, []);
  assert.deepEqual(song.expected, [60]);
});

test("the piano bitmap cannot enlarge the page while the stylesheet is unavailable", t => {
  let positioned = false;
  const context = { setTransform: t.mock.fn(), fillRect() {}, fillText: t.mock.fn() };
  const canvas = {
    width: 300, height: 180,
    get clientWidth() { return positioned ? 800 : this.width; },
    get clientHeight() { return positioned ? 300 : this.height; },
    getBoundingClientRect() { return { height: this.clientHeight }; },
    getContext() { return context; },
  };
  globalThis.window = {
    devicePixelRatio: 2,
    getComputedStyle: () => ({ position: positioned ? "absolute" : "static" }),
  };
  t.after(() => { delete globalThis.window; });
  const piano = new PianoView(canvas, [note(0, 62)]);

  for (let frame = 0; frame < 5; frame++) piano.draw(0, new Map(), []);
  assert.deepEqual([canvas.width, canvas.height], [300, 180]);
  assert.deepEqual(context.setTransform.mock.calls.at(-1).arguments, [1, 0, 0, 1, 0, 0]);

  positioned = true;
  piano.draw(0, new Map(), []);
  assert.deepEqual([canvas.width, canvas.height], [1600, 600]);
  assert.deepEqual([canvas.clientWidth, canvas.clientHeight], [800, 300]);
  assert.deepEqual(context.setTransform.mock.calls.at(-1).arguments, [2, 0, 0, 2, 0, 0]);
  assert(context.fillText.mock.calls.some(call => call.arguments[0] === "D4"));
  context.fillText.mock.resetCalls();
  piano.labels = false;
  piano.draw(0, new Map(), []);
  assert(!context.fillText.mock.calls.some(call => call.arguments[0] === "D4"));
  assert.equal(piano.markerY(2, 2), 225);
  assert.equal(piano.markerY(2.4, 2), 210);
  assert.equal(piano.timeOffset(30), .4);
});

test("practice waits for every note in a chord and a fresh press on a repetition", () => {
  const song = new PracticeTransport([note(1, 60), note(1.02, 64), note(1.2, 60)]);
  song.mode = "both";
  song.play();
  song.advance(1.1);
  assert.equal(song.position, 1);
  song.press(60);
  assert.deepEqual(song.expected, [60, 64]);
  song.advance(0.5);
  assert.equal(song.position, 1);
  song.release(60);
  song.press(64);
  assert.deepEqual(song.expected, [60, 64]);
  song.press(60);
  assert.deepEqual(song.expected, []);
  song.advance(0.5);
  assert.equal(song.position, 1.2);
  assert.deepEqual(song.expected, [60]);
  song.release(60);
  song.press(60);
  assert.deepEqual(song.expected, []);
});

test("single-hand practice plays the other hand as accompaniment", () => {
  const bass = note(0, 48, "left");
  const song = new PracticeTransport([bass, note(0, 60)]);
  song.mode = "right";
  song.speed = 0.5;
  song.play();
  assert.deepEqual(song.advance(0.1).notes, [bass]);
  assert.deepEqual(song.expected, [60]);
  song.press(60);
  song.advance(0.2);
  assert.equal(song.position, 0.1);
});

test("the loop starts at A and excludes notes from B onward, even within a chord", () => {
  const song = new PracticeTransport([
    note(0.49, 48), note(0.5, 60), note(0.99, 64), note(1, 67), note(1.25, 72),
  ]);
  song.loop = { start: 0.5, end: 1 };
  song.play();
  assert.equal(song.position, 0.5);
  assert.deepEqual(song.advance(0.1).notes.map(item => item.pitch), [60]);
  assert.deepEqual(song.advance(0.395).notes, [note(0.99, 64, "right", 1)]);
  assert.deepEqual(song.advance(0.1), { notes: [], looped: true });
  assert.equal(song.position, 0.5);
  assert.deepEqual(song.advance(0.1).notes.map(item => item.pitch), [60]);
});

test("Web MIDI and Bluetooth MIDI decode note-on, note-off and running status", () => {
  assert.deepEqual(midiKey([0x92, 60, 84]), { pitch: 60, velocity: 84 });
  assert.deepEqual(midiKey([0x83, 60, 70]), { pitch: 60, velocity: 0 });
  assert.equal(midiKey([0xb0, 64, 127]), null);
  assert.equal(midiKey([0x90, 60]), null);

  const packet = Uint8Array.of(
    0x80, 0x91, 0x90, 60, 84, 0x91, 64, 67, 0x92, 0x80, 60, 40, 0x92, 64, 0,
  );
  assert.deepEqual(bluetoothKeys(packet), [
    { pitch: 60, velocity: 84 }, { pitch: 64, velocity: 67 },
    { pitch: 60, velocity: 0 }, { pitch: 64, velocity: 0 },
  ]);
  assert.deepEqual(bluetoothKeys(Uint8Array.of(0x80, 0x80, 0x90, 60)), []);
});
