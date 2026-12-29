// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
const $ = (s) => document.querySelector(s);
const E = (t, a = {}, ...k) => {
  const e = document.createElement(t);
  for (const [x, y] of Object.entries(a)) {
    x.startsWith('on')
      ? (e[x] = y)
      : x === 'class'
        ? (e.className = y)
        : x in e && x !== 'list'
          ? (e[x] = y)
          : e.setAttribute(x, y);
  }
  e.append(...k.filter((x) => x != null));
  return e;
};
const kl = (x) => JSON.parse(JSON.stringify(x));
const FARBE = ['#4aa3ff', '#ff9f45', '#5fd38d', '#d58bff'];
const XO = {
  CVR: ['BW12', 'Bes12', 'LR12', 'BW18', 'BW24', 'Bes24', 'LR24', 'BW36', 'BW48', 'Bes48', 'LR48'],
  IPD: ['BW6', 'Bes6', 'BW12', 'Bes12', 'LR12', 'BW18', 'Bes18', 'BW24', 'Bes24', 'LR24'],
};
const EQT = {
  CVR: ['Glocke', 'Low Shelf', 'High Shelf', 'Allpass 1', 'Allpass'],
  IPD: [
    'Glocke',
    'Notch',
    'Allpass',
    'Low Shelf',
    'High Shelf',
    'Bandpass',
    'Hochpass',
    'Tiefpass',
  ],
};
let vorher = false;
let live = null;
let D = null;
let O = null;
let alt = false;
let H = [];
let Z = [];
let K = 0;
let gruppe = new Set();
let clip = null;
let seite = 'a';
let phase = false;
let amps = [];
let ziel = null;
let band = -1;
let gesp = null;
let mt;
function meld(t, ok) {
  clearTimeout(mt);
  const m = $('#message');
  m.textContent = t;
  m.hidden = !t;
  m.classList.toggle('schlecht', !ok);
  if (t) {
    mt = setTimeout(() => (m.hidden = true), ok ? 4500 : 12000);
  }
}
async function post(u, d = {}) {
  let r;
  try {
    r = await fetch(u, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Amp': '1' },
      body: JSON.stringify(d),
    });
  } catch {
    throw Error('Das Programm antwortet nicht. Läuft es noch?');
  }
  const j = await r.json();
  if (r.status === 401) {
    sperrbild(true);
  }
  if (j.fehler) {
    throw Error(j.fehler);
  }
  return j;
}
const sicher =
  (f) =>
  async (...a) => {
    try {
      return await f(...a);
    } catch (e) {
      meld(e.message);
    }
  };
async function auftrag(u, d, zeig) {
  const n = (await post(u, d)).nr;
  for (;;) {
    await new Promise((r) => setTimeout(r, 150));
    const s = await (await fetch('/auftrag')).json();
    if (s.nr !== n) {
      throw Error('Auftrag wurde ersetzt');
    }
    zeig && zeig(s);
    if (s.fertig) {
      if (s.fehler) {
        throw Error(s.fehler);
      }
      return s.ergebnis;
    }
  }
}
const zahl = (t) => {
  t = String(t).trim().replace(',', '.');
  return t === '' || !isFinite(t) ? NaN : +t;
};
const fm = (x, n = 3) => String(+(+x).toFixed(n)).replace('.', ',');
// ---------- Dokument ----------
const hol = (o, p) => p.split('.').reduce((a, x) => a?.[x], o);
const setz = (o, p, v) => {
  const s = p.split('.');
  const l = s.pop();
  hol(o, s.join('.') || '') ?? 0;
  (s.length ? hol(o, s.join('.')) : o)[l] = v;
};
function merk() {
  H.push(JSON.stringify(D));
  if (H.length > 200) {
    H.shift();
  }
  Z = [];
}
// Gleiche Kanaele werden gemeinsam bearbeitet (Haekchen sichtbar). Der Link im IPD wird nicht benutzt: er koppelt im Betrieb nichts.
const wohin = (p) => new Set(/^mix/.test(p) ? [K] : [K, ...gruppe]);
const gleich = (a, b) =>
  a.name &&
  ['name', 'hp', 'lp', 'eq', 'aus', 'schutz'].every(
    (x) => JSON.stringify(a[x]) === JSON.stringify(b[x]),
  );
const gruppieren = () => {
  gruppe = new Set(
    D.kanaele.map((_, i) => i).filter((i) => i !== K && gleich(D.kanaele[i], D.kanaele[K])),
  );
};
let zugT = 0;
let zugP = '';
function aendern(p, v, zug) {
  const j = Date.now();
  if (!(zug && zugP === p && j - zugT < 900)) {
    merk();
  }
  zugP = p;
  zugT = j;
  for (const k of wohin(p)) {
    setz(D.kanaele[k], p, kl(v));
  }
}
function neuDok(d, nr = 0, ausLive) {
  if (!ausLive) {
    parken();
  }
  if (live && !ausLive) {
    liveEnde();
  }
  if (d.amp === 'IPD') {
    d.kopplung = [false, false];
  }
  D = d;
  O = kl(d);
  H = [];
  Z = [];
  K = Math.min(nr, d.kanaele.length - 1);
  gruppieren();
  offenMix = new Set();
  band = -1;
  alt = false;
  gesp = JSON.stringify(D);
  seite = 'a';
  zeichne();
}
const zeig = () => (alt ? O : D);
const offen = () => D && JSON.stringify(D) !== gesp;
// Nie fragen: Ungespeichertes wird geparkt und laesst sich mit einem Knopf zurueckholen. Live beenden aendert am Amp nichts.
let geparkt = null;
const parken = () => {
  if (!live && offen() && !(gesp && !unterschiede(JSON.parse(gesp), D).length)) {
    geparkt = { d: kl(D), name: D.name };
    parkt();
  }
};
const parkt = () => {
  const b = $('#park');
  b.hidden = !geparkt;
  if (geparkt) {
    b.textContent = 'Zurück zu „' + geparkt.name + '“ (nicht gespeichert)';
  }
};
// Zweiter Druck auf denselben Knopf statt eines zweiten Fensters
const zweimal = (txt) => {
  const b = [...$('#dialog').querySelectorAll('button.haupt')].pop();
  if (!b || b.dataset.ja === txt) {
    return true;
  }
  b.dataset.ja = txt;
  b.textContent = txt;
  return false;
};
async function geladen(r, name) {
  if (r.art === 'amp') {
    return ampdatei(r.inhalt, name);
  }
  if (r.art === 'messung') {
    throw Error('Das ist eine Messung. Bitte über „Messungen verwalten“ ansehen.');
  }
  if (r.preset) {
    neuDok(r.preset);
    meld('„' + r.preset.name + '“ geladen', true);
    return;
  }
  let x = r.daten;
  let h = [];
  if (!D) {
    neuDok((await post('/neu', { amp: r.amp })).preset);
  }
  const t = r.teil;
  if (r.amp !== D.amp) {
    if (t === 'kanal') {
      const w = await post('/wandeln', { kanal: x, von: r.amp, nach: D.amp });
      x = w.kanal;
      h = w.hinweise;
    } else {
      const b = kl(D.kanaele[K]);
      const w = await teilWandeln(t === 'eq8' ? ['eq', 'hp', 'lp'] : TEIL[t], x, r.amp);
      x = w.x;
      h = w.h;
    }
  }
  einsetzen(t, x);
  if (t === 'kanal' && r.weitere?.length) {
    h.push('Die Datei hat weitere Wege, geladen ist nur der erste');
  }
  meld(
    (r.name || name) +
      ' in Kanal ' +
      (D.amp === 'IPD' ? 'AB'[K] : K + 1) +
      ' eingesetzt' +
      (h.length ? '. ' + h.join('. ') : ''),
    !h.length,
  );
}
const TEIL = {
  kanal: ['name', 'delay', 'invert', 'aus', 'hp', 'lp', 'eq', 'schutz', 'trim'],
  eq: ['eq'],
  weichen: ['hp', 'lp'],
  limiter: ['schutz'],
  eq8: ['eq', 'hp', 'lp', 'aus'],
  eingang: ['ein'],
};
async function teilWandeln(felder, x, von) {
  const v = {
    name: '',
    delay: 0,
    invert: false,
    aus: false,
    hp: { an: false, typ: 'LR24', hz: 20 },
    lp: { an: false, typ: 'LR24', hz: 19900 },
    eq: [],
    schutz: null,
    ...x,
  };
  if (!v.schutz) {
    v.schutz =
      von === 'CVR'
        ? {
            peak_v: 100,
            peak_hold: 20,
            peak_decay: 320,
            rms_v: 28,
            rms_attack: 1500,
            rms_release: 3,
          }
        : {
            limit_dbv: 36,
            limit_release: 50,
            komp_dbv: 28,
            komp_ratio: 25,
            komp_attack: 1000,
            komp_hold: 500,
            komp_release: 2500,
            komp_gain: 0,
          };
  }
  if (felder.includes('ein')) {
    throw Error('Der Eingang lässt sich nicht zwischen CVR und IPD umrechnen');
  }
  const w = await post('/wandeln', { kanal: v, von, nach: D.amp });
  const o = {};
  for (const f of felder) {
    if (f in w.kanal) {
      o[f] = w.kanal[f];
    }
  }
  return { x: o, h: w.hinweise.filter((h) => felder.includes('schutz') || !/Peak/.test(h)) };
}
function einsetzen(t, x) {
  merk();
  for (const k of wohin(t === 'eingang' ? 'ein' : t)) {
    for (const f of TEIL[t].concat(t === 'kanal' ? ['gain'] : [])) {
      if (f in x) {
        D.kanaele[k][f] = kl(x[f]);
      }
    }
  }
  zeichne();
}
// ---------- Filter (gleiche Formeln wie im Amp gemessen) ----------
const mul = (a, b) => [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]];
const div = (a, b) => {
  const n = b[0] ** 2 + b[1] ** 2 || 1e-30;
  return [(a[0] * b[0] + a[1] * b[1]) / n, (a[1] * b[0] - a[0] * b[1]) / n];
};
const poly = (c, s) =>
  c.reduce(
    (a, x) => {
      const m = mul(a, s);
      return [m[0] + x, m[1]];
    },
    [0, 0],
  );
const BW = {
  1: [[1, 1]],
  2: [[1, Math.SQRT2, 1]],
  3: [
    [1, 1],
    [1, 1, 1],
  ],
  4: [
    [1, 0.76536686, 1],
    [1, 1.84775907, 1],
  ],
  6: [
    [1, 0.51763809, 1],
    [1, 1.41421356, 1],
    [1, 1.93185165, 1],
  ],
  8: [
    [1, 0.39018064, 1],
    [1, 1.11114047, 1],
    [1, 1.66293922, 1],
    [1, 1.96157056, 1],
  ],
};
function weiche(x, hoch, f, amp) {
  if (!x.an) {
    return [1, 0];
  }
  const r = f / x.hz;
  const s = hoch ? [0, -1 / r] : [0, r];
  const m = /([A-Za-z]+)(\d+)/.exec(x.typ);
  const n = m[2] / 6;
  let q;
  if (m[1] === 'BW') {
    q = BW[n];
  } else if (m[1] === 'LR') {
    q = [...BW[n / 2], ...BW[n / 2]];
  } else if (n === 1) {
    q = [[1, 1]];
  } else if (amp === 'CVR' || n === 2) {
    q = Array(n / 2).fill([1, Math.sqrt(3), 1]);
  } else {
    q = [n === 3 ? [1, 2.4329, 2.4662, 1] : [1, 3.1239, 4.3916, 3.2011, 1]];
  }
  let h = [1, 0];
  for (const c of q) {
    h = div(h, poly(c, s));
  }
  return h;
}
function eqband(b, f, amp) {
  if (!b.an) {
    return [1, 0];
  }
  const fs = amp === 'CVR' ? 48000 : 96000;
  const w = (2 * Math.PI * b.hz) / fs;
  const c = Math.cos(w);
  const s = Math.sin(w);
  const z = (2 * Math.PI * f) / fs;
  const e1 = [Math.cos(z), -Math.sin(z)];
  const e2 = [Math.cos(2 * z), -Math.sin(2 * z)];
  const bq = (B, A) =>
    div(
      [B[0] + B[1] * e1[0] + B[2] * e2[0], B[1] * e1[1] + B[2] * e2[1]],
      [A[0] + A[1] * e1[0] + A[2] * e2[0], A[1] * e1[1] + A[2] * e2[1]],
    );
  if (b.typ === 'Allpass 1') {
    const r = f / b.hz;
    return div([1, -r], [1, r]);
  }
  if (b.typ === 'Allpass') {
    const a = s / 2 / (amp === 'IPD' ? b.q / 2 : b.q);
    return bq([1 - a, -2 * c, 1 + a], [1 + a, -2 * c, 1 - a]);
  }
  const A = 10 ** (b.db / 40);
  if (b.typ === 'Glocke') {
    const a = s / 2 / Math.max(0.05, b.q);
    return bq([1 + a * A, -2 * c, 1 - a * A], [1 + a / A, -2 * c, 1 - a / A]);
  }
  if (b.typ === 'Low Shelf' || b.typ === 'High Shelf') {
    const S =
      amp === 'IPD'
        ? Math.max(0.25, ((Math.min(25, Math.max(3, b.q)) - 6) * 5) / 48)
        : Math.max(0.05, b.q);
    const q = Math.sqrt(A) * s * Math.sqrt(Math.max(0, (A + 1 / A) * (1 / S - 1) + 2));
    const k = b.typ === 'Low Shelf' ? 1 : -1;
    return bq(
      [
        A * (A + 1 - k * (A - 1) * c + q),
        k * 2 * A * (A - 1 - k * (A + 1) * c),
        A * (A + 1 - k * (A - 1) * c - q),
      ],
      [
        A + 1 + k * (A - 1) * c + q,
        -k * 2 * (A - 1 + k * (A + 1) * c),
        A + 1 + k * (A - 1) * c - q,
      ],
    );
  }
  if (b.typ === 'Notch') {
    const a = s / 2 / Math.max(0.05, b.q);
    return bq([1, -2 * c, 1], [1 + a, -2 * c, 1 - a]);
  }
  return [1, 0];
}
function gang(t, f, amp) {
  let h = mul(weiche(t.hp, 1, f, amp), weiche(t.lp, 0, f, amp));
  if (!t.aus) {
    for (const b of t.eq) {
      h = mul(h, eqband(b, f, amp));
    }
  }
  return h;
}
const unbek = (t) =>
  t.eq.filter(
    (b) =>
      b.an &&
      !['Glocke', 'Notch', 'Allpass', 'Allpass 1', 'Low Shelf', 'High Shelf'].includes(b.typ),
  );
const pegel = (k, amp) =>
  amp === 'CVR' ? k.gain + k.trim + k.volume : 32.6 + k.gain + k.ein.gain + k.schutz.komp_gain;
// Eingaenge, die Ausgang i speisen: [Kanal mit dem Eingangs-EQ, Faktor]. CVR: Eingangs-EQ sitzt vor der Matrix. IPD: Analog und AES sind dasselbe Signal, der EQ gehoert zum Kanal.
const speist = (d, i) => {
  const m = d.kanaele[i].mix;
  if (d.amp === 'CVR') {
    return m.map((x, q) => (x.an ? [q, 10 ** (x.db / 20)] : 0)).filter(Boolean);
  }
  return [0, 1]
    .map((q) => Math.max(...[m[q], m[q + 2]].map((x) => (x?.an ? 10 ** (x.db / 20) : 0))))
    .filter(Boolean)
    .map((v) => [i, v]);
};
const matrix = (d, i) => {
  const s = speist(d, i).reduce((a, x) => a + x[1], 0);
  return s ? 20 * Math.log10(s) : 0;
};
const ges = (d, i) => pegel(d.kanaele[i], d.amp) + matrix(d, i);
const vorEq = (d, i, f) => {
  const s = speist(d, i);
  const n = s.reduce((a, x) => a + x[1], 0);
  if (!n) {
    return [1, 0];
  }
  return s.reduce(
    (a, [q, v]) => {
      const g = gang(d.kanaele[q].ein, f, d.amp);
      return [a[0] + (g[0] * v) / n, a[1] + (g[1] * v) / n];
    },
    [0, 0],
  );
};
const FQ = Array.from({ length: 241 }, (_, i) => 20 * 2 ** (i / 24.2)).filter((f) => f <= 20000);
// ---------- Kurve ----------
let yo = 48;
const X = (f) => 40 + (Math.log(f / 20) / Math.log(1000)) * 950;
const IX = (x) => 20 * Math.exp(((x - 40) / 950) * Math.log(1000));
const Y = (d) => 14 + ((yo - d) / 60) * 346;
const SP = 60 / 346;
const S = (t, a, x) => {
  const e = document.createElementNS('http://www.w3.org/2000/svg', t);
  for (const k in a) {
    e.setAttribute(k, a[k]);
  }
  if (x != null) {
    e.textContent = x;
  }
  return e;
};
function kurve() {
  const d = zeig();
  const svg = $('#svg');
  const ein = seite === 'e';
  svg.replaceChildren();
  if (akustik && !ein) {
    return akukurve(d, svg);
  }
  const pg = d.kanaele.map((k, i) => (ein ? 0 : ges(d, i)));
  if (!zieh) {
    yo = ein ? 30 : Math.ceil((Math.max(...pg) + 10) / 6) * 6;
  }
  for (let q = yo - 60; q <= yo; q += 6) {
    svg.append(
      S('line', { x1: 40, x2: 990, y1: Y(q), y2: Y(q), stroke: q === 0 ? '#566370' : '#262e36' }),
    );
    if (q % 12 === 0) {
      svg.append(S('text', { x: 34, y: Y(q) + 4, 'text-anchor': 'end' }, q));
    }
  }
  for (const f of [
    20, 30, 40, 50, 60, 80, 100, 200, 300, 400, 500, 1000, 2000, 3000, 5000, 10000, 20000,
  ]) {
    svg.append(S('line', { x1: X(f), x2: X(f), y1: 14, y2: 360, stroke: '#262e36' }));
    if ([20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000].includes(f)) {
      svg.append(
        S('text', { x: X(f), y: 375, 'text-anchor': 'middle' }, f < 1000 ? f : f / 1000 + 'k'),
      );
    }
  }
  const reihe = d.kanaele
    .map((_, i) => i)
    .filter((i) => i !== K)
    .concat(K);
  for (const i of reihe) {
    const k = d.kanaele[i];
    const t = ein ? k.ein : k;
    const g = FQ.map((f) => gang(t, f, d.amp));
    svg.append(
      S('polyline', {
        points: FQ.map(
          (f, j) =>
            X(f).toFixed(1) +
            ',' +
            Math.min(
              362,
              Math.max(10, Y(pg[i] + 20 * Math.log10(Math.hypot(...g[j]) + 1e-9))),
            ).toFixed(1),
        ).join(' '),
        fill: 'none',
        stroke: FARBE[i],
        'stroke-width': i === K ? 3 : 1.4,
        opacity: i === K ? 1 : 0.55,
      }),
    );
    if (phase && i === K) {
      let s = '';
      let v = null;
      FQ.forEach((f, j) => {
        let p = (Math.atan2(g[j][1], g[j][0]) * 180) / Math.PI;
        if (!ein && k.invert) {
          p = ((p + 360) % 360) - 180;
        }
        s +=
          (v === null || Math.abs(p - v) > 200 ? 'M' : 'L') +
          X(f).toFixed(1) +
          ' ' +
          (187 - (p / 180) * 160).toFixed(1);
        v = p;
      });
      svg.append(
        S('path', {
          d: s,
          fill: 'none',
          stroke: FARBE[i],
          'stroke-width': 1.5,
          'stroke-dasharray': '5 4',
          opacity: 0.9,
        }),
        S('text', { x: 985, y: 26, 'text-anchor': 'end' }, 'Phase ±180°, ohne Delay'),
      );
    }
  }
  if (!ein) {
    d.kanaele.forEach((k, i) => {
      if (i === K && JSON.stringify(k) !== JSON.stringify(O.kanaele[i]) && !alt) {
        svg.insertBefore(
          S('polyline', {
            points: FQ.map(
              (f) =>
                X(f).toFixed(1) +
                ',' +
                Math.min(
                  362,
                  Math.max(
                    10,
                    Y(
                      ges(O, i) +
                        20 * Math.log10(Math.hypot(...gang(O.kanaele[i], f, d.amp)) + 1e-9),
                    ),
                  ),
                ).toFixed(1),
            ).join(' '),
            fill: 'none',
            stroke: '#8a96a3',
            'stroke-width': 1.4,
            'stroke-dasharray': '2 4',
          }),
          svg.lastChild,
        );
      }
    });
  }
  {
    const h = FQ.map((f) => vorEq(d, K, f));
    const wirkt = h.some((x) => Math.abs(20 * Math.log10(Math.hypot(...x) + 1e-9)) > 0.05);
    const sp = speist(d, K);
    const an = sp.some(
      ([q]) => d.kanaele[q].ein.aus && d.kanaele[q].ein.eq.some((b) => b.an && b.db),
    );
    let tx = an ? 'Eingangs-EQ ist umgangen' : '';
    if (!ein && wirkt) {
      tx =
        'Gestrichelt: mit Eingangs-EQ' +
        (sp.length > 1 && d.amp === 'CVR'
          ? ' (Eingänge ' + sp.map((x) => x[0] + 1).join('+') + ')'
          : '');
      svg.append(
        S('polyline', {
          class: 'mitein',
          points: FQ.map(
            (f, j) =>
              X(f).toFixed(1) +
              ',' +
              Math.min(
                362,
                Math.max(
                  10,
                  Y(
                    pg[K] +
                      20 *
                        Math.log10(Math.hypot(...mul(gang(d.kanaele[K], f, d.amp), h[j])) + 1e-9),
                  ),
                ),
              ).toFixed(1),
          ).join(' '),
          fill: 'none',
          stroke: '#fff',
          'stroke-width': 1.8,
          'stroke-dasharray': '9 6',
        }),
      );
    }
    if (tx && !ein) {
      svg.append(S('text', { x: 985, y: phase ? 44 : 26, 'text-anchor': 'end' }, tx));
    }
  }
  if (alt) {
    return;
  }
  const k = d.kanaele[K];
  const t = ein ? k.ein : k;
  t.eq.forEach((b, n) => {
    if (!b.an) {
      return;
    }
    const c = S('circle', {
      cx: X(b.hz),
      cy: Y(pg[K] + (/Allpass|Notch|pass$/.test(b.typ) ? 0 : b.db)),
      r: n === band ? 10 : 8,
      fill: FARBE[K],
      stroke: '#fff',
      'stroke-width': n === band ? 3 : 1.2,
      class: 'pt',
      'data-n': n,
    });
    svg.append(
      c,
      S(
        'text',
        {
          x: X(b.hz),
          y: Y(pg[K] + (/Allpass|Notch|pass$/.test(b.typ) ? 0 : b.db)) + 4,
          'text-anchor': 'middle',
          style: 'fill:#06121f;font-weight:700;pointer-events:none',
        },
        n + 1,
      ),
    );
  });
  const u = unbek(t);
  if (u.length) {
    svg.append(
      S(
        'text',
        { x: 985, y: 352, 'text-anchor': 'end' },
        'Nicht gezeichnet: ' + u.map((b) => b.typ).join(', '),
      ),
    );
  }
}
// ---------- Messungen: Name der Messung = Anfang des Boxennamens (B18 gilt fuer B18_80, B18_100 ...) ----------
let MS = {};
let akustik = false;
const messungen = sicher(async () => {
  MS = await (await fetch('/messungen')).json();
  const n = Object.keys(MS).length;
  $('#mstand').textContent = n
    ? n + ' Boxen gemessen: ' + Object.keys(MS).join(', ')
    : 'Noch keine Box gemessen. Mit Messungen zeigt die Kurve den echten Verlauf und das Programm schlägt Delay und Polarität vor.';
});
const mzu = (k) => {
  const n = (k.name || '').toLowerCase();
  return Object.keys(MS)
    .filter((m) => {
      const x = m.toLowerCase();
      return n === x || n.startsWith(x + '_') || n.startsWith(x + ' ');
    })
    .sort((a, b) => b.length - a.length)[0];
};
function mwert(m, f) {
  const p = m.punkte;
  if (f < p[0][0] || f > p[p.length - 1][0]) {
    return null;
  }
  let a = 0;
  let b = p.length - 1;
  while (b - a > 1) {
    const c = (a + b) >> 1;
    p[c][0] <= f ? (a = c) : (b = c);
  }
  const t = (f - p[a][0]) / (p[b][0] - p[a][0] || 1);
  const d = ((p[b][2] - p[a][2] + 540) % 360) - 180;
  const q = ((p[a][2] + t * d) * Math.PI) / 180;
  const g = 10 ** ((p[a][1] + t * (p[b][1] - p[a][1])) / 20);
  return [g * Math.cos(q), g * Math.sin(q)];
}
const dreh = (h, f, ms, um) => {
  const w = (-2 * Math.PI * f * ms) / 1000;
  const s = um ? -1 : 1;
  return mul(h, [s * Math.cos(w), s * Math.sin(w)]);
};
function akg(k, amp, f, mitDelay) {
  const n = mzu(k);
  const h = n && mwert(MS[n], f);
  if (!h) {
    return null;
  }
  const g = 10 ** (pegel(k, amp) / 20);
  const x = mul(gang(k, f, amp), [h[0] * g, h[1] * g]);
  return mitDelay ? dreh(x, f, k.delay, k.invert) : x;
}
function akukurve(d, svg) {
  const da = d.kanaele.map((k, i) => ({ k, i })).filter((x) => mzu(x.k));
  const fehlt = d.kanaele.filter((k) => k.name && !mzu(k)).map((k) => k.name);
  const erste = da.filter((x, j) => da.findIndex((y) => y.k.name === x.k.name) === j);
  const kurven = erste.map((x) => ({
    ...x,
    g: FQ.map((f) => {
      const h = akg(x.k, d.amp, f, true);
      const v = 10 ** (matrix(d, x.i) / 20);
      return h && [h[0] * v, h[1] * v];
    }),
  }));
  const sum = FQ.map((_, j) => {
    const w = kurven.map((x) => x.g[j]).filter(Boolean);
    return w.length ? w.reduce((a, b) => [a[0] + b[0], a[1] + b[1]]) : null;
  });
  const db = (h) => 20 * Math.log10(Math.hypot(...h) + 1e-12);
  yo = da.length
    ? Math.ceil(
        (Math.max(
          ...sum.filter(Boolean).map(db),
          ...kurven.flatMap((x) => x.g.filter(Boolean).map(db)),
        ) +
          4) /
          6,
      ) * 6
    : 48;
  raster(svg);
  const linie = (g, a) => {
    let t = '';
    let an = false;
    g.forEach((h, j) => {
      if (!h) {
        an = false;
        return;
      }
      t +=
        (an ? 'L' : 'M') +
        X(FQ[j]).toFixed(1) +
        ' ' +
        Math.min(362, Math.max(10, Y(db(h)))).toFixed(1);
      an = true;
    });
    svg.append(S('path', { d: t, fill: 'none', ...a }));
  };
  for (const x of kurven) {
    linie(x.g, { stroke: FARBE[x.i], 'stroke-width': 2 });
    if (phase) {
      let t = '';
      let v = null;
      x.g.forEach((h, j) => {
        if (!h || db(h) < yo - 45) {
          v = null;
          return;
        }
        const p = (Math.atan2(h[1], h[0]) * 180) / Math.PI;
        t +=
          (v === null || Math.abs(p - v) > 200 ? 'M' : 'L') +
          X(FQ[j]).toFixed(1) +
          ' ' +
          (187 - (p / 180) * 160).toFixed(1);
        v = p;
      });
      svg.append(
        S('path', {
          d: t,
          fill: 'none',
          stroke: FARBE[x.i],
          'stroke-width': 1.3,
          'stroke-dasharray': '5 4',
        }),
      );
    }
  }
  if (kurven.length > 1) {
    linie(sum, { stroke: '#fff', 'stroke-width': 2.6, class: 'summe' });
  }
  svg.append(
    S(
      'text',
      { x: 985, y: 26, 'text-anchor': 'end' },
      !da.length
        ? 'Für diese Boxen gibt es noch keine Messung'
        : (kurven.length > 1
            ? 'Weiß: Summe aus ' + kurven.map((x) => x.k.name).join(' und ')
            : kurven[0].k.name) +
            (fehlt.length ? '. Ohne Messung: ' + [...new Set(fehlt)].join(', ') : ''),
    ),
  );
}
function raster(svg) {
  for (let q = yo - 60; q <= yo; q += 6) {
    svg.append(
      S('line', { x1: 40, x2: 990, y1: Y(q), y2: Y(q), stroke: q === 0 ? '#566370' : '#262e36' }),
    );
    if (q % 12 === 0) {
      svg.append(S('text', { x: 34, y: Y(q) + 4, 'text-anchor': 'end' }, q));
    }
  }
  for (const f of [
    20, 30, 40, 50, 60, 80, 100, 200, 300, 400, 500, 1000, 2000, 3000, 5000, 10000, 20000,
  ]) {
    svg.append(S('line', { x1: X(f), x2: X(f), y1: 14, y2: 360, stroke: '#262e36' }));
    if ([20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000].includes(f)) {
      svg.append(
        S('text', { x: X(f), y: 375, 'text-anchor': 'middle' }, f < 1000 ? f : f / 1000 + 'k'),
      );
    }
  }
}
// Delay und Polaritaet suchen: gleiche Rechnung wie kombi_rechnen.abstimmen
const FA = Array.from({ length: 160 }, (_, i) => 30 * 10 ** (i / 159));
function abstimmen(top, sub, amp, naeher, angleich) {
  let r = FA.map((f) => {
    const t = akg(top, amp, f);
    const s = akg(sub, amp, f);
    return t && s ? { f, t: dreh(t, f, -naeher / 34.3, false), s } : null;
  }).filter(Boolean);
  if (r.length < 20) {
    throw Error('Die Messungen überlappen im Bassbereich nicht genug');
  }
  const b = (h) => Math.hypot(...h);
  let korr = 1;
  if (angleich) {
    const fx = Math.sqrt((top.hp.an ? top.hp.hz : sub.lp.hz) * (sub.lp.an ? sub.lp.hz : top.hp.hz));
    const x = r.reduce((a, c) =>
      Math.abs(Math.log(c.f / fx)) < Math.abs(Math.log(a.f / fx)) ? c : a,
    );
    korr = b(x.t) / (b(x.s) || 1e-12);
    r = r.map((x) => ({ ...x, s: [x.s[0] * korr, x.s[1] * korr] }));
  }
  const mx = Math.max(...r.map((x) => Math.max(b(x.t), b(x.s))));
  let g = 0;
  for (const x of r) {
    const d = Math.abs(20 * Math.log10((b(x.t) + 1e-12) / (b(x.s) + 1e-12)));
    x.w = Math.max(b(x.t), b(x.s)) > mx * 10 ** (-25 / 20) ? Math.max(0, 1 - d / 15) ** 2 : 0;
    g += x.w;
    const q = mul(x.t, [x.s[0], -x.s[1]]);
    const n = b(q) || 1;
    x.p = [q[0] / n, q[1] / n];
  }
  if (r.filter((x) => x.w > 0.05).length < 5) {
    throw Error('Top und Sub überlappen nicht: Pegel oder Trennfrequenz prüfen');
  }
  for (const x of r) {
    x.w /= g;
  }
  const v = (d) =>
    r.reduce((a, x) => {
      const w = (-2 * Math.PI * x.f * d) / 1000;
      return a + x.w * (x.p[0] * Math.cos(w) - x.p[1] * Math.sin(w));
    }, 0);
  const erg = [];
  const N = 2000;
  const k = [];
  for (let i = -N; i <= N; i++) {
    k.push(v(i / 100));
  }
  for (const pol of [1, -1]) {
    for (let i = 1; i < 2 * N; i++) {
      const c = pol * k[i];
      if (c > 0 && c >= pol * k[i - 1] && c > pol * k[i + 1]) {
        const d = (i - N) / 100;
        let ph = 0;
        let vl = 0;
        for (const x of r) {
          const y = dreh(x.p, x.f, d, pol < 0);
          ph += x.w * Math.atan2(y[1], y[0]) ** 2;
          const t = dreh(x.t, x.f, d, pol < 0);
          vl +=
            x.w * 20 * Math.log10((b(x.t) + b(x.s)) / (b([t[0] + x.s[0], t[1] + x.s[1]]) + 1e-12));
        }
        erg.push({
          guete: c,
          ms: d,
          um: pol < 0,
          fehler: (Math.sqrt(ph) * 180) / Math.PI,
          verlust: vl,
        });
      }
    }
  }
  erg.sort((a, b) => b.guete - a.guete);
  return {
    erg: erg.slice(0, 5),
    korr: 20 * Math.log10(korr),
    mitte: Math.exp(r.reduce((a, x) => a + x.w * Math.log(x.f), 0)),
  };
}
let zieh = null;
const pre = () => (seite === 'e' ? 'ein.eq.' : 'eq.');
$('#svg').onpointerdown = (e) => {
  const n = e.target.dataset?.n;
  if (n == null || alt) {
    return;
  }
  band = +n;
  zieh = { n: +n };
  $('#svg').setPointerCapture(e.pointerId);
  merk();
  H.pop();
  zieh.start = JSON.stringify(D);
  karten();
  kurve();
};
$('#svg').onpointermove = (e) => {
  const r = $('#svg').getBoundingClientRect();
  const x = ((e.clientX - r.left) / r.width) * 1000;
  const y = ((e.clientY - r.top) / r.height) * 380;
  if (!zieh) {
    const f = IX(x);
    if (f >= 20 && f <= 20000) {
      const t = seite === 'e' ? zeig().kanaele[K].ein : zeig().kanaele[K];
      $('#lese').textContent =
        (f < 1000 ? Math.round(f) + ' Hz' : fm(f / 1000, 2) + ' kHz') +
        '  ' +
        fm(
          (seite === 'e' ? 0 : ges(zeig(), K)) +
            20 * Math.log10(Math.hypot(...gang(t, f, D.amp)) + 1e-9),
          1,
        ) +
        ' dB';
    }
    return;
  }
  const p = pre() + zieh.n;
  const b = hol(D.kanaele[K], p);
  const mx = D.amp === 'CVR' ? 18 : 12;
  const f = Math.min(20000, Math.max(20, IX(x)));
  const db =
    Math.round(
      Math.max(-mx, Math.min(mx, yo - (y - 14) * SP - (seite === 'e' ? 0 : ges(D, K)))) * 10,
    ) / 10;
  for (const k of wohin(p)) {
    const c = hol(D.kanaele[k], p);
    c.hz = +(f < 100 ? f.toFixed(1) : f.toFixed(0));
    if (!/pass/.test(c.typ) && c.typ !== 'Notch') {
      c.db = db;
    }
  }
  if (D.amp === 'IPD') {
    b.hz = Math.round(b.hz);
  }
  zieh.bew = 1;
  kurve();
  werte();
};
$('#svg').onpointerup = () => {
  if (!zieh) {
    return;
  }
  if (zieh.bew) {
    H.push(zieh.start);
    Z = [];
  }
  zieh = null;
  zeichne();
};
$('#svg').addEventListener(
  'wheel',
  (e) => {
    const n = e.target.dataset?.n;
    if (n == null || alt) {
      return;
    }
    e.preventDefault();
    const p = pre() + n + '.q';
    const q = hol(D.kanaele[K], p);
    aendern(
      p,
      +Math.min(
        D.amp === 'CVR' ? 29 : 25,
        Math.max(0.1, q * (e.deltaY < 0 ? 1.1 : 1 / 1.1)),
      ).toFixed(2),
      true,
    );
    kurve();
    werte();
    knoepfe();
  },
  { passive: false },
);
// ---------- Karten ----------
// ---------- Eingangswahl: gleiche Bedienung fuer CVR (4 Eingaenge) und IPD (2, analog und/oder AES) ----------
const EW = {
  CVR: [
    ['1', 'Eingang 1'],
    ['2', 'Eingang 2'],
    ['3', 'Eingang 3'],
    ['4', 'Eingang 4'],
    ['12', '1 + 2 (Mono)'],
    ['34', '3 + 4 (Mono)'],
  ],
  IPD: [
    ['1', 'Eingang 1'],
    ['2', 'Eingang 2'],
    ['12', '1 + 2 (Mono)'],
  ],
};
const EQU = [
  ['a', 'Analog'],
  ['d', 'AES'],
  ['b', 'Analog + AES'],
];
function mixLies(k, amp) {
  const c = amp === 'CVR';
  const an = k.mix
    .map((m, i) => (m.an && m.db > (c ? -79.9 : -47.9) ? i : -1))
    .filter((i) => i >= 0);
  const db = an.length ? k.mix[an[0]].db : 0;
  const gl = an.every((i) => Math.abs(k.mix[i].db - db) < 0.01);
  const n = (a) => a.map((i) => i + 1).join('');
  if (!an.length) {
    return { w: '', db: 0, q: 'a' };
  }
  if (c) {
    return { w: gl && EW.CVR.some((x) => x[0] === n(an)) ? n(an) : 'x', db, q: 'a' };
  }
  const a = an.filter((i) => i < 2);
  const d = an.filter((i) => i > 1).map((i) => i - 2);
  const q = a.length && d.length ? 'b' : d.length ? 'd' : 'a';
  const w = n(q === 'd' ? d : a);
  return { w: gl && (q !== 'b' || n(a) === n(d)) ? w : 'x', db, q };
}
function mixSetz(k, amp, w, db, q) {
  k.mix.forEach((m, i) => {
    const e = amp === 'CVR' ? i : i % 2;
    const h = w.includes(String(e + 1)) && (amp === 'CVR' || (i < 2 ? q !== 'd' : q !== 'a'));
    m.an = h;
    m.db = h ? db : 0;
  });
}
function mixWandeln(k, von, nach, plus = 0) {
  const x = mixLies(k, von);
  if (x.w === 'x') {
    return {
      w: '1',
      db: 0,
      q: 'a',
      h: 'eigene Eingangsmischung nicht übernommen, bitte Eingang wählen',
    };
  }
  let w = x.w;
  let h = '';
  if (nach === 'IPD' && /[34]/.test(w)) {
    w = w.replace('3', '1').replace('4', '2');
    h = 'Eingang ' + x.w.split('').join(' + ') + ' ist jetzt ' + w.split('').join(' + ');
  }
  return {
    w,
    db: Math.min(12, Math.max(-47, x.db)),
    q: nach === 'IPD' ? x.q : 'a',
    h: x.q !== 'a' && nach === 'CVR' ? 'AES gibt es an der CVR nicht, jetzt analog' : h,
  };
}
function eingangskarte(c) {
  const d = zeig();
  const amp = D.amp;
  const q0 = d.kanaele.map((k) => mixLies(k, amp)).find((x) => x.w && x.w !== 'x')?.q || 'a';
  const setz = (i, w, db, q) => {
    merk();
    mixSetz(D.kanaele[i], amp, w, db, q);
    zeichne();
  };
  const zeile = (k, i) => {
    const x = mixLies(k, amp);
    const nr = c ? i + 1 : 'AB'[i];
    const s = E(
      'select',
      {
        disabled: alt,
        'aria-label': 'Eingang für Kanal ' + nr,
        style: 'flex:1;min-width:128px',
        onchange() {
          if (this.value === 'x') {
            offenMix.add(i);
            karten();
            return;
          }
          offenMix.delete(i);
          setz(i, this.value, x.w === 'x' ? 0 : x.db, x.w && x.w !== 'x' ? x.q : q0);
        },
      },
      ...[['', 'keiner'], ...EW[amp], ['x', 'eigene Mischung']].map(([v, t]) =>
        E('option', { value: v, selected: v === (offenMix.has(i) ? 'x' : x.w) }, t),
      ),
    );
    const eig = x.w === 'x' || offenMix.has(i);
    const p = E('input', {
      style: 'width:66px',
      inputMode: 'decimal',
      'aria-label': 'Pegel für Kanal ' + nr,
      value: fm(x.db, 1),
      disabled: alt || !x.w || eig,
      onfocus() {
        this.select();
      },
      onchange() {
        const v = zahl(this.value);
        const g = c ? [-79, 18] : [-47, 12];
        if (!(v >= g[0] && v <= g[1])) {
          meld('Pegel: ' + g[0] + ' bis ' + g[1] + ' dB');
          this.value = fm(x.db, 1);
          return;
        }
        setz(i, x.w, v, x.q);
      },
    });
    return E(
      'div',
      { style: 'margin-top:7px' },
      E(
        'div',
        { class: 'reihe' },
        E(
          'span',
          {
            style:
              'width:92px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border-left:4px solid ' +
              FARBE[i] +
              ';padding-left:7px',
            title: k.name,
          },
          nr + ' ' + (k.name || ''),
        ),
        s,
        p,
        E('span', { class: 'klein' }, 'dB'),
      ),
      eig
        ? E(
            'div',
            { class: 'reihe', style: 'margin:6px 0 0 92px' },
            ...k.mix.map((m, j) =>
              E(
                'label',
                { class: 'reihe klein', style: 'gap:4px' },
                E('input', {
                  type: 'checkbox',
                  checked: m.an,
                  disabled: alt,
                  onchange() {
                    merk();
                    D.kanaele[i].mix[j].an = this.checked;
                    offenMix.add(i);
                    zeichne();
                  },
                }),
                c ? '' + (j + 1) : ['1', '2', 'AES 1', 'AES 2'][j],
                E('input', {
                  style: 'width:62px',
                  inputMode: 'decimal',
                  'aria-label': 'Pegel',
                  value: fm(m.db, 1),
                  disabled: alt || !m.an,
                  onchange() {
                    const v = zahl(this.value);
                    const g = c ? [-80, 18] : [-48, 12];
                    if (!(v >= g[0] && v <= g[1])) {
                      meld('Pegel: ' + g[0] + ' bis ' + g[1] + ' dB');
                      zeichne();
                      return;
                    }
                    merk();
                    D.kanaele[i].mix[j].db = v;
                    offenMix.add(i);
                    zeichne();
                  },
                }),
              ),
            ),
          )
        : null,
    );
  };
  return karte(
    'Eingangswahl',
    null,
    E('div', { class: 'klein' }, 'Welcher Eingang auf welchen Ausgang geht'),
    ...d.kanaele.map(zeile),
    c
      ? null
      : E(
          'label',
          { class: 'reihe klein', style: 'margin-top:10px' },
          'Buchsen',
          E(
            'select',
            {
              disabled: alt,
              'aria-label': 'Buchsen',
              onchange() {
                merk();
                for (const k of D.kanaele) {
                  const x = mixLies(k, amp);
                  if (x.w && x.w !== 'x') {
                    mixSetz(k, amp, x.w, x.db, this.value);
                  }
                }
                zeichne();
              },
            },
            ...EQU.map(([v, t]) => E('option', { value: v, selected: v === q0 }, t)),
          ),
        ),
  );
}
let offenMix = new Set();
let eing = [];
let dm = true;
try {
  dm = localStorage.getItem('delay') !== 'ms';
} catch {}
const SCHALL = 0.343;
const dl = (p, m) =>
  dm ? feld('Delay m', p, [0, m, 0.01 / SCHALL], 2, SCHALL) : feld('Delay ms', p, [0, m, 0.01], 3);
const dt = (ms) => (dm ? fm(ms * SCHALL, 2) + ' m (' + fm(ms, 2) + ' ms)' : fm(ms, 2) + ' ms');
const dknopf = () =>
  E(
    'button',
    {
      title: 'Schallgeschwindigkeit 343 m/s bei 20 °C',
      onclick() {
        dm = !dm;
        try {
          localStorage.setItem('delay', dm ? 'm' : 'ms');
        } catch {}
        zeichne();
      },
    },
    dm ? 'Delay in ms' : 'Delay in m',
  );
function num(l, p, g, n = 2, z = 1) {
  const w = () => hol(zeig().kanaele[K], p);
  const i = E('input', {
    inputMode: 'decimal',
    value: fm(w() * z, n),
    disabled: alt,
    'aria-label': l,
    onfocus() {
      this.select();
    },
    onchange() {
      let x = zahl(this.value);
      if (this.value === fm(w() * z, n)) {
        return;
      }
      if (z !== 1) {
        x = +(x / z).toFixed(3);
        if (x > g[1] && x < g[1] + 0.02) {
          x = g[1];
        }
      }
      if (!(x >= g[0] && x <= g[1])) {
        meld(l + ': ' + fm(g[0] * z) + ' bis ' + fm(g[1] * z));
        this.value = fm(w() * z, n);
        return;
      }
      aendern(p, x);
      zeichne(this);
    },
    onkeydown(e) {
      const s = g[2] || 1;
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
        e.preventDefault();
        const x = Math.min(
          g[1],
          Math.max(
            g[0],
            +(w() + (e.key === 'ArrowUp' ? s : -s) * (e.shiftKey ? 10 : 1)).toFixed(3),
          ),
        );
        aendern(p, x, true);
        kurve();
        werte();
        knoepfe();
      }
    },
  });
  i.id = 'f_' + p.replace(/\./g, '_');
  eing.push(() => {
    if (document.activeElement !== i || zieh || zugP === p) {
      i.value = fm(w() * z, n);
    }
  });
  return i;
}
const feld = (l, p, g, n, z) =>
  E(
    'label',
    {
      class:
        'feld' +
        (JSON.stringify(hol(D.kanaele[K], p)) !== JSON.stringify(hol(O.kanaele[K], p))
          ? ' geaendert'
          : ''),
    },
    l,
    num(l, p, g, n, z),
  );
const wahl = (l, p, o) => {
  const w = hol(zeig().kanaele[K], p);
  const s = E('select', {
    disabled: alt,
    'aria-label': l,
    onchange() {
      aendern(p, this.value);
      zeichne();
    },
  });
  for (const x of o.includes(w) ? o : [...o, w]) {
    s.append(E('option', { value: x, selected: x === w }, x));
  }
  return s;
};
const haken = (l, p, um) =>
  E(
    'label',
    { class: 'reihe klein' },
    E('input', {
      type: 'checkbox',
      checked: um ? !hol(zeig().kanaele[K], p) : hol(zeig().kanaele[K], p),
      disabled: alt,
      onchange() {
        aendern(p, um ? !this.checked : this.checked);
        zeichne();
      },
    }),
    l,
  );
function karte(t, teil, ...k) {
  const c = E(
    'section',
    { class: 'karte' },
    E(
      'div',
      { class: 'kopf' },
      E('h2', {}, t),
      ...(teil
        ? [
            E(
              'button',
              {
                class: 'rechts',
                onclick: () => {
                  const x = {};
                  for (const f of TEIL[teil]) {
                    if (f in zeig().kanaele[K]) {
                      x[f] = kl(zeig().kanaele[K][f]);
                    }
                  }
                  if (teil === 'kanal') {
                    x.gain = zeig().kanaele[K].gain;
                  }
                  clip = { teil, amp: D.amp, x };
                  meld(t + ' kopiert', true);
                  karten();
                },
              },
              'Kopieren',
            ),
            E(
              'button',
              {
                disabled: !clip || clip.teil !== teil || alt,
                onclick: sicher(async () => {
                  let x = clip.x;
                  let h = [];
                  if (clip.amp !== D.amp) {
                    if (teil === 'kanal') {
                      const w = await post('/wandeln', { kanal: x, von: clip.amp, nach: D.amp });
                      x = w.kanal;
                      h = w.hinweise;
                    } else {
                      ({ x, h } = await teilWandeln(TEIL[teil], x, clip.amp));
                    }
                  }
                  einsetzen(teil, x);
                  meld(t + ' eingefügt' + (h.length ? '. ' + h.join('. ') : ''), !h.length);
                }),
              },
              'Einfügen',
            ),
            E(
              'button',
              {
                title: 'Nur diesen Teil als Datei in der Bibliothek ablegen',
                onclick: () => teilSpeichern(teil),
              },
              'Ablegen',
            ),
          ]
        : []),
    ),
    ...k,
  );
  return c;
}
const teilSpeichern = sicher(async (teil) => {
  const ni = E('input', {
    value: (D.kanaele[K].name || D.name) + '_' + teil,
    maxLength: 60,
    style: 'width:100%',
  });
  dialog('Diesen Teil speichern', E('label', { class: 'feld' }, 'Name', ni), [
    'Speichern',
    async () => {
      const n = ni.value.trim();
      if (!n) {
        throw Error('Bitte einen Namen eintragen');
      }
      const x = {};
      for (const f of TEIL[teil]) {
        if (f in D.kanaele[K]) {
          x[f] = D.kanaele[K][f];
        }
      }
      if (teil === 'kanal') {
        x.gain = D.kanaele[K].gain;
      }
      if (await ablegen({ teil, amp: D.amp, name: n, daten: x })) {
        $('#dialog').close();
      }
    },
  ]);
});
async function ablegen(d) {
  let r = await post('/bib/speichern', d);
  if (r.vorhanden) {
    if (!zweimal('„' + d.name + '“ ersetzen')) {
      return false;
    }
    r = await post('/bib/speichern', { ...d, ersetzen: true });
  }
  await bib();
  meld('Gespeichert: ' + r.gespeichert, true);
  return true;
}
function weichen(p) {
  const c = D.amp === 'CVR';
  return ['hp', 'lp'].map((x, i) =>
    E(
      'div',
      { class: 'reihe', style: 'margin-top:7px' },
      E(
        'label',
        { class: 'reihe', style: 'width:104px' },
        E('input', {
          type: 'checkbox',
          checked: hol(zeig().kanaele[K], p + x + '.an'),
          disabled: alt,
          onchange() {
            aendern(p + x + '.an', this.checked);
            zeichne();
          },
        }),
        i ? 'Tiefpass' : 'Hochpass',
      ),
      E(
        'span',
        { style: 'width:92px' },
        wahl(i ? 'Tiefpass Typ' : 'Hochpass Typ', p + x + '.typ', XO[D.amp]),
      ),
      E(
        'span',
        { style: 'width:92px' },
        Object.assign(
          num(i ? 'Tiefpass Hz' : 'Hochpass Hz', p + x + '.hz', [19, c ? 20000 : 20001, 1], 1),
          { style: 'width:100%' },
        ),
      ),
      'Hz',
    ),
  );
}
function eqtab(p) {
  const c = D.amp === 'CVR';
  const b = E('tbody');
  hol(zeig().kanaele[K], p + 'eq').forEach((x, n) => {
    const q = p + 'eq.' + n + '.';
    const ch = JSON.stringify(x) !== JSON.stringify(hol(O.kanaele[K], p + 'eq')[n]);
    b.append(
      E(
        'tr',
        {
          class: (x.an ? '' : 'aus') + (n === band ? ' wahl' : ''),
          onclick() {
            if (band !== n && x.an) {
              band = n;
              kurve();
            }
          },
        },
        E('td', { class: ch ? 'geaendert' : '' }, '' + (n + 1)),
        E(
          'td',
          {},
          E('input', {
            type: 'checkbox',
            checked: x.an,
            disabled: alt,
            'aria-label': 'Band ' + (n + 1) + ' an',
            onchange() {
              aendern(q + 'an', this.checked);
              band = this.checked ? n : -1;
              zeichne();
            },
          }),
        ),
        E('td', {}, wahl('Band ' + (n + 1) + ' Typ', q + 'typ', EQT[D.amp])),
        E('td', {}, num('Band ' + (n + 1) + ' Frequenz', q + 'hz', [20, 20000, 1], 1)),
        E(
          'td',
          {},
          num('Band ' + (n + 1) + ' Pegel', q + 'db', c ? [-40, 18, 0.1] : [-12, 12, 0.1], 1),
        ),
        E(
          'td',
          {},
          num('Band ' + (n + 1) + ' Güte', q + 'q', c ? [0, 29, 0.1] : [0.1, 25, 0.1], 2),
        ),
      ),
    );
  });
  return E(
    'div',
    { class: 'scroll' },
    E(
      'table',
      {},
      E(
        'thead',
        {},
        E(
          'tr',
          {},
          ...['', 'an', 'Typ', 'Hz', 'dB', c ? 'Q / S' : 'Q / dB/Okt'].map((t) => E('th', {}, t)),
        ),
      ),
      b,
    ),
  );
}
function karten() {
  eing = [];
  const m = $('#karten');
  const k = zeig().kanaele[K];
  const c = D.amp === 'CVR';
  const s = k.schutz;
  const ein = seite === 'e';
  const p = ein ? 'ein.' : '';
  m.replaceChildren();
  m.append(
    karte(
      'EQ' + (ein ? ' am Eingang' : ''),
      ein ? 'eingang' : 'eq',
      ...(c ? [haken('EQ eingeschaltet', p + 'aus', true)] : []),
      eqtab(p),
    ),
  );
  const box = E('div', {});
  m.append(box);
  box.style.cssText = 'display:grid;gap:12px;align-content:start';
  box.append(karte('Weichen' + (ein ? ' am Eingang' : ''), ein ? null : 'weichen', ...weichen(p)));
  const nm = E(
    'label',
    { class: 'feld' },
    'Name',
    E('input', {
      value: k.name,
      maxLength: c ? 15 : 16,
      disabled: alt,
      onchange() {
        aendern('name', this.value.trim());
        zeichne();
      },
    }),
  );
  box.append(
    karte(
      'Kanal ' + (c ? K + 1 : 'AB'[K]),
      'kanal',
      E(
        'div',
        { class: 'felder' },
        nm,
        ...(c
          ? [
              feld('Gain (Endstufe) dB', 'gain', [31, 49, 1], 1),
              feld('Trim dB', 'trim', [-80, 18, 0.5], 2),
              feld('Volume dB (Knopf vorn)', 'volume', [-80, 18, 0.5], 2),
            ]
          : [feld('Gain dB', 'gain', [-48, 12, 0.5], 2)]),
        dl('delay', c ? 20 : 2000),
      ),
      E(
        'div',
        { class: 'reihe', style: 'margin-top:10px' },
        haken('Polarität gedreht', 'invert'),
        dknopf(),
        E('button', { disabled: alt, onclick: boxAblegen }, 'Als Box ablegen …'),
        haken('Im Preset stumm', 'offen', true),
        ...(c ? [haken('Noise Gate', 'gate')] : []),
      ),
      E(
        'div',
        { class: 'klein', style: 'margin-top:8px' },
        'Gesamtverstärkung ' +
          fm(ges(zeig(), K), 1) +
          ' dB' +
          (speist(zeig(), K).length > 1 ? ', wenn auf beiden Eingängen dasselbe Signal liegt' : ''),
      ),
    ),
  );
  box.append(eingangskarte(c));
  const v = (x) => 10 ** (x / 20);
  box.append(
    karte(
      'Limiter',
      'limiter',
      E(
        'div',
        { class: 'felder' },
        ...(c
          ? [
              feld('Peak V (Spitze)', 'schutz.peak_v', [1, 204.1, 1], 1),
              feld('Peak Hold ms', 'schutz.peak_hold', [1, 2000, 1], 0),
              feld('Peak Decay ms', 'schutz.peak_decay', [2, 1000, 10], 0),
              feld('RMS V (eff)', 'schutz.rms_v', [1, 144.5, 0.5], 2),
              feld('RMS Attack ms', 'schutz.rms_attack', [1, 10000, 10], 0),
              feld('RMS Release ×Attack', 'schutz.rms_release', [2, 64, 1], 0),
            ]
          : [
              feld('Peak dBV', 'schutz.limit_dbv', [-60, 36.82, 0.1], 2),
              feld('Peak Release dB/s', 'schutz.limit_release', [10, 100, 1], 0),
              feld('Kompressor dBV', 'schutz.komp_dbv', [-60, 39.78, 0.1], 2),
              feld('Ratio', 'schutz.komp_ratio', [1.2, 25.1, 0.1], 1),
              feld('Attack ms', 'schutz.komp_attack', [0, 10000, 10], 0),
              feld('Hold ms', 'schutz.komp_hold', [0, 10000, 10], 0),
              feld('Release ms', 'schutz.komp_release', [0, 10000, 10], 0),
            ]),
      ),
      E(
        'div',
        { class: 'reihe', style: 'margin-top:10px' },
        E(
          'span',
          { class: 'klein' },
          c
            ? ''
            : 'Entspricht Peak ' +
                fm(v(s.limit_dbv) * Math.SQRT2, 1) +
                ' V, RMS ' +
                fm(v(s.komp_dbv), 1) +
                ' V',
        ),
        E('button', { disabled: alt, onclick: regel }, 'Nach Regel setzen …'),
      ),
    ),
  );
  if (ein && c) {
    box.append(karte('Eingangs-Delay', null, dl('ein.delay', 20)));
  }
  if (ein && !c) {
    box.append(
      karte(
        'Eingang',
        null,
        E(
          'div',
          { class: 'felder' },
          feld('Gain dB', 'ein.gain', [-48, 12, 0.5], 2),
          dl('ein.delay', 2000),
        ),
        haken('Eingang offen', 'ein.offen'),
      ),
    );
  }
}
function regel() {
  const k = D.kanaele[K];
  const c = D.amp === 'CVR';
  const w = E('input', { inputMode: 'decimal', value: '500' });
  const o = E('input', { inputMode: 'decimal', value: '8' });
  const f = E('input', { inputMode: 'decimal', value: fm(k.hp.an ? k.hp.hz : 30, 1) });
  const v = E('div', { class: 'klein', style: 'margin:10px 0' });
  const r = () => {
    const W = zahl(w.value);
    const R = zahl(o.value);
    const F = zahl(f.value);
    if (!(W > 0 && R > 0 && F >= 10)) {
      return null;
    }
    const u = Math.sqrt((W / 3) * R);
    const p = 2 * Math.sqrt(W * R);
    const x = F < 125 ? 16 : F < 500 ? 8 : F < 1000 ? 4 : 2;
    return {
      u,
      p,
      h: Math.max(1, Math.round(1000 / F)),
      d: Math.min(1000, Math.max(20, Math.round((1000 / F) * x))),
      a: Math.round(100000 / F),
    };
  };
  const z = () => {
    const x = r();
    v.textContent = x
      ? `RMS ${fm(x.u, 1)} V, Peak ${fm(x.p, 1)} V, Hold ${x.h} ms, Decay ${x.d} ms, RMS-Attack ${Math.min(c ? 2000 : 3000, x.a)} ms`
      : 'Bitte Zahlen eintragen';
  };
  [w, o, f].forEach((i) => (i.oninput = z));
  z();
  dialog(
    'Limiter nach Regel',
    E(
      'p',
      { class: 'klein' },
      'RMS = ein Drittel der RMS-Leistung, Peak = vierfache RMS-Leistung, Zeiten nach Powersoft TN009 und unterer Trennfrequenz. Bei Hochtönern und kleinen Mitteltönern die Werte bitte selbst prüfen.',
    ),
    E(
      'div',
      { class: 'felder' },
      E('label', { class: 'feld' }, 'RMS-Leistung der Box, W', w),
      E('label', { class: 'feld' }, 'Impedanz, Ω', o),
      E('label', { class: 'feld' }, 'Untere Frequenz, Hz', f),
    ),
    v,
    [
      'Übernehmen',
      () => {
        const x = r();
        if (!x) {
          return;
        }
        const s = c
          ? {
              peak_v: +Math.min(204, x.p).toFixed(1),
              peak_hold: x.h,
              peak_decay: x.d,
              rms_v: +x.u.toFixed(1),
              rms_attack: Math.min(2000, x.a),
              rms_release: 3,
            }
          : {
              limit_dbv: +Math.min(36.82, 20 * Math.log10(x.p / Math.SQRT2)).toFixed(2),
              limit_release: Math.min(100, Math.max(10, Math.round(16000 / x.d))),
              komp_dbv: +Math.min(39.78, 20 * Math.log10(x.u)).toFixed(2),
              komp_ratio: 25,
              komp_attack: Math.min(3000, x.a),
              komp_hold: Math.round(Math.min(3000, x.a) / 2),
              komp_release: Math.round(Math.min(3000, x.a) * 2.5),
              komp_gain: k.schutz.komp_gain,
            };
        aendern('schutz', s);
        $('#dialog').close();
        zeichne();
      },
    ],
  );
}
const werte = () => eing.forEach((f) => f());
function knoepfe() {
  $('#senden').disabled = !!live;
  $('#undo').disabled = !H.length;
  $('#redo').disabled = !Z.length;
  $('#ab').textContent = alt ? 'Neu zeigen' : 'Alt zeigen';
  $('#ab').setAttribute('aria-pressed', alt);
  $('#ab').classList.toggle('an', alt);
  $('#phase').classList.toggle('an', phase);
  $('#akustik').classList.toggle('an', akustik);
  $('#akustik').setAttribute('aria-pressed', akustik);
  $('#phase').setAttribute('aria-pressed', phase);
  $('#seite').classList.toggle('an', seite === 'e');
  $('#seite').setAttribute('aria-pressed', seite === 'e');
  const n = D && O ? unterschiede(O, D).length : 0;
  const h = $('#herkunft');
  h.hidden = !n && !alt;
  h.textContent = alt
    ? 'Stand beim Laden, nur Ansicht'
    : n === 1
      ? '1 Änderung'
      : n + ' Änderungen';
}
$('#herkunft').onclick = () => {
  const u = unterschiede(O, D);
  dialog(
    'Änderungen an „' + D.name + '“',
    E(
      'p',
      { class: 'klein' },
      live
        ? 'Seit dem Start von Live. Sie sind schon im Amp, aber auf keinem Presetplatz gespeichert.'
        : 'Seit dem Laden',
    ),
    E('ul', { class: 'diff' }, ...u.slice(0, 300).map((x) => E('li', {}, x))),
  );
};
function zeichne() {
  const fid = document.activeElement?.id;
  const c = D.amp === 'CVR';
  $('#amptyp').textContent = D.amp;
  $('#name').value = D.name;
  const t = $('#tabs');
  t.className = c ? '' : 'zwei';
  t.replaceChildren(
    ...zeig().kanaele.map((k, i) =>
      E(
        'button',
        {
          class: 'tab' + (i === K ? ' wahl' : ''),
          role: 'tab',
          'aria-selected': i === K,
          style: '--c:' + FARBE[i],
          onclick() {
            K = i;
            gruppieren();
            band = -1;
            zeichne();
          },
        },
        (c ? i + 1 : 'AB'[i]) + '  ' + (k.name || 'ohne Name'),
        E(
          'span',
          { class: 'klein' },
          (JSON.stringify(D.kanaele[i]) !== JSON.stringify(O.kanaele[i]) ? '  geändert' : '') +
            (k.offen ? '' : '  stumm'),
        ),
      ),
    ),
  );
  const g = $('#gemein');
  g.replaceChildren(
    E('span', { class: 'klein' }, 'Änderungen auch in:'),
    ...D.kanaele.map((k, i) =>
      i === K
        ? ''
        : E(
            'label',
            { class: 'reihe' },
            E('input', {
              type: 'checkbox',
              checked: gruppe.has(i),
              onchange() {
                this.checked ? gruppe.add(i) : gruppe.delete(i);
                zeichne();
              },
            }),
            (c ? 'Kanal ' + (i + 1) : 'Kanal ' + 'AB'[i]) + ' ' + k.name,
          ),
    ),
    E(
      'button',
      { class: 'rechts', onclick: umrechnen },
      'Für ' + (c ? 'IPD' : 'CVR') + ' umrechnen …',
    ),
  );
  gruppe.delete(K);
  kurve();
  karten();
  knoepfe();
  if (fid) {
    document.getElementById(fid)?.focus({ preventScroll: true });
  }
  if (live) {
    liveSchub();
  }
}
// ---------- Dialoge ----------
const optn = (o, w) =>
  o.map(([v, t]) => E('option', { value: v, selected: String(v) === String(w) }, t));
const zeile = (t, ...k) => E('label', { class: 'feld' }, t, ...k);
$('#akustik').onclick = () => {
  akustik = !akustik;
  seite = 'a';
  zeichne();
};
$('#stimmen').onclick = () => {
  const c = D.amp === 'CVR';
  const m = D.kanaele.map((k, i) => i).filter((i) => mzu(D.kanaele[i]));
  const wege = m.filter(
    (i, j) => m.findIndex((q) => D.kanaele[q].name === D.kanaele[i].name) === j,
  );
  if (wege.length < 2) {
    meld(
      'Dafür braucht das Preset Top und Sub, und beide Boxen müssen gemessen sein (Messungen, Verwalten).',
    );
    return;
  }
  const tief = [...wege].sort(
    (a, b) =>
      (D.kanaele[a].lp.an ? D.kanaele[a].lp.hz : 3e4) -
      (D.kanaele[b].lp.an ? D.kanaele[b].lp.hz : 3e4),
  );
  const o = wege.map((i) => [i, (c ? i + 1 : 'AB'[i]) + ' ' + D.kanaele[i].name]);
  const su = E('select', {}, ...optn(o, tief[0]));
  const to = E('select', {}, ...optn(o, tief[1]));
  const na = E('input', { inputMode: 'decimal', value: '0' });
  const an = E('input', { type: 'checkbox', checked: true });
  const aus = E('div');
  const alle = (i) =>
    D.kanaele.map((_, q) => q).filter((q) => D.kanaele[q].name === D.kanaele[i].name);
  const re = () => {
    aus.replaceChildren();
    try {
      const t = +to.value;
      const s = +su.value;
      if (t === s) {
        throw Error('Top und Sub müssen verschieden sein');
      }
      const ohne = [t, s].filter((i) => MS[mzu(D.kanaele[i])].zeitreferenz === false);
      if (ohne.length) {
        throw Error(
          'Ohne Zeitreferenz gemessen, daher kein Delay berechenbar: ' +
            ohne.map((i) => mzu(D.kanaele[i])).join(', '),
        );
      }
      const r = abstimmen(D.kanaele[t], D.kanaele[s], D.amp, zahl(na.value) || 0, an.checked);
      aus.append(
        E(
          'p',
          { class: 'klein' },
          'Übergang bei etwa ' +
            fm(r.mitte, 0) +
            ' Hz' +
            (an.checked ? ', Sub für die Rechnung um ' + fm(r.korr, 1) + ' dB angeglichen' : '') +
            '. Verlust = was gegenüber perfekter Addition fehlt.',
        ),
        E(
          'table',
          {},
          E(
            'thead',
            {},
            E(
              'tr',
              {},
              ...['Delay', 'Polarität Top zu Sub', 'Phasenfehler', 'Verlust', ''].map((x) =>
                E('th', {}, x),
              ),
            ),
          ),
          E(
            'tbody',
            {},
            ...r.erg.map((e) =>
              E(
                'tr',
                {},
                E('td', {}, (e.ms >= 0 ? 'Top ' : 'Sub ') + dt(Math.abs(e.ms))),
                E('td', {}, e.um ? 'gedreht' : 'gleich'),
                E('td', {}, fm(e.fehler, 0) + '°'),
                E('td', {}, fm(e.verlust, 1) + ' dB'),
                E(
                  'td',
                  {},
                  E(
                    'button',
                    {
                      onclick: () => {
                        merk();
                        for (const i of alle(t)) {
                          D.kanaele[i].delay = Math.max(0, e.ms);
                          D.kanaele[i].invert = D.kanaele[s].invert !== e.um;
                        }
                        for (const i of alle(s)) {
                          D.kanaele[i].delay = Math.max(0, -e.ms);
                        }
                        akustik = true;
                        $('#dialog').close();
                        zeichne();
                        meld('Delay und Polarität gesetzt', true);
                      },
                    },
                    'Übernehmen',
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      if (r.erg[1] && r.erg[0].guete - r.erg[1].guete < 0.02) {
        aus.append(
          E(
            'div',
            { class: 'warn' },
            'Die ersten beiden Lösungen sind fast gleich gut. Bitte mit einer Messung prüfen.',
          ),
        );
      }
      if (r.erg[0]?.fehler > 35) {
        aus.append(
          E(
            'div',
            { class: 'warn' },
            'Die Phasen laufen auseinander. Mit Delay allein lässt sich das nicht gut lösen.',
          ),
        );
      }
    } catch (x) {
      aus.append(E('div', { class: 'warn' }, x.message));
    }
  };
  for (const x of [su, to, na, an]) {
    x.onchange = re;
  }
  dialog(
    'Top und Sub abstimmen',
    E(
      'div',
      { class: 'felder' },
      zeile('Top', to),
      zeile('Sub', su),
      zeile('Top steht näher am Publikum, cm', na),
    ),
    E(
      'label',
      { class: 'wahlz' },
      an,
      E(
        'span',
        {},
        'Pegel am Übergang angleichen (nötig bei Nahfeldmessungen, nur für die Rechnung)',
      ),
    ),
    aus,
    E(
      'p',
      { class: 'klein' },
      'Gilt auch für alle Kanäle mit demselben Namen. Die Rechnung ersetzt nicht die Kontrolle vor Ort.',
    ),
  );
  re();
};
$('#messen').onclick = () => {
  const teile = [];
  const bo = E('input', { placeholder: 'z. B. B18', maxLength: 40 });
  const am = E(
    'select',
    {},
    ...optn(
      [
        ['', 'nur Audio-Interface oder andere Endstufe'],
        ['CVR', 'CVR'],
        ['IPD', 'IPD'],
      ],
      '',
    ),
  );
  const ab = E('input', { inputMode: 'decimal', value: '0' });
  const zr = E('input', { type: 'checkbox' });
  const li = E('div');
  const dat = E('input', { type: 'file', accept: '.txt', multiple: true });
  const no = E('input', { maxLength: 200, placeholder: 'z. B. Nahfeld, Lager' });
  const malen = () =>
    li.replaceChildren(
      ...teile.map((t, i) =>
        E(
          'div',
          { class: 'reihe', style: 'margin-top:6px' },
          E('span', { style: 'flex:1;min-width:140px' }, t.name),
          ...(teile.length > 1
            ? [
                E(
                  'label',
                  { class: 'klein' },
                  'Ø cm ',
                  E('input', {
                    style: 'width:74px',
                    inputMode: 'decimal',
                    value: t.durchmesser || '',
                    onchange() {
                      t.durchmesser = zahl(this.value);
                    },
                  }),
                ),
                E(
                  'label',
                  { class: 'klein' },
                  'Anzahl ',
                  E('input', {
                    style: 'width:60px',
                    inputMode: 'numeric',
                    value: t.anzahl,
                    onchange() {
                      t.anzahl = zahl(this.value);
                    },
                  }),
                ),
              ]
            : []),
          E(
            'button',
            {
              onclick: () => {
                teile.splice(i, 1);
                malen();
              },
            },
            'Weg',
          ),
        ),
      ),
    );
  dat.onchange = async () => {
    for (const f of dat.files) {
      teile.push({ name: f.name, text: await f.text(), anzahl: 1 });
    }
    dat.value = '';
    malen();
  };
  const da = Object.entries(MS).map(([n, m]) =>
    E(
      'div',
      { class: 'reihe', style: 'margin-top:5px' },
      E('b', {}, n),
      E(
        'span',
        { class: 'klein', style: 'flex:1' },
        m.zeit +
          (m.teile > 1 ? ', ' + m.teile + ' Teile' : '') +
          (m.zeitreferenz === false ? ', ohne Zeitreferenz' : '') +
          (m.notiz ? ', ' + m.notiz : ''),
      ),
      E(
        'button',
        {
          onclick: sicher(async (e) => {
            const q = e.currentTarget;
            if (!q.dataset.ja) {
              q.dataset.ja = 1;
              q.textContent = 'Wirklich?';
              return;
            }
            await post('/messung/loeschen', { box: n });
            await messungen();
            zeichne();
            $('#messen').click();
          }),
        },
        'Entfernen',
      ),
    ),
  );
  dialog(
    'Messungen',
    E(
      'p',
      { class: 'klein' },
      'Eine Messung je Box, ohne Preset (EQ und Weichen neutral). Heißt sie „B18“, gilt sie für B18_80, B18_100 und so weiter. In REW: File, Export, Export measurement as text, mit Phase und ohne Glättung.',
    ),
    ...da,
    E('h2', { style: 'margin:14px 0 8px' }, 'Neue Messung'),
    E(
      'div',
      { class: 'felder' },
      zeile('Box', bo),
      zeile('Gemessen über', am),
      zeile('Mikro vor der Boxenfront, cm', ab),
      zeile('Notiz', no),
    ),
    E(
      'div',
      { style: 'margin-top:10px' },
      dat,
      E(
        'p',
        { class: 'klein' },
        'Nahfeld bei Bassreflex: Membran und Öffnung getrennt messen und beide Dateien wählen. Der Durchmesser gewichtet die Teile (bei eckigen Öffnungen der Kreis mit gleicher Fläche).',
      ),
      li,
    ),
    E(
      'label',
      { class: 'wahlz' },
      zr,
      E(
        'span',
        {},
        'Mit Zeitreferenz gemessen (Loopback oder akustische Referenz). Ohne sie setzt REW den Nullpunkt selbst, dann ist kein Delay berechenbar.',
      ),
    ),
    [
      'Speichern',
      async () => {
        if (!bo.value.trim()) {
          throw Error('Bitte die Box eintragen');
        }
        if (!teile.length) {
          throw Error('Bitte eine REW-Datei wählen');
        }
        if (teile.length > 1 && teile.some((t) => !(t.durchmesser > 0 && t.anzahl > 0))) {
          throw Error('Bitte bei jedem Teil den Durchmesser eintragen');
        }
        const d = {
          box: bo.value,
          teile,
          amp: am.value,
          abstand_cm: zahl(ab.value) || 0,
          notiz: no.value,
          zeitreferenz: zr.checked,
        };
        let r = await post('/messung/speichern', d);
        if (r.vorhanden) {
          if (!zweimal('Messung „' + bo.value.trim() + '“ ersetzen')) {
            return;
          }
          r = await post('/messung/speichern', { ...d, ersetzen: true });
        }
        await messungen();
        akustik = true;
        zeichne();
        $('#dialog').close();
        meld('Messung ' + r.gespeichert + ' gespeichert', true);
      },
    ],
  );
};
// ---------- Preset aus Einzelboxen ----------
$('#bauen').onclick = () => {
  const bx = B.dateien
    .filter((d) => d.pfad.startsWith('Boxen/'))
    .map((d) => d.pfad.slice(6).replace(/\.json$/, ''));
  const ty = E(
    'select',
    {},
    ...optn(
      [
        ['CVR', 'CVR, 4 Kanäle'],
        ['IPD', 'IPD, 2 Kanäle'],
      ],
      D?.amp || 'CVR',
    ),
  );
  const fe = E('div');
  const hi = E('div');
  let zl = [];
  const sub = (n) => /^(B\d|LDsub|L4sub|TH|BX)/i.test(n);
  const frq = (n) => +(/_(\d+)/.exec(n) || [])[1] || 0;
  const ein = () => {
    const n = {};
    zl.forEach((z) => {
      const b = z.b.value;
      if (!b) {
        return;
      }
      n[b] = (n[b] || 0) + 1;
      if (!z.hand) {
        z.e.value = sub(b) && frq(b) < 100 ? '12' : String(((n[b] - 1) % 2) + 1);
      }
    });
  };
  const pruef = () => {
    const c = ty.value === 'CVR';
    const w = zl.map((z) => z.b.value).filter(Boolean);
    const t = [...new Set(w)];
    const h = [];
    const s = t.filter(sub);
    const o = t.filter((n) => !sub(n));
    if (s.length === 1 && o.length === 1) {
      const fs = frq(s[0]);
      const ft = frq(o[0]);
      if (fs && ft && fs !== ft) {
        h.push('Trennung passt nicht: Sub ' + fs + ' Hz, Top ' + ft + ' Hz');
      }
      const f = B.dateien.find(
        (d) =>
          d.pfad.startsWith('Kombis/') && d.pfad.includes(o[0].split('_')[0] + '_' + s[0] + '.'),
      );
      if (f) {
        h.push(
          E(
            'span',
            {},
            'Es gibt schon eine fertige Kombination mit Delay und Pegelverhältnis: ',
            E(
              'button',
              {
                onclick: sicher(async () => {
                  const wahl = zl.map((z) => z.b.value);
                  $('#dialog').close();
                  const l = await post('/bib/laden', { pfad: f.pfad });
                  if (c) {
                    return geladen(l, f.pfad);
                  }
                  const q = wahl.map((n) => l.preset.kanaele.findIndex((k) => k.name === n));
                  if (q.some((i) => i < 0)) {
                    throw Error('Diese Boxen finde ich in ' + f.pfad + ' nicht');
                  }
                  gewandelt(await wandle(l.preset, 'IPD', q));
                }),
              },
              f.pfad.slice(7) + (c ? ' öffnen' : ' für IPD umrechnen'),
            ),
          ),
        );
      } else {
        h.push(
          'Pegelverhältnis Top zu Sub kommt aus den Einzelpresets, bitte anhören. Delay und Polarität sind danach noch offen: „Top und Sub abstimmen“ oder vor Ort messen',
        );
      }
    }
    hi.replaceChildren(...h.map((x) => E('div', { class: 'warn' }, x)));
  };
  const bau = () => {
    const c = ty.value === 'CVR';
    zl = Array.from({ length: c ? 4 : 2 }, (_, i) => {
      const b = E(
        'select',
        { 'aria-label': 'Box Kanal ' + (i + 1) },
        ...optn([['', '(leer, stumm)'], ...bx.map((n) => [n, n])], ''),
      );
      const e = E(
        'select',
        { 'aria-label': 'Eingang Kanal ' + (i + 1) },
        ...optn(
          c
            ? [
                ['1', '1'],
                ['2', '2'],
                ['3', '3'],
                ['4', '4'],
                ['12', '1+2 summiert'],
                ['34', '3+4 summiert'],
              ]
            : [
                ['1', '1'],
                ['2', '2'],
                ['12', '1+2 summiert'],
              ],
          c ? (i % 2) + 1 : i + 1,
        ),
      );
      const z = { b, e };
      b.onchange = () => {
        ein();
        pruef();
      };
      e.onchange = () => (z.hand = true);
      return z;
    });
    fe.replaceChildren(
      ...zl.map((z, i) =>
        E(
          'div',
          { class: 'reihe', style: 'margin-top:7px' },
          E('b', { style: 'width:70px' }, 'Kanal ' + (c ? i + 1 : 'AB'[i])),
          E('span', { style: 'flex:2' }, z.b),
          E('span', { class: 'klein' }, 'Eingang'),
          z.e,
        ),
      ),
      E(
        'button',
        {
          style: 'margin-top:8px',
          onclick: () => {
            const h = zl.length / 2;
            for (let i = 0; i < h; i++) {
              zl[i + h].b.value = zl[i].b.value;
            }
            ein();
            pruef();
          },
        },
        c ? '3 und 4 wie 1 und 2' : 'B wie A',
      ),
    );
    pruef();
  };
  ty.onchange = bau;
  bau();
  dialog(
    'Preset aus Boxen zusammenstellen',
    zeile('Endstufe', ty),
    fe,
    hi,
    E(
      'p',
      { class: 'klein' },
      'Subs unter 100 Hz bekommen die Summe beider Eingänge, ab 100 Hz bleiben sie getrennt. Alles lässt sich danach ändern.',
    ),
    [
      'Zusammenstellen',
      async () => {
        if (!zl.some((z) => z.b.value)) {
          throw Error('Bitte mindestens eine Box wählen');
        }
        const amp = ty.value;
        const d = (await post('/neu', { amp })).preset;
        const h = [];
        for (const [i, z] of zl.entries()) {
          const k = d.kanaele[i];
          const n = z.b.value;
          if (n) {
            const r = await post('/bib/laden', { pfad: 'Boxen/' + n + '.json', fuer: amp });
            let x = r.daten;
            if (r.amp !== amp) {
              const w = await post('/wandeln', { kanal: x, von: r.amp, nach: amp });
              x = w.kanal;
              h.push(n + ' umgerechnet', ...w.hinweise);
            }
            for (const f of TEIL.kanal.concat('gain')) {
              if (f in x) {
                k[f] = kl(x[f]);
              }
            }
          } else {
            k.name = '';
          }
          k.offen = !!n;
          mixSetz(k, amp, n ? z.e.value : '', 0, 'a');
        }
        d.name = [...new Set(zl.map((z) => z.b.value).filter(Boolean))]
          .sort((a, b) => sub(a) - sub(b))
          .map((n, i, a) => (a.length > 1 && i < a.length - 1 ? n.split('_')[0] : n))
          .join('_')
          .slice(0, 28);
        neuDok(d);
        gesp = '';
        knoepfe();
        $('#dialog').close();
        meld(
          d.name + ' zusammengestellt' + (h.length ? '. ' + [...new Set(h)].join('. ') : ''),
          !h.length,
        );
      },
    ],
  );
};
// ---------- ganze Amps ----------
const geraet = (x) =>
  sicher(async () => {
    const b = balken();
    const t = 'Einstellungen ' + (x.name || x.amp + ' ' + x.ip);
    dialog(t, b.el);
    const tu = async (u, d) => {
      const kn = [...$('#dialog').querySelectorAll('button,input')];
      kn.forEach((q) => (q.disabled = true));
      b.el.hidden = false;
      try {
        await auftrag(u, { amp: x.amp, ip: x.ip, ...d }, (s) => b.z(s));
        zeig1(await auftrag('/amp/geraet', { amp: x.amp, ip: x.ip }, (s) => b.z(s)));
      } finally {
        kn.forEach((q) => (q.disabled = false));
        b.el.hidden = true;
      }
    };
    const zeig1 = (r) => {
      b.el.hidden = true;
      x.name = r.name;
      ampliste();
      const n = E('input', {
        value: r.name,
        maxLength: x.amp === 'CVR' ? 32 : 16,
        'aria-label': 'Gerätename',
        style: 'flex:1;min-width:140px',
      });
      const block = (h, ...k) =>
        E('div', { style: 'margin-top:16px' }, E('h2', { style: 'margin-bottom:6px' }, h), ...k);
      dialog(
        t,
        block(
          'Name',
          E(
            'div',
            { class: 'reihe' },
            n,
            E(
              'button',
              {
                onclick: sicher(async () => {
                  await tu('/amp/geraet', { name: n.value });
                  meld('Name gespeichert', true);
                }),
              },
              'Speichern',
            ),
          ),
        ),
        block(
          'Ein / Standby',
          E(
            'div',
            { class: 'reihe' },
            E(
              'span',
              { style: 'flex:1' },
              r.an ? 'Eingeschaltet' : 'Im Standby, das Netzwerk bleibt an',
            ),
            E(
              'button',
              { onclick: sicher(() => tu('/amp/strom', { an: !r.an })) },
              r.an ? 'In den Standby' : 'Einschalten',
            ),
          ),
          E(
            'p',
            { class: 'klein', style: 'margin:6px 0 0' },
            'Beim Ausschalten werden alle Ausgänge stumm. Nach dem Einschalten gilt wieder der Stand von vorher.' +
              (x.amp === 'IPD'
                ? ' Der IPD braucht dafür bis zu 15 Sekunden und knackt beim Einschalten zweimal hörbar.'
                : ''),
          ),
        ),
        block(
          'Bedienung am Gerät',
          r.sperre === null
            ? E(
                'p',
                { class: 'klein', style: 'margin:0' },
                'Den IPD bitte vorerst am Gerät selbst sperren.',
              )
            : E(
                'div',
                { class: 'reihe' },
                E('span', { style: 'flex:1' }, r.sperre ? 'Gesperrt' : 'Frei'),
                E(
                  'button',
                  { onclick: sicher(() => tu('/amp/geraet', { sperre: !r.sperre })) },
                  r.sperre ? 'Freigeben' : 'Sperren',
                ),
              ),
        ),
        b.el,
      );
    };
    try {
      zeig1(await auftrag('/amp/geraet', { amp: x.amp, ip: x.ip }, (s) => b.z(s)));
    } catch (e) {
      $('#dialog').close();
      throw e;
    }
  });
// ---------- Zugang: ein Technik-Passwort, sonst nichts ----------
const sperrbild = (an) => {
  $('#access-prompt').hidden = !an;
  for (const e of [$('header'), $('#wrap')]) {
    e.inert = an;
  }
  if (an) {
    if ($('#dialog').open) {
      $('#dialog').close();
    }
    $('#access-password').value = '';
    $('#access-password').focus();
  }
};
let gestartet = false;
const start = () => {
  bib();
  messungen();
  if (!gestartet) {
    gestartet = true;
    sicher(async () => {
      neuDok((await post('/neu', { amp: 'CVR' })).preset);
      if ((await (await fetch('/live')).json()).aktiv) {
        livAuf(await post('/live/doc'));
      }
    })();
  }
};
const zugang = sicher(async () => {
  const z = await (await fetch('/zugang')).json();
  $('#zugang').textContent = z.passwort ? 'Sperren' : 'Zugang …';
  $('#zugang').dataset.pw = z.passwort ? 1 : '';
  sperrbild(!z.frei);
  if (z.frei) {
    start();
  }
});
$('#access-form').onsubmit = async (e) => {
  e.preventDefault();
  $('#access-error').textContent = '';
  try {
    await post('/anmelden', { passwort: $('#access-password').value });
    await zugang();
  } catch (x) {
    $('#access-error').textContent = x.message;
    $('#access-password').select();
  }
};
const pwdialog = () => {
  const a = E('input', { type: 'password', autocomplete: 'new-password' });
  const c = E('input', { type: 'password', autocomplete: 'new-password' });
  const da = !!$('#zugang').dataset.pw;
  dialog(
    'Zugang',
    E(
      'p',
      { class: 'klein' },
      'Ein Passwort für alle Techniker. Damit ist alles erlaubt, ohne ist die Oberfläche gesperrt. Eine Anmeldung gilt 12 Stunden. Vergessen? Datei zugang.json im Programmordner löschen und neu starten.',
    ),
    E('div', { class: 'felder' }, zeile('Neues Passwort', a), zeile('Wiederholen', c)),
    E(
      'p',
      { class: 'klein' },
      'Bitte keines nehmen, das du anderswo benutzt: Im Netz wird es unverschlüsselt übertragen.',
    ),
    ...(da
      ? [
          [
            'Passwort entfernen',
            async () => {
              await post('/passwort', { neu: '' });
              $('#dialog').close();
              await zugang();
              meld('Passwort entfernt, alles ist offen', true);
            },
          ],
        ]
      : []),
    [
      'Setzen',
      async () => {
        if (!a.value) {
          throw Error('Bitte ein Passwort eintragen');
        }
        if (a.value !== c.value) {
          throw Error('Die Passwörter sind verschieden');
        }
        await post('/passwort', { neu: a.value });
        $('#dialog').close();
        await zugang();
        meld('Passwort gesetzt. „Sperren“ sperrt sofort.', true);
      },
    ],
  );
};
window.setupBereit = () => !!D && $('#access-prompt').hidden && !live?.busy;
window.setupAmp = (x) => {
  amps = amps.some((a) => a.ip === x.ip) ? amps : [...amps, x];
  ziel = x.ip;
  ampliste();
  if (live && live.ip === x.ip) {
    return;
  }
  x.amp === 'CVR'
    ? dialog(
        x.name || x.ip,
        E(
          'p',
          {},
          E('b', {}, 'Live: '),
          'EQ, Delay, Trim und Mute gehen sofort in den Amp. Gain, Weichen und Limiter sind gesperrt.',
        ),
        E(
          'p',
          { style: 'margin-top:8px' },
          E('b', {}, 'In Ruhe: '),
          'Du änderst eine Kopie und überträgst sie am Schluss.',
        ),
        [
          'Stand in Ruhe bearbeiten',
          async () => {
            $('#dialog').close();
            await holen(x)();
          },
        ],
        ['Live an der Anlage', () => liveLos(x)],
      )
    : holen(x)();
};
// Amps kommen aus der Uebersicht, Suchen ist nur noch fuer neue noetig
setInterval(async () => {
  if (document.hidden || !$('#access-prompt').hidden) {
    return;
  }
  try {
    const s = await (await fetch('/stand')).json();
    if (!s.amps) {
      return;
    }
    const n = s.amps
      .filter((a) => (a.alter_ms !== null && a.alter_ms < 5000) || a.leih)
      .map((a) => ({ amp: a.typ, ip: a.ip, name: a.name }));
    if (JSON.stringify(n) !== JSON.stringify(amps)) {
      amps = n;
      ampliste();
    }
  } catch {}
}, 2000);
$('#zugang').onclick = sicher(async () => {
  if (!$('#zugang').dataset.pw) {
    return pwdialog();
  }
  dialog(
    'Zugang',
    E(
      'p',
      { class: 'klein' },
      'Sperren meldet dieses Gerät ab. Der Stand im Editor bleibt stehen.',
    ),
    ['Passwort ändern …', async () => pwdialog()],
    [
      'Jetzt sperren',
      async () => {
        await post('/abmelden');
        await zugang();
      },
    ],
  );
});
const ampsichern = (x) => () => {
  const b = balken();
  dialog(
    x.amp + ' ' + x.ip + ' ganz sichern',
    E(
      'div',
      { class: 'warn' },
      'Der Amp lädt dafür jeden belegten Platz und kann dabei kurz offen sein. Bitte Lautsprecher abziehen oder Signal wegnehmen. Danach ist er stumm.',
    ),
    E(
      'p',
      { class: 'klein' },
      x.amp === 'IPD'
        ? 'Rund 13 Sekunden je Platz (gemessen: 42 Plätze in 9 Minuten).'
        : 'Rund 5 Sekunden je Platz (gemessen: 34 Plätze in 3 Minuten).',
    ),
    b.el,
    [
      'Sichern',
      async () => {
        const kn = [...$('#dialog').querySelectorAll('button')];
        kn.forEach((q) => (q.disabled = true));
        let r;
        try {
          r = await auftrag('/amp/sichern', { amp: x.amp, ip: x.ip }, (s) => b.z(s));
        } finally {
          kn.forEach((q) => (q.disabled = false));
        }
        await bib();
        if (!r.fehler.length) {
          $('#dialog').close();
          return meld(
            r.anzahl + ' Plätze gesichert, steht links in der Bibliothek. Der Amp ist stumm.',
            true,
          );
        }
        dialog(
          'Amp gesichert',
          E('p', {}, r.anzahl + ' Plätze in Ampsicherungen/' + r.datei),
          r.fehler.length
            ? E('div', { class: 'warn' }, 'Nicht gesichert: ' + r.fehler.join('; '))
            : null,
          E(
            'p',
            { class: 'klein' },
            'Die Datei steht links in der Bibliothek. Einzelne Presets lassen sich daraus öffnen oder zurückspielen. Der Amp ist stumm.',
          ),
        );
      },
    ],
  );
};
function ampdatei(a, name) {
  const pl = Object.entries(a.plaetze);
  const w = new Set();
  const pas = amps.filter((x) => x.amp === a.amp);
  const b = balken();
  const s = E(
    'select',
    {},
    ...pas.map((x) =>
      E(
        'option',
        { value: x.ip, selected: x.ip === a.ip },
        x.amp + ' ' + x.ip + ' ' + (x.name || ''),
      ),
    ),
  );
  const imBib = B.dateien.some((d) => d.pfad === name);
  dialog(
    'Ampsicherung ' + a.amp + ' ' + a.ip,
    E(
      'p',
      { class: 'klein' },
      'Vom ' +
        a.zeit +
        ', ' +
        pl.length +
        ' Presets. Auf den Namen klicken öffnet das Preset im Editor.',
    ),
    E(
      'div',
      { class: 'scroll', style: 'max-height:44vh;overflow:auto' },
      ...pl.map(([p, x]) =>
        E(
          'div',
          { class: 'reihe', style: 'margin-top:4px' },
          E('input', {
            type: 'checkbox',
            'aria-label': 'Platz ' + p + ' wählen',
            onchange() {
              this.checked ? w.add(p) : w.delete(p);
            },
          }),
          E(
            'button',
            {
              style: 'text-align:left;flex:1',
              onclick: () => {
                neuDok(kl(x));
                $('#dialog').close();
                meld('„' + x.name + '“ geöffnet', true);
              },
            },
            p + '  ' + x.name,
          ),
        ),
      ),
    ),
    pas.length
      ? zeile('Zurückspielen auf', s)
      : E('p', { class: 'klein' }, 'Zum Zurückspielen erst links nach Amps suchen.'),
    pas.length && imBib
      ? E(
          'div',
          { class: 'warn' },
          'Überschreibt die angekreuzten Plätze. Ihr jetziger Inhalt wird vorher gesichert. Bitte Lautsprecher abziehen.',
        )
      : null,
    b.el,
    ...(pas.length && imBib
      ? [
          [
            'Gewählte Plätze überschreiben',
            async () => {
              if (!w.size) {
                throw Error('Bitte Plätze ankreuzen');
              }
              const kn = [...$('#dialog').querySelectorAll('button')];
              kn.forEach((q) => (q.disabled = true));
              let r;
              try {
                r = await auftrag(
                  '/amp/zurueck',
                  { amp: a.amp, ip: s.value, pfad: name, plaetze: [...w].map(Number) },
                  (q) => b.z(q),
                );
              } finally {
                kn.forEach((q) => (q.disabled = false));
              }
              bib();
              if (!r.fehler.length) {
                $('#dialog').close();
                return meld(
                  r.gut.length + ' Plätze geschrieben und geprüft. Der Amp ist stumm.',
                  true,
                );
              }
              dialog(
                'Zurückgespielt',
                E('p', {}, r.gut.length + ' Plätze geschrieben und geprüft.'),
                r.fehler.length ? E('div', { class: 'warn' }, r.fehler.join('; ')) : null,
                E('p', { class: 'klein' }, 'Der Amp ist stumm.'),
              );
            },
          ],
        ]
      : []),
  );
}
const boxAblegen = () => {
  const k = D.kanaele[K];
  const ni = E('input', { value: k.name, maxLength: 60, style: 'width:100%' });
  dialog(
    'Box ablegen',
    E('label', { class: 'feld' }, 'Name (Box_Trennung)', ni),
    k.delay || k.invert
      ? E(
          'p',
          { class: 'klein' },
          'Delay und Polarität gehören zur Kombination und werden bei der Box nicht mitgespeichert.',
        )
      : null,
    [
      'Ablegen',
      async () => {
        const n = ni.value.trim();
        if (!n) {
          throw Error('Bitte einen Namen eintragen');
        }
        const d = { name: n, amp: D.amp, daten: { ...k, delay: 0, invert: false } };
        let r = await post('/bib/box', d);
        if (r.vorhanden) {
          if (
            !zweimal(
              r.fassungen.includes(D.amp)
                ? '„' + n + '“ ersetzen'
                : D.amp + '-Fassung zu „' + n + '“ ergänzen',
            )
          ) {
            return;
          }
          r = await post('/bib/box', { ...d, ersetzen: true });
        }
        await bib();
        $('#dialog').close();
        meld('Gespeichert: ' + r.gespeichert + (r.hinweis ? '. ' + r.hinweis : ''), true);
      },
    ],
  );
};
function dialog(t, ...k) {
  const d = $('#dialog');
  const kn = k.filter(Array.isArray);
  d.replaceChildren(
    E('h2', { style: 'font-size:18px;margin-bottom:10px' }, t),
    ...k.filter((x) => x != null && !Array.isArray(x)),
    E(
      'div',
      { class: 'reihe', style: 'margin-top:14px;justify-content:flex-end' },
      E('button', { onclick: () => d.close() }, 'Schließen'),
      ...kn.map(([n, f, x], i) =>
        E('button', { class: i === kn.length - 1 ? 'haupt' : '', onclick: sicher(f), ...x }, n),
      ),
    ),
  );
  if (!d.open) {
    d.showModal();
  }
  return d;
}
async function wandle(q0, n, q) {
  const d = (await post('/neu', { amp: n })).preset;
  const h = [];
  for (let i = 0; i < q.length; i++) {
    const k = q0.kanaele[q[i]];
    const r = await post('/wandeln', { kanal: k, von: q0.amp, nach: n });
    const m = mixWandeln(k, q0.amp, n);
    Object.assign(d.kanaele[i], r.kanal);
    d.kanaele[i].offen = k.offen;
    mixSetz(d.kanaele[i], n, m.w, m.db, m.q);
    h.push(...r.hinweise.concat(m.h || []).map((x) => (k.name || 'Kanal') + ': ' + x));
  }
  d.name = q0.name;
  return { d, h: [...new Set(h)] };
}
const gewandelt = (r) => {
  neuDok(r.d);
  gesp = '';
  knoepfe();
  r.h.length
    ? dialog('Umgerechnet', E('ul', { class: 'diff' }, ...r.h.map((x) => E('li', {}, x))))
    : ($('#dialog').close(), meld('Umgerechnet, alles ließ sich übernehmen', true));
};
async function umrechnen() {
  const n = D.amp === 'CVR' ? 'IPD' : 'CVR';
  const alt0 = D;
  const sel =
    n === 'IPD'
      ? [0, 1].map((z) => {
          const s = E('select', {});
          alt0.kanaele.forEach((k, i) =>
            s.append(E('option', { value: i, selected: i === z }, i + 1 + ' ' + k.name)),
          );
          return s;
        })
      : null;
  dialog(
    'Für ' + n + ' umrechnen',
    E(
      'p',
      { class: 'klein' },
      (n === 'IPD'
        ? 'Der IPD hat zwei Kanäle. Welche CVR-Kanäle sollen hinein?'
        : 'Aus zwei IPD-Kanälen werden vier: A, B, A, B.') +
        ' Die Eingangswahl kommt mit, Eingangs-EQ und Eingangs-Limiter nicht.',
    ),
    sel
      ? E(
          'div',
          { class: 'felder' },
          E('label', { class: 'feld' }, 'Kanal A', sel[0]),
          E('label', { class: 'feld' }, 'Kanal B', sel[1]),
        )
      : null,
    [
      'Umrechnen',
      async () => gewandelt(await wandle(alt0, n, sel ? sel.map((s) => +s.value) : [0, 1, 0, 1])),
    ],
  );
}
$('#speichern').onclick = () => {
  const c = D.amp === 'CVR';
  const n = E('input', { value: D.name, maxLength: 60, style: 'width:100%' });
  const a = E(
    'select',
    { style: 'width:100%' },
    ...(c
      ? [
          ['sd', '4-Kanal-Preset für die CVR-Software (.sd)'],
          ['sl', 'Nur Kanal ' + (K + 1) + ' als Einzelbox (.sl)'],
          ['eq8', 'Nur EQ und Weichen von Kanal ' + (K + 1) + ' (.eq8)'],
        ]
      : [['icpreset', 'IPD-Preset für IntelliDrive (.icpreset)']]
    )
      .concat([['json', 'Eigenes Format des Editors (.json)']])
      .map(([v, t]) => E('option', { value: v }, t)),
  );
  a.onchange = () => {
    if (a.value === 'sl' || a.value === 'eq8') {
      n.value = D.kanaele[K].name || D.name;
    } else {
      n.value = D.name;
    }
  };
  const d = () => ({ preset: D, art: a.value, kanal: K, name: n.value });
  const ok = () => {
    if (['sd', 'icpreset', 'json'].includes(a.value)) {
      gesp = JSON.stringify(D);
      knoepfe();
    }
    $('#dialog').close();
  };
  dialog(
    'Speichern',
    E('label', { class: 'feld' }, 'Name', n),
    E('label', { class: 'feld', style: 'margin-top:10px' }, 'Format', a),
    [
      'Herunterladen',
      async () => {
        const r = await post('/speichern', d());
        const b = Uint8Array.from(atob(r.daten), (x) => x.charCodeAt(0));
        const l = E('a', { href: URL.createObjectURL(new Blob([b])), download: r.name });
        l.click();
        setTimeout(() => URL.revokeObjectURL(l.href), 5000);
        ok();
      },
    ],
    [
      'In die Bibliothek',
      async () => {
        if (await ablegen(d())) {
          ok();
        }
      },
    ],
  );
};
function flach(x, p = '', o = {}) {
  if (x && typeof x === 'object') {
    for (const k in x) {
      flach(x[k], p ? p + ' ' + (Array.isArray(x) ? +k + 1 : k) : k, o);
    }
  } else {
    o[p] = x;
  }
  return o;
}
function unterschiede(a, b) {
  const r = [];
  const n = {
    hz: 'Hz',
    db: 'dB',
    an: 'an',
    q: 'Güte',
    eq: 'EQ',
    hp: 'Hochpass',
    lp: 'Tiefpass',
    schutz: 'Limiter',
    ein: 'Eingang',
    mix: 'Mixer',
    offen: 'offen',
    typ: 'Typ',
    aus: 'umgangen',
    name: 'Name',
    gain: 'Gain',
    trim: 'Trim',
    volume: 'Volume',
    delay: 'Delay',
    invert: 'gedreht',
    gate: 'Noise Gate',
  };
  const w = (x) =>
    x === true ? 'ja' : x === false ? 'nein' : typeof x === 'number' ? fm(x) : x || 'leer';
  a.kanaele.forEach((k, i) => {
    const x = flach(k);
    const y = flach(b.kanaele[i]);
    for (const f in y) {
      if (
        !(typeof x[f] === 'number'
          ? Math.abs(x[f] - y[f]) < (b.amp === 'IPD' && / q$/.test(f) ? 0.051 : 0.011)
          : x[f] === y[f])
      ) {
        r.push(
          'Kanal ' +
            (b.amp === 'CVR' ? i + 1 : 'AB'[i]) +
            ' ' +
            f
              .split(' ')
              .map((z) => n[z] || z.replace('_', ' '))
              .join(' ') +
            ': ' +
            (/delay$/.test(f) ? dt(x[f]) + ' → ' + dt(y[f]) : w(x[f]) + ' → ' + w(y[f])),
        );
      }
    }
  });
  if (b.amp === 'IPD') {
    b.kopplung.forEach((x, i) => {
      if (x !== a.kopplung[i]) {
        r.unshift(['Eingänge', 'Ausgänge'][i] + ' gekoppelt: ' + w(a.kopplung[i]) + ' → ' + w(x));
      }
    });
  }
  return r;
}
const balken = () => {
  const p = E('progress', { max: 1, value: 0 });
  const t = E('div', { class: 'klein' });
  return {
    el: E('div', { hidden: true, style: 'margin-top:12px' }, t, p),
    z(s) {
      this.el.hidden = false;
      p.value = s.anteil || 0;
      t.textContent = s.text || '';
    },
  };
};
$('#senden').onclick = sicher(async () => {
  await post('/pruefen', { preset: D });
  const pas = amps.filter((a) => a.amp === D.amp);
  if (!pas.length) {
    meld(
      amps.length
        ? 'Kein ' + D.amp + ' gefunden. Preset vorher umrechnen oder neu suchen.'
        : 'Bitte links erst nach Amps suchen.',
    );
    return;
  }
  const s = E(
    'select',
    { style: 'width:100%' },
    ...pas.map((a) =>
      E(
        'option',
        { value: a.ip, selected: a.ip === ziel },
        a.amp + ' ' + a.ip + ' ' + (a.name || ''),
      ),
    ),
  );
  const b = balken();
  const df = E('div');
  const pl = E('div', { hidden: true });
  const ps = E('select', { style: 'width:100%' });
  const pn = E('input', {
    maxLength: D.amp === 'CVR' ? 24 : 16,
    value: D.name.slice(0, D.amp === 'CVR' ? 24 : 16),
  });
  let mute = 'vorher';
  let namen = null;
  let sp = false;
  const rad = (n, v, t, f, c) =>
    E(
      'label',
      { class: 'wahlz' },
      E('input', { type: 'radio', name: n, checked: c, onchange: f }),
      E('span', {}, t),
    );
  const mu = E(
    'div',
    {},
    E('b', {}, 'Ausgänge danach'),
    rad('m', 'v', 'Mute wie vorher am Amp', () => (mute = 'vorher'), true),
    rad('m', 's', 'Stumm lassen', () => (mute = 'stumm')),
    rad('m', 'p', 'Wie im Preset', () => (mute = 'preset')),
  );
  const warn = E(
    'div',
    { class: 'warn' },
    'Während der Übertragung sind alle Ausgänge stumm. Der bisherige Stand des Amps wird vorher gesichert.',
  );
  const wo = E(
    'div',
    {},
    rad(
      'w',
      'j',
      'Nur übertragen (gilt, bis am Amp ein anderes Preset geladen wird)',
      () => {
        sp = false;
        knopf();
        pl.hidden = true;
        mu.hidden = false;
        warn.textContent =
          'Während der Übertragung sind alle Ausgänge stumm. Der bisherige Stand des Amps wird vorher gesichert.';
      },
      true,
    ),
    rad(
      'w',
      'p',
      'Auf einem Presetplatz im Amp speichern',
      sicher(async () => {
        sp = true;
        pl.hidden = false;
        mu.hidden = true;
        warn.textContent =
          'Beim Speichern lädt der Amp Presets und kann dabei kurz offen sein. Bitte Lautsprecher abziehen oder das Signal wegnehmen. Danach sind alle Ausgänge stumm.';
        namen = null;
        await nl();
      }),
    ),
  );
  const nl = async () => {
    ps.replaceChildren(E('option', {}, 'Lese Plätze …'));
    const r = await auftrag('/amp/namen', { amp: D.amp, ip: s.value }, (x) => b.z(x));
    namen = r.namen;
    b.el.hidden = true;
    ps.replaceChildren(
      ...namen.map((n, i) => E('option', { value: i + 1 }, i + 1 + '  ' + (n || '(leer)'))),
    );
    const f = namen.findIndex((n) => !n);
    if (f >= 0) {
      ps.value = f + 1;
    }
    knopf();
  };
  const knopf = () => {
    const q = $('#dialog').querySelector('button.haupt');
    const a = sp && namen ? namen[ps.value - 1] : '';
    if (q) {
      q.textContent = !sp
        ? 'Übertragen'
        : a
          ? 'Platz ' + ps.value + ' „' + a + '“ überschreiben'
          : 'Auf Platz ' + ps.value + ' speichern';
    }
  };
  ps.onchange = knopf;
  s.onchange = sicher(async () => {
    df.replaceChildren();
    if (sp) {
      await nl();
    }
  });
  pl.append(
    E(
      'div',
      { class: 'felder' },
      E('label', { class: 'feld' }, 'Platz', ps),
      E('label', { class: 'feld' }, 'Name im Amp', pn),
    ),
  );
  dialog(
    '„' + D.name + '“ in den Amp',
    E('label', { class: 'feld' }, 'Amp', s),
    wo,
    pl,
    mu,
    warn,
    df,
    b.el,
    [
      'Unterschiede zeigen',
      async () => {
        const r = await auftrag('/amp/lesen', { amp: D.amp, ip: s.value }, (x) => b.z(x));
        const u = unterschiede(r.preset, D);
        b.el.hidden = true;
        df.replaceChildren(
          E(
            'b',
            {},
            u.length
              ? u.length + ' Werte ändern sich (Amp → Preset)'
              : 'Im Amp steht schon genau dieses Preset',
          ),
          E('ul', { class: 'diff' }, ...u.slice(0, 300).map((x) => E('li', {}, x))),
        );
      },
    ],
    [
      'Übertragen',
      async () => {
        ziel = s.value;
        let r;
        const kn = [...$('#dialog').querySelectorAll('button,select,input')];
        let u = null;
        if (sp) {
          if (!namen) {
            throw Error('Die Plätze sind noch nicht gelesen');
          }
          const a = namen[ps.value - 1];
          if (a) {
            u = a;
          }
        }
        kn.forEach((x) => (x.disabled = true));
        try {
          r = await auftrag(
            sp ? '/amp/speichern' : '/amp/senden',
            {
              amp: D.amp,
              ip: s.value,
              preset: D,
              mute,
              ...(sp ? { platz: +ps.value, name: pn.value.trim(), ueberschreiben: u } : {}),
            },
            (x) => b.z(x),
          );
        } finally {
          kn.forEach((x) => (x.disabled = false));
          bib();
        }
        b.el.hidden = true;
        const kz = (x) =>
          r.offen
            .map((o, i) => (o === x ? (D.amp === 'CVR' ? i + 1 : 'AB'[i]) : ''))
            .filter(Boolean)
            .join(', ');
        if (!r.warnungen?.length) {
          $('#dialog').close();
          return meld(
            'Im Amp angekommen' +
              (sp ? ', Platz ' + r.platz + ' „' + r.name + '“' : '') +
              ', ' +
              r.geprueft +
              ' Werte geprüft. ' +
              (kz(true) ? 'Offen: ' + kz(true) : 'Alle Ausgänge stumm') +
              (kz(true) && kz(false) ? ', stumm: ' + kz(false) : ''),
            true,
          );
        }
        dialog(
          'Im Amp angekommen',
          E(
            'p',
            {},
            (sp ? 'Gespeichert auf Platz ' + r.platz + ' als „' + r.name + '“. ' : '') +
              r.geprueft +
              ' Werte zurückgelesen, alle richtig. ' +
              r.geschrieben +
              ' davon waren neu.',
          ),
          E(
            'p',
            { class: r.offen.some((x) => x) ? 'warn' : 'klein' },
            'Ausgänge: ' +
              r.offen
                .map((x, i) => (D.amp === 'CVR' ? i + 1 : 'AB'[i]) + ' ' + (x ? 'offen' : 'stumm'))
                .join(', '),
          ),
          r.sicherung
            ? E(
                'p',
                { class: 'klein' },
                'Vorheriger Stand: links unter „Automatische Sicherungen“.',
              )
            : null,
          r.warnungen?.length
            ? E('ul', { class: 'diff' }, ...r.warnungen.map((x) => E('li', {}, x)))
            : null,
        );
      },
    ],
  );
});
$('#neu').onclick = () => {
  dialog(
    'Neues Preset',
    E(
      'p',
      { class: 'klein' },
      'Alles neutral, Eingang 1 bis 4 bzw. A und B gerade durch. Die Limiter bitte vor dem Einsatz setzen.',
    ),
    [
      'IPD, 2 Kanäle',
      async () => {
        neuDok((await post('/neu', { amp: 'IPD' })).preset);
        $('#dialog').close();
      },
    ],
    [
      'CVR, 4 Kanäle',
      async () => {
        neuDok((await post('/neu', { amp: 'CVR' })).preset);
        $('#dialog').close();
      },
    ],
  );
};
// ---------- Bibliothek und Amps ----------
let B = { dateien: [], sicherungen: [] };
const bib = sicher(async () => {
  B = await (await fetch('/bib')).json();
  bibz();
});
window.bibNeu = () => bib();
function bibz() {
  const s = $('#quelle').value === 'sich';
  const w = $('#suche').value.toLowerCase().split(/\s+/).filter(Boolean);
  const u = $('#bib');
  u.replaceChildren();
  let o = null;
  for (const d of s ? B.sicherungen : B.dateien) {
    if (!w.every((x) => d.pfad.toLowerCase().includes(x))) {
      continue;
    }
    const i = d.pfad.lastIndexOf('/');
    const or = d.pfad.slice(0, Math.max(0, i));
    if (or !== o && or) {
      u.append(E('li', { class: 'o' }, or));
      o = or;
    }
    u.append(
      E(
        'li',
        {},
        E(
          'button',
          {
            title: d.zeit,
            onclick: sicher(async () =>
              geladen(
                await post('/bib/laden', { pfad: d.pfad, sicherung: s, fuer: D?.amp }),
                d.pfad,
              ),
            ),
          },
          or === 'Boxen' ? d.pfad.slice(i + 1).replace(/\.json$/, '') : d.pfad.slice(i + 1),
        ),
      ),
    );
  }
  if (!u.children.length) {
    u.append(E('li', { class: 'klein' }, s ? 'Noch keine Sicherungen' : 'Nichts gefunden'));
  }
}
$('#quelle').onchange = bibz;
$('#suche').oninput = bibz;
$('#oeffnen').onclick = () => $('#datei').click();
const lade = sicher(async (f) => {
  const b = new Uint8Array(await f.arrayBuffer());
  let s = '';
  for (let i = 0; i < b.length; i += 8192) {
    s += String.fromCharCode(...b.subarray(i, i + 8192));
  }
  await geladen(await post('/laden', { name: f.name, daten: btoa(s) }), f.name);
});
$('#datei').onchange = (e) => {
  if (e.target.files[0]) {
    lade(e.target.files[0]);
  }
  e.target.value = '';
};
document.ondragover = (e) => e.preventDefault();
document.ondrop = (e) => {
  e.preventDefault();
  if (e.dataTransfer.files[0]) {
    lade(e.dataTransfer.files[0]);
  }
};
let ampfehler = [];
const ampliste = () =>
  $('#amps').replaceChildren(
    ...ampfehler.map((x) => E('p', {}, x)),
    ...amps.map((x) =>
      E(
        'div',
        { style: 'margin-top:10px' },
        E(
          'button',
          {
            class: x.ip === ziel ? 'an' : '',
            style: 'width:100%;text-align:left',
            title: 'Aktuellen Stand dieses Amps im Editor zeigen',
            onclick: holen(x),
          },
          E('b', {}, x.name || x.amp),
          ' ',
          E(
            'span',
            { class: 'klein', style: x.ip === ziel ? 'color:inherit' : '' },
            x.amp + ' ' + x.ip,
          ),
        ),
        E(
          'div',
          { class: 'reihe', style: 'margin-top:5px' },
          x.amp === 'CVR' ? E('button', { class: 'haupt', onclick: liveStart(x) }, 'Live …') : null,
          E('button', { onclick: plaetze(x) }, 'Preset laden …'),
          E('button', { onclick: ampsichern(x) }, 'Ganz sichern …'),
          E('button', { onclick: geraet(x) }, 'Einstellungen …'),
        ),
      ),
    ),
  );
$('#asuche').onclick = sicher(async () => {
  const a = $('#amps');
  $('#asuche').disabled = true;
  a.textContent = 'Suche läuft …';
  try {
    const r = await auftrag('/amps', {});
    amps = r.amps.filter((x) => x.ip);
    ampfehler = r.amps.filter((x) => x.fehler).map((x) => x.fehler);
    ampliste();
    if (!amps.length) {
      a.append('Kein Amp gefunden. Gleiches Netz? Andere Amp-Programme geschlossen?');
    }
  } finally {
    $('#asuche').disabled = false;
  }
});
// ---------- Live (nur CVR): Dauerverbindung, Aenderungen gehen sofort in den Amp ----------
function livAuf(r) {
  live = { ip: r.ip, nr: r.nr, preset: r.preset, s: JSON.stringify(r.doc.kanaele) };
  neuDok(kl(r.doc), K, true);
  O = kl(r.anfang);
  gesp = JSON.stringify(O);
  vorher = !!r.vorher_geaendert;
  ziel = r.ip;
  akustik = false;
  $('#live').hidden = false;
  $('#livet').textContent =
    'Live: ' +
    (r.name || 'CVR ' + r.ip) +
    ' · Preset „' +
    D.name +
    '“' +
    (vorher ? ' (schon vor Live verändert)' : '');
  $('#lp').replaceChildren();
  zeichne();
  liveBlick();
}
const liveLos = async (x) => {
  const r = await post('/live/start', { ip: x.ip });
  $('#dialog').close();
  parken();
  livAuf(r);
  meld('Live: Änderungen gehen sofort in den Amp. Der Stand davor ist gesichert.', true);
};
const liveStart = (x) =>
  sicher(async () => {
    dialog(
      'Live an ' + x.ip,
      E(
        'p',
        {},
        'Der Editor zeigt den Stand im Amp. Änderungen an EQ, Delay, Trim und Mute gehen ohne Stummschalten sofort hinein.',
      ),
      E(
        'p',
        { class: 'klein' },
        'Gain, Weichen, Limiter und Eingangswahl sind dabei gesperrt. Wird es in einem Schritt mehr als 6 dB lauter, fragt das Programm nach. Der jetzige Stand wird vorher gesichert; auf einen Presetplatz wird nichts gespeichert.',
      ),
      ['Live starten', () => liveLos(x)],
    );
  });
async function liveNeu() {
  const r = await post('/live/doc');
  if (!live) {
    return;
  }
  live.nr = r.nr;
  live.s = JSON.stringify(r.doc.kanaele);
  if (r.preset !== live.preset) {
    livAuf(r);
    meld('Am Amp wurde ein anderes Preset geladen', true);
    return;
  }
  D.kanaele = kl(r.doc.kanaele);
  alt = false;
  zeichne();
}
const liveZiel = () => {
  const z = kl(zeig());
  z.kanaele.forEach((k, i) => (k.offen = D.kanaele[i].offen));
  return z;
}; // Alt/Neu laesst Mute in Ruhe
async function liveSchub() {
  if (live.busy) {
    live.noch = true;
    return;
  }
  live.busy = true;
  const L = live;
  try {
    do {
      L.noch = false;
      const z = liveZiel();
      const s = JSON.stringify(z.kanaele);
      if (s === L.s) {
        break;
      }
      const sd = (ja) => post('/live/setzen', { preset: z, nr: L.nr, ja });
      let r;
      try {
        r = await sd(false);
      } catch (e) {
        if (!e.message.startsWith('LAUTER|')) {
          throw e;
        }
        if (!confirm(e.message.slice(7) + '\n\nTrotzdem übernehmen?')) {
          throw Error('Nicht übernommen, ich zeige den Stand im Amp');
        }
        r = await sd(true);
      }
      L.nr = r.nr;
      L.s = s;
      if (seite === 'e' && D.kanaele[K].ein.aus) {
        meld('Eingangs-EQ ist umgangen und wirkt nicht: „EQ eingeschaltet“ anhaken');
      }
    } while (live === L && (L.noch || JSON.stringify(liveZiel().kanaele) !== L.s));
  } catch (e) {
    meld(e.message);
    if (live === L) {
      L.busy = true;
      try {
        await liveNeu();
      } catch {}
    }
  } finally {
    L.busy = false;
  }
}
function liveEnde() {
  live = null;
  $('#live').hidden = true;
  post('/live/ende').catch(() => {});
  knoepfe();
}
async function liveBlick() {
  const L = live;
  while (live === L) {
    try {
      const r = await (await fetch('/live')).json();
      if (live !== L) {
        return;
      }
      if (!r.aktiv) {
        live = null;
        $('#live').hidden = true;
        knoepfe();
        meld('Live wurde beendet. Der Amp behält seinen Stand.');
        return;
      }
      if (r.nr !== L.nr && !L.busy && !zieh) {
        L.busy = true;
        try {
          await liveNeu();
          if (live === L) {
            meld('Am Amp geändert, Anzeige übernommen', true);
          }
        } finally {
          L.busy = false;
        }
      }
      liveMess(r);
    } catch (e) {
      $('#livem').textContent = 'Keine Verbindung zum Programm';
    }
    await new Promise((q) => setTimeout(q, 300));
  }
}
function liveMess(r) {
  const m = r.mess;
  const p = $('#lp');
  $('#livem').textContent = r.fehler
    ? r.fehler
    : r.alter > 2
      ? 'Messwerte sind ' + Math.round(r.alter) + ' s alt'
      : m
        ? 'Netzteil ' + fm(m.netzteil_c, 0) + ' °C'
        : '';
  $('#livem').style.color = r.fehler || r.alter > 2 ? '#ff8a87' : '';
  if (!m) {
    return;
  }
  if (p.children.length !== 4) {
    p.replaceChildren(
      ...D.kanaele.map((_, i) =>
        E(
          'div',
          { class: 'lk', style: '--c:' + FARBE[i] },
          E('b', {}),
          E('div', { class: 'klein' }),
          E('div', { class: 'pg' }, E('i')),
          E('div', { class: 'klein' }),
          E('div', { class: 'pg' }, E('i')),
          E('div', { class: 'klein' }),
          E('button', {
            onclick() {
              if (alt) {
                meld('Erst „Neu zeigen“');
                return;
              }
              merk();
              D.kanaele[i].offen = !D.kanaele[i].offen;
              zeichne();
            },
          }),
        ),
      ),
    );
  }
  [...p.children].forEach((e, i) => {
    const k = { ...zeig().kanaele[i], offen: D.kanaele[i].offen };
    const c = e.children;
    const u = m.eingang_v[i] * 10 ** ((43 - k.gain) / 20);
    const x = 20 * Math.log10(Math.max(u, 1e-6) / 0.775);
    const a = m.ausgang_v[i];
    const l = Math.abs(m.begrenzung_db[i]);
    const ok = ['normal', '-'].includes(m.zustand[i]);
    c[0].textContent = i + 1 + ' ' + (k.name || '');
    c[1].textContent = 'Eingang ' + (i + 1) + ': ' + (x < -60 ? 'kein Signal' : fm(x, 0) + ' dBu');
    c[2].firstChild.style.width = Math.max(0, Math.min(100, ((x + 50) / 70) * 100)) + '%';
    c[3].textContent = 'Ausgang: ' + fm(a, 1) + ' V, ' + fm(m.ausgang_a[i], 1) + ' A';
    const g = Math.min(100, (a / k.schutz.rms_v) * 100);
    c[4].firstChild.style.width = g + '%';
    c[4].firstChild.style.background = l > 0.5 ? 'var(--ge)' : '';
    c[5].textContent =
      (l > 0.5 ? 'Limiter ' + fm(l, 1) + ' dB, ' : '') +
      fm(m.temperatur_c[i], 0) +
      ' °C' +
      (ok ? '' : ', ' + m.zustand[i]);
    c[5].style.color = l > 0.5 ? 'var(--ge)' : ok ? '' : '#ff8a87';
    c[6].textContent = k.offen ? 'Stumm schalten' : 'STUMM, öffnen';
    c[6].classList.toggle('stumm', !k.offen);
  });
}
$('#lend').onclick = () => {
  liveEnde();
  meld('Live beendet. Der Amp behält seinen jetzigen Stand.', true);
};
$('#lzur').onclick = () => {
  if (alt) {
    alt = false;
  }
  merk();
  const s = D.kanaele.map((k) => k.offen);
  D.kanaele = kl(O.kanaele);
  D.kanaele.forEach((k, i) => (k.offen = s[i]));
  zeichne();
};
const holen = (x) =>
  sicher(async () => {
    const b = balken();
    dialog('Lese ' + x.amp + ' ' + x.ip, b.el);
    const r = await auftrag('/amp/lesen', { amp: x.amp, ip: x.ip }, (s) => b.z(s)).finally(() =>
      $('#dialog').close(),
    );
    ziel = x.ip;
    neuDok(r.preset);
    ampliste();
    meld('Das läuft gerade in ' + (x.name || x.ip) + ': „' + r.preset.name + '“', true);
  });
const plaetze = (x) =>
  sicher(async () => {
    const b = balken();
    const T = 'Preset laden: ' + (x.name || x.amp + ' ' + x.ip);
    dialog(T, b.el);
    let r;
    let da = '';
    try {
      r = await auftrag('/amp/namen', { amp: x.amp, ip: x.ip }, (s) => b.z(s));
      da =
        (
          (await (await fetch('/stand')).json()).amps.find(
            (a) => a.typ === x.amp && a.ip === x.ip,
          ) || {}
        ).preset || '';
    } catch (e) {
      dialog(T, E('div', { class: 'warn' }, 'Die Presets ließen sich nicht lesen: ' + e.message), [
        'Noch einmal',
        plaetze(x),
      ]);
      return;
    }
    let wp = null;
    const kurz = da.replace(/^\(M\)/, '').replace(/^#\d\d\./, '');
    dialog(
      T,
      da
        ? E(
            'p',
            {},
            'Jetzt geladen: ',
            E('b', {}, kurz),
            da.startsWith('(M)') ? ' (seitdem verändert)' : '',
          )
        : null,
      E(
        'div',
        { class: 'warn' },
        'Der Amp schaltet auf das gewählte Preset um. Dabei kann er kurz offen sein: bitte Lautsprecher abziehen oder das Signal wegnehmen. Danach ist er stumm. Was im Amp verändert und nicht gespeichert ist, geht verloren.',
      ),
      b.el,
      r.namen.some(Boolean)
        ? E(
            'div',
            { class: 'felder' },
            ...r.namen.map((n, i) =>
              n
                ? E(
                    'button',
                    {
                      class: n === kurz ? 'an' : '',
                      style: 'text-align:left;overflow-wrap:anywhere;min-width:0',
                      onclick() {
                        wp = [i, n];
                        for (const b of this.parentNode.children) {
                          b.classList.toggle('haupt', b === this);
                        }
                        const k = $('#ladp');
                        k.disabled = false;
                        k.textContent = '„' + n + '“ laden';
                      },
                    },
                    i + 1 + '  ' + n,
                  )
                : null,
            ),
          )
        : E('p', {}, 'In diesem Amp ist kein Preset gespeichert.'),
      ...(r.namen.some(Boolean)
        ? [
            [
              'Preset auswählen',
              async () => {
                const [i, n] = wp;
                const q = await auftrag('/amp/platz', { amp: x.amp, ip: x.ip, platz: i + 1 }, (s) =>
                  b.z(s),
                );
                $('#dialog').close();
                ziel = x.ip;
                q.preset.name = n;
                neuDok(q.preset);
                ampliste();
                meld('„' + n + '“ geladen, der Amp ist stumm', true);
              },
              { id: 'ladp', disabled: true },
            ],
          ]
        : []),
    );
    b.el.hidden = true;
  });
$('#park').onclick = () => {
  const x = geparkt;
  geparkt = null;
  neuDok(x.d);
  gesp = '';
  parkt();
  knoepfe();
};
$('#undo').onclick = () => {
  if (H.length && !alt) {
    Z.push(JSON.stringify(D));
    D = JSON.parse(H.pop());
    zeichne();
  }
};
$('#redo').onclick = () => {
  if (Z.length && !alt) {
    H.push(JSON.stringify(D));
    D = JSON.parse(Z.pop());
    zeichne();
  }
};
$('#ab').onclick = () => {
  alt = !alt;
  zeichne();
};
$('#phase').onclick = () => {
  phase = !phase;
  zeichne();
};
$('#seite').onclick = () => {
  seite = seite === 'a' ? 'e' : 'a';
  band = -1;
  zeichne();
};
$('#name').onchange = (e) => {
  merk();
  D.name = e.target.value.trim() || 'Preset';
  zeichne();
};
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && !$('#dialog').open && !/^(INPUT)$/.test(e.target.tagName)) {
    if (e.key === 'z') {
      e.preventDefault();
      $(e.shiftKey ? '#redo' : '#undo').click();
    }
    if (e.key === 'y') {
      e.preventDefault();
      $('#redo').click();
    }
  }
});
window.onbeforeunload = (e) => {
  if (offen()) {
    e.preventDefault();
  }
};
zugang();
