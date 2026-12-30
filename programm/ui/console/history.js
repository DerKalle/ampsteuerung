// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Charts of the last minutes or hours of one amplifier.

import { app, isCvr, loadOf } from './app.js';
import { element } from '../shared/dom.js';
import { clamp } from '../shared/format.js';

/** The program stores one point every 5 s and numbers the points accordingly. */
const SECONDS_PER_POINT = 5;
const POINTS_PER_MINUTE = 60 / SECONDS_PER_POINT;
const MAX_DRAWN_POINTS = 500;
const CHANNEL_COLORS = ['#6cbcf0', '#ff9f45', '#58c98a', '#d58bff'];
const LEFT = 40;
const RIGHT = 12;
const TOP = 24;
const BOTTOM = 20;
const NO_VALUE = -999;

const maximumPerChannel = (points, field) =>
  points.reduce(
    (maxima, point) => point[field].map((value, i) => Math.max(value, maxima[i] ?? NO_VALUE)),
    [],
  );

/** Combines neighbouring points, keeping the maximum of each. */
function reducePoints(points, step) {
  const reduced = [];
  for (let i = 0; i < points.length; i += step) {
    const part = points.slice(i, i + step);
    reduced.push({
      t: part[0].t,
      aus: maximumPerChannel(part, 'aus'),
      dauer: maximumPerChannel(part, 'dauer'),
      red: maximumPerChannel(part, 'red'),
      temp: Math.max(...part.map((point) => point.temp ?? NO_VALUE)),
    });
  }
  return reduced;
}

function levelGrid(chart, area) {
  let svg = '';
  for (let i = 0; i <= 2; i++) {
    const value = chart.min + ((chart.max - chart.min) * i) / 2;
    const y = area.y(value);
    svg +=
      `<path d="M${LEFT} ${y}H${area.width - RIGHT}" stroke="#2a2d30"/>` +
      `<text x="${LEFT - 6}" y="${y + 4}" text-anchor="end">${Math.round(value)}</text>`;
  }
  return svg;
}

function timeLabels(area) {
  const intervals = area.width < 600 ? 2 : 4;
  let svg = '';
  for (let i = 0; i <= intervals; i++) {
    const position = i / intervals;
    const time = new Date((area.start + area.duration * position) * SECONDS_PER_POINT * 1000);
    const text = time.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
    const anchor = { 0: 'start', 1: 'end' }[position] || 'middle';
    const x = LEFT + position * (area.width - LEFT - RIGHT);
    svg += `<text x="${x}" y="${area.height - 4}" text-anchor="${anchor}">${text}</text>`;
  }
  return svg;
}

const isMissing = (value) => value == null || value === NO_VALUE || isNaN(value);

function curve(chart, area, channel) {
  let path = '';
  let previousTime = null;
  for (const point of area.points) {
    const value = chart.value(point, channel);
    if (isMissing(value)) {
      previousTime = null;
      continue;
    }
    // Leave a gap where the program was not running
    const connected = previousTime !== null && point.t - previousTime <= 2 * area.step;
    const position = `${area.x(point.t).toFixed(1)} ${area.y(value).toFixed(1)}`;
    path += (connected ? 'L' : 'M') + position;
    previousTime = point.t;
  }
  return `<path d="${path}" fill="none" stroke="${CHANNEL_COLORS[channel]}" stroke-width="2"/>`;
}

function drawChart(chart, plot) {
  const plotHeight = chart.height - TOP - BOTTOM;
  const range = chart.max - chart.min;
  const area = {
    ...plot,
    height: chart.height,
    y: (value) =>
      chart.height -
      BOTTOM -
      ((clamp(value, chart.min, chart.max) - chart.min) / range) * plotHeight,
  };
  const content = [
    `<text x="${LEFT}" y="14" style="fill:#f1f1ee">${chart.title}</text>`,
    levelGrid(chart, area),
    timeLabels(area),
    ...chart.channels.map((channel) => curve(chart, area, channel)),
  ];
  return (
    `<svg viewBox="0 0 ${plot.width} ${chart.height}" role="img" aria-label="${chart.title}" ` +
    `style="margin-top:8px">${content.join('')}</svg>`
  );
}

/** Rounds up to 1, 1.5, 2, 2.5 ... times a power of ten. */
function roundUp(value) {
  const magnitude = 10 ** Math.floor(Math.log10(value));
  return (Math.ceil((value / magnitude) * 2) / 2) * magnitude;
}

function chartsOf(amp, points) {
  const channels = amp.channels.map((channel) => channel.index);
  const reduction = (point, i) => (point.red[i] == null ? null : Math.abs(point.red[i]));
  const limiter = {
    title: 'Limiter, Absenkung in dB',
    height: 110,
    min: 0,
    max: Math.ceil(Math.max(3, ...points.flatMap((point) => point.red.map(Math.abs)))),
    value: reduction,
    channels,
  };
  if (!isCvr(amp)) {
    const output = {
      title: 'Ausgang in dB, Spitze',
      height: 170,
      min: -48,
      max: 24,
      value: (point, i) => point.aus[i],
      channels,
    };
    return [output, limiter];
  }
  const convert = (volts, i) => (app.showWatts ? volts ** 2 / loadOf(amp.channels[i].name) : volts);
  const outputChart = (title, field, height) => ({
    title: `${title} in ${app.showWatts ? 'Watt' : 'Volt'}`,
    height,
    min: 0,
    max: roundUp(Math.max(1, ...points.flatMap((point) => point[field].map(convert)))),
    value: (point, i) => (point[field][i] == null ? null : convert(point[field][i], i)),
    channels,
  });
  const temperature = {
    title: 'Temperatur in °C, wärmster Kanal',
    height: 110,
    min: 20,
    max: 90,
    value: (point) => point.temp,
    channels: [0],
  };
  return [
    outputChart('Dauerleistung (30 s)', 'dauer', 170),
    outputChart('Spitze', 'aus', 150),
    limiter,
    temperature,
  ];
}

function legend(amp) {
  const root = element('div', 'row small');
  for (const channel of amp.channels) {
    const entry = element('span', 'row');
    const line = element('span');
    const color = CHANNEL_COLORS[channel.index];
    line.style.cssText = `width:16px;height:4px;border-radius:2px;background:${color}`;
    entry.style.gap = '6px';
    const number = isCvr(amp) ? channel.index + 1 + ' ' : '';
    entry.append(line, element('span', '', number + channel.name));
    root.append(entry);
  }
  return root;
}

export function drawHistory(container, amp, allPoints, minutes) {
  const duration = minutes * POINTS_PER_MINUTE;
  const now = Date.now() / 1000 / SECONDS_PER_POINT;
  const start = now - duration;
  const recent = allPoints.filter((point) => point.t > start);
  if (recent.length < 3) {
    const hint = 'Die Kurven erscheinen nach etwa 20 Sekunden.';
    container.replaceChildren(element('p', 'small', hint));
    return;
  }
  const width = Math.max(320, container.clientWidth || 800);
  const step = Math.ceil(recent.length / MAX_DRAWN_POINTS);
  const points = reducePoints(recent, step);
  const x = (time) => LEFT + ((time - start) / duration) * (width - LEFT - RIGHT);
  const charts = element('div');
  charts.innerHTML = chartsOf(amp, points)
    .map((chart) => drawChart(chart, { width, points, step, start, duration, x }))
    .join('');
  container.replaceChildren(legend(amp), charts);
}
