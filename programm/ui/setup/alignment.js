// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Finds delay and polarity between top and sub from their measurements.

import { add, conjugate, magnitude, multiply, phase, scale } from './complex.js';
import { acousticResponse, applyDelay, levelOf } from './measurements.js';

/** 30 to 300 Hz. */
const FREQUENCIES = Array.from({ length: 160 }, (_, i) => 30 * 10 ** (i / 159));
const CENTIMETRES_PER_MS = 34.3;
const MIN_POINTS = 20;
/** Frequencies count only where both are within this level of each other. */
const OVERLAP_DB = 15;
const FLOOR_DB = -25;
const SEARCH_RANGE_MS = 20;
const STEPS_PER_MS = 100;
const MAX_SOLUTIONS = 5;

function readPoints(top, sub, amp, topCloserCm) {
  const points = [];
  for (const f of FREQUENCIES) {
    const topValue = acousticResponse(top, amp, f);
    const subValue = acousticResponse(sub, amp, f);
    if (topValue && subValue) {
      const earlier = applyDelay(topValue, f, -topCloserCm / CENTIMETRES_PER_MS, false);
      points.push({ f, top: earlier, sub: subValue });
    }
  }
  if (points.length < MIN_POINTS) {
    throw Error('Die Messungen überlappen im Bassbereich nicht genug');
  }
  return points;
}

/** Makes the sub as loud as the top at the crossover. Returns the factor. */
function matchLevels(points, top, sub) {
  const highPass = top.hp.an ? top.hp.hz : sub.lp.hz;
  const lowPass = sub.lp.an ? sub.lp.hz : top.hp.hz;
  const crossover = Math.sqrt(highPass * lowPass);
  const distance = (point) => Math.abs(Math.log(point.f / crossover));
  const nearest = points.reduce((a, b) => (distance(b) < distance(a) ? b : a));
  const factor = magnitude(nearest.top) / (magnitude(nearest.sub) || 1e-12);
  for (const point of points) {
    point.sub = scale(point.sub, factor);
  }
  return factor;
}

/** Adds `weight` (sum 1) and `relation`, the phase of the top relative to the sub. */
function weightPoints(points) {
  const loudest = (point) => Math.max(magnitude(point.top), magnitude(point.sub));
  const threshold = Math.max(...points.map(loudest)) * 10 ** (FLOOR_DB / 20);
  for (const point of points) {
    const difference = Math.abs(levelOf(point.top) - levelOf(point.sub));
    const overlap = Math.max(0, 1 - difference / OVERLAP_DB) ** 2;
    point.weight = loudest(point) > threshold ? overlap : 0;
    const relation = multiply(point.top, conjugate(point.sub));
    point.relation = scale(relation, 1 / (magnitude(relation) || 1));
  }
  const total = points.reduce((sum, point) => sum + point.weight, 0);
  if (points.filter((point) => point.weight > 0.05).length < 5) {
    throw Error('Top und Sub überlappen nicht: Pegel oder Trennfrequenz prüfen');
  }
  for (const point of points) {
    point.weight /= total;
  }
}

/** 1: in phase everywhere, -1: opposite phase. */
const coherence = (points, milliseconds) =>
  points.reduce((sum, { f, relation, weight }) => {
    const [real] = applyDelay(relation, f, milliseconds, false);
    return sum + weight * real;
  }, 0);

function rateSolution(points, delay, inverted, quality) {
  let squaredPhase = 0;
  let loss = 0;
  for (const { f, top, sub, relation, weight } of points) {
    squaredPhase += weight * phase(applyDelay(relation, f, delay, inverted)) ** 2;
    const sum = magnitude(add(applyDelay(top, f, delay, inverted), sub));
    loss += weight * 20 * Math.log10((magnitude(top) + magnitude(sub)) / (sum + 1e-12));
  }
  const phaseError = (Math.sqrt(squaredPhase) * 180) / Math.PI;
  return { quality, delay, inverted, phaseError, loss };
}

function findSolutions(points) {
  const center = SEARCH_RANGE_MS * STEPS_PER_MS;
  const values = Array.from({ length: 2 * center + 1 }, (_, i) =>
    coherence(points, (i - center) / STEPS_PER_MS),
  );
  const solutions = [];
  for (const polarity of [1, -1]) {
    for (let i = 1; i < 2 * center; i++) {
      const value = polarity * values[i];
      const isPeak = value >= polarity * values[i - 1] && value > polarity * values[i + 1];
      if (value > 0 && isPeak) {
        const delay = (i - center) / STEPS_PER_MS;
        solutions.push(rateSolution(points, delay, polarity < 0, value));
      }
    }
  }
  return solutions.sort((a, b) => b.quality - a.quality).slice(0, MAX_SOLUTIONS);
}

/**
 * @returns solutions, best first: positive delay belongs to the top, negative to the sub.
 *   `correction`: dB added to the sub for the calculation, `center`: middle of the overlap in Hz.
 */
export function alignTopAndSub({ top, sub, amp, topCloserCm, matchLevel }) {
  const points = readPoints(top, sub, amp, topCloserCm);
  const factor = matchLevel ? matchLevels(points, top, sub) : 1;
  weightPoints(points);
  const meanLog = points.reduce((sum, { f, weight }) => sum + weight * Math.log(f), 0);
  return {
    solutions: findSolutions(points),
    correction: 20 * Math.log10(factor),
    center: Math.exp(meanLog),
  };
}
