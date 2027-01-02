// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Chart of the filters, with one draggable handle per EQ band.

import { $ } from '../shared/dom.js';
import { drawAcousticChart } from './acoustic-chart.js';
import {
  append,
  appendNote,
  degrees,
  drawGrid,
  fitScale,
  levelLine,
  phaseLine,
  svgNode,
  VIEW_WIDTH,
  xOf,
  yOf,
} from './chart-svg.js';
import { decibelsOf, multiply, phase } from './complex.js';
import { editor, isSame, onRedraw, shownPreset } from './editor.js';
import {
  bandsNotDrawn,
  feedingInputs,
  filterResponse,
  FREQUENCIES,
  inputResponse,
  totalGain,
} from './filters.js';
import { CHANNEL_COLORS } from './ui.js';

const INPUT_CHART_TOP_DB = 30;
const NOTE_Y = 26;
const SECOND_NOTE_Y = 44;
const BOTTOM_NOTE_Y = 352;
/** Smaller effects of the input EQ are not worth a line. */
const VISIBLE_DB = 0.05;
const HANDLE_RADIUS = 8;
const HANDLE_FONT_SIZE = 12;

const showsInput = () => editor.side === 'input';
const shownPart = (channel) => (showsInput() ? channel.ein : channel);
const baseLevel = (preset, index) => (showsInput() ? 0 : totalGain(preset, index));

const responseOf = (part, amp) => FREQUENCIES.map((f) => filterResponse(part, f, amp));
const levelsOf = (response, base) => response.map((value) => base + decibelsOf(value));

function drawPhase(response, channel) {
  const isInverted = !showsInput() && channel.invert;
  const angles = response.map((value) => {
    const angle = degrees(phase(value));
    return isInverted ? ((angle + 360) % 360) - 180 : angle;
  });
  const stroke = CHANNEL_COLORS[editor.channel];
  append(phaseLine(angles, { stroke, 'stroke-width': 1.5, opacity: 0.9 }));
  appendNote('Phase ±180°, ohne Delay', NOTE_Y);
}

function drawOriginal(index) {
  const { original, preset, showOriginal } = editor;
  if (showsInput() || showOriginal || isSame(preset.kanaele[index], original.kanaele[index])) {
    return;
  }
  const response = responseOf(original.kanaele[index], original.amp);
  append(
    levelLine(levelsOf(response, totalGain(original, index)), {
      stroke: '#8a96a3',
      'stroke-width': 1.4,
      'stroke-dasharray': '2 4',
    }),
  );
}

function drawChannel(preset, index) {
  const channel = preset.kanaele[index];
  const response = responseOf(shownPart(channel), preset.amp);
  const isSelected = index === editor.channel;
  if (isSelected) {
    drawOriginal(index);
  }
  append(
    levelLine(levelsOf(response, baseLevel(preset, index)), {
      stroke: CHANNEL_COLORS[index],
      'stroke-width': isSelected ? 3 : 1.4,
      opacity: isSelected ? 1 : 0.55,
    }),
  );
  if (isSelected && editor.showPhase) {
    drawPhase(response, channel);
  }
}

/** Dashed line: the selected output including the EQ of the inputs feeding it. */
function drawWithInputEq(preset, index) {
  const part = preset.kanaele[index];
  const input = FREQUENCIES.map((f) => inputResponse(preset, index, f));
  const feeds = feedingInputs(preset, index);
  if (!input.some((value) => Math.abs(decibelsOf(value)) > VISIBLE_DB)) {
    const isBypassed = feeds.some((feed) => {
      const { aus: bypassed, eq } = preset.kanaele[feed.input].ein;
      return bypassed && eq.some((band) => band.an && band.db);
    });
    return isBypassed ? 'Eingangs-EQ ist umgangen' : '';
  }
  const response = responseOf(part, preset.amp).map((value, i) => multiply(value, input[i]));
  append(
    levelLine(levelsOf(response, totalGain(preset, index)), {
      class: 'with-input-eq',
      stroke: '#fff',
      'stroke-width': 1.8,
      'stroke-dasharray': '9 6',
    }),
  );
  const numbers = feeds.map((feed) => feed.input + 1).join('+');
  const isMixed = feeds.length > 1 && preset.amp === 'CVR';
  return 'Gestrichelt: mit Eingangs-EQ' + (isMixed ? ` (Eingänge ${numbers})` : '');
}

/** The chart shrinks with the page. On a phone the handles would be too small to see. */
const handleScale = () => Math.max(1, (0.9 * VIEW_WIDTH) / ($('#chart').clientWidth || VIEW_WIDTH));

function drawHandle(band, index, base) {
  const isSelected = index === editor.selectedBand;
  const size = handleScale();
  const hasLevel = !/Allpass|Notch|pass$/.test(band.typ);
  const x = xOf(band.hz);
  const y = yOf(base + (hasLevel ? band.db : 0));
  append(
    svgNode('circle', {
      cx: x,
      cy: y,
      r: size * (isSelected ? HANDLE_RADIUS + 2 : HANDLE_RADIUS),
      fill: CHANNEL_COLORS[editor.channel],
      stroke: '#fff',
      'stroke-width': size * (isSelected ? 3 : 1.2),
      class: 'handle',
      'data-band': index,
    }),
    svgNode(
      'text',
      {
        x,
        y: y + 4 * size,
        'text-anchor': 'middle',
        style: `font-size:${HANDLE_FONT_SIZE * size}px`,
        class: 'handle-number',
      },
      index + 1,
    ),
  );
}

function drawHandles(preset) {
  const part = shownPart(preset.kanaele[editor.channel]);
  const base = baseLevel(preset, editor.channel);
  part.eq.forEach((band, i) => {
    if (band.an) {
      drawHandle(band, i, base);
    }
  });
  const missing = bandsNotDrawn(part).map((band) => band.typ);
  if (missing.length) {
    appendNote('Nicht gezeichnet: ' + missing.join(', '), BOTTOM_NOTE_Y);
  }
}

function drawFilterChart(preset) {
  const indices = [...preset.kanaele.keys()];
  // While dragging the scale stays, otherwise the handle would run away from the pointer
  if (!editor.drag) {
    const loudest = Math.max(...indices.map((i) => baseLevel(preset, i)));
    fitScale(showsInput() ? INPUT_CHART_TOP_DB : loudest + 10);
  }
  drawGrid();
  // The selected channel comes last, on top of the others
  for (const i of [...indices.filter((i) => i !== editor.channel), editor.channel]) {
    drawChannel(preset, i);
  }
  if (!showsInput()) {
    const text = drawWithInputEq(preset, editor.channel);
    appendNote(text, editor.showPhase ? SECOND_NOTE_Y : NOTE_Y);
  }
  if (!editor.showOriginal) {
    drawHandles(preset);
  }
}

onRedraw(() => {
  $('#chart').replaceChildren();
  if (editor.showAcoustic && !showsInput()) {
    drawAcousticChart(shownPreset());
  } else {
    drawFilterChart(shownPreset());
  }
});
