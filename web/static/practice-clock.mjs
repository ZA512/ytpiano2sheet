import { lowerBound } from "./practice-engine.mjs?v=3";

const EPSILON = 1e-8;
const DEFAULT_TEMPO = [{ time: 0, beat: 0, microseconds: 500000 }];
const DEFAULT_METER = [{ time: 0, beat: 0, numerator: 4, denominator: 4 }];

export function nudgeTime(current, direction, fine = false) {
  return Math.round(current * 100 + Math.sign(direction) * (fine ? 1 : 10)) / 100;
}

export class PracticeClock {
  constructor(timing, override = 0) {
    this.available = Boolean(timing || override);
    this.tempos = override ? [{ time: 0, beat: 0, microseconds: 60000000 / override }]
      : (timing?.tempos ?? DEFAULT_TEMPO);
    this.assumedTempo = !override && !timing?.writtenTempo;
    this.assumedMeter = !timing?.writtenMeter;
    this.meters = [];
    for (const meter of timing?.meters ?? DEFAULT_METER) {
      const beat = override ? meter.time * override / 60 : meter.beat;
      const previous = this.meters.at(-1);
      const measure = previous ? previous.measure + Math.ceil(
        (beat - previous.beat) / (previous.unit * previous.numerator) - EPSILON,
      ) : 1;
      this.meters.push({ ...meter, beat, measure, unit: 4 / meter.denominator });
    }
  }

  at(time) {
    if (!this.available) return null;
    const tempo = this.tempos[lowerBound(this.tempos, time + EPSILON, item => item.time) - 1];
    const bpm = 60000000 / tempo.microseconds;
    const beat = tempo.beat + Math.max(0, time - tempo.time) * bpm / 60;
    const meterIndex = lowerBound(this.meters, beat + EPSILON, item => item.beat) - 1;
    const meter = this.meters[meterIndex];
    const elapsed = Math.max(0, (beat - meter.beat) / meter.unit);
    const tick = Math.floor(elapsed + EPSILON);
    const following = Math.min(meter.beat + (tick + 1) * meter.unit, this.meters[meterIndex + 1]?.beat ?? Infinity);
    const nextTempo = this.tempos[lowerBound(this.tempos, following + EPSILON, item => item.beat) - 1];
    return {
      bpm, signature: `${meter.numerator}/${meter.denominator}`,
      measure: meter.measure + Math.floor(tick / meter.numerator),
      accent: tick % meter.numerator === 0, pulse: `${meterIndex}:${tick}`,
      phase: Math.max(0, elapsed - tick),
      nextTime: nextTempo.time + (following - nextTempo.beat) * nextTempo.microseconds / 1000000,
    };
  }

  grid(start, end) {
    if (!this.available) return [];
    const guides = [];
    let time = this.at(start).nextTime;
    while (time < end && guides.length < 100) {
      const beat = this.at(time);
      guides.push({ time, accent: beat.accent });
      if (beat.nextTime <= time + EPSILON) break;
      time = beat.nextTime;
    }
    return guides;
  }
}
