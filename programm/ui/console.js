// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
'use strict';
// Set by the public demo page (web/), empty in the real program.
const SITE = window.AMP_SITE || {};

const $ = (s) => document.querySelector(s);
const E = (t, c, x) => {
  const e = document.createElement(t);
  if (c) {
    e.className = c;
  }
  if (x !== undefined) {
    e.textContent = x;
  }
  return e;
};
const txt = (e, t) => {
  if (e.textContent !== t) {
    e.textContent = t;
  }
};
const kls = (e, c) => {
  if (e.className !== c) {
    e.className = c;
  }
};
const B = (t, f, c) => {
  const b = E('button', c || '', t);
  b.onclick = f;
  return b;
};
const merke = (k, v) => {
  try {
    localStorage.setItem(k, v);
  } catch {}
};
const hole = (k) => {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
};
const FINGER = matchMedia('(pointer:coarse)').matches;
const HANDY = matchMedia('(max-width:820px)');
let mt;
let S = null;
let frei = !FINGER && hole('frei') === '1';
let watt = hole('einheit') !== 'V';
let OHM = {};
const zieh = {};
let weg = 0;
let tot = false;
try {
  OHM = JSON.parse(hole('ohm') || '{}');
} catch {}
function meld(t, gut, ms) {
  clearTimeout(mt);
  $('#meld').textContent = t;
  $('#meld').hidden = !t;
  $('#meld').classList.toggle('gut', !!gut);
  if (t) {
    mt = setTimeout(() => ($('#meld').hidden = true), ms || (gut ? 3500 : 9000));
  }
}
async function post(u, d = {}) {
  try {
    const r = await fetch(u, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Amp': '1' },
      body: JSON.stringify(d),
    });
    const j = await r.json();
    if (r.status === 401) {
      zugang();
    }
    if (j.fehler) {
      meld(j.fehler);
      return null;
    }
    return j;
  } catch {
    meld('Das Programm antwortet nicht');
    return null;
  }
}
async function auftrag(u, d) {
  const r = await post(u, d);
  if (!r) {
    return null;
  }
  for (;;) {
    await new Promise((q) => setTimeout(q, 250));
    const s = await (await fetch('/auftrag')).json();
    if (s.nr !== r.nr) {
      return null;
    }
    if (s.fertig) {
      if (s.fehler) {
        meld(s.fehler);
        return null;
      }
      return s.ergebnis;
    }
    meld(s.text + ' …', true);
  }
}
function drossel(f) {
  let t = 0;
  let w;
  let l = 0;
  return (...a) => {
    w = a;
    if (t) {
      return;
    }
    t = setTimeout(
      () => {
        t = 0;
        l = performance.now();
        f(...w);
      },
      Math.max(0, 50 - (performance.now() - l)),
    );
  };
}
const jung = (k) => performance.now() - (zieh[k] ?? -1e9) < 900;
const n1 = (x) => x.toFixed(1).replace('.', ',').replace('-', '−');
const db = (x) => (x > 0 ? '+' : '') + n1(x) + ' dB';
const ohm = (n) => OHM[n || '?'] || 8;
const wt = (p) =>
  p < 1 ? 'unter 1 W' : (p < 100 ? Math.round(p) : Math.round(p / 10) * 10) + ' W';
const nm = (a) => a.name || a.ip;
const L20 = (x) => (x > 0 ? 20 * Math.log10(x) : -99);
function dialog(t, ...k) {
  const d = $('#dlg');
  const kn = k.filter(Array.isArray);
  const r = E('div', 'row');
  r.style.justifyContent = 'flex-end';
  r.append(
    B('Abbrechen', () => d.close()),
    ...kn.map(([n, f, c]) =>
      B(
        n,
        async () => {
          if ((await f()) !== false) {
            d.close();
          }
        },
        c,
      ),
    ),
  );
  d.replaceChildren(E('h2', '', t), ...k.filter((x) => !Array.isArray(x)), r);
  if (!d.open) {
    d.showModal();
  }
}
// Schieber: nur am Griff ziehbar. Tippen und Wischen daneben tut nichts, am Handy halbe Geschwindigkeit.
function zugAn(i, z) {
  const w = E('div', 'zug');
  w.append(i);
  let d = null;
  w.onpointerdown = (e) => {
    if (i.disabled || e.button) {
      return;
    }
    const r = i.getBoundingClientRect();
    const lo = +i.min;
    const hi = +i.max;
    const x = r.left + 11 + ((i.value - lo) / (hi - lo)) * (r.width - 22);
    const fi = e.pointerType !== 'mouse';
    if (Math.abs(e.clientX - x) > (fi ? 26 : 14)) {
      return;
    }
    d = {
      x: e.clientX,
      y: e.clientY,
      v: +i.value,
      f: ((hi - lo) / (r.width - 22)) * (fi ? 0.5 : 1),
      los: !fi,
      fi,
    };
  };
  w.onpointermove = (e) => {
    if (!d) {
      return;
    }
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.los) {
      if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) {
        d = null;
        return;
      }
      if (Math.abs(dx) < 12) {
        return;
      }
      d.los = true;
      d.x = e.clientX;
    }
    if (!w.hasPointerCapture(e.pointerId)) {
      w.setPointerCapture(e.pointerId);
    }
    const st = +i.step;
    const v = Math.max(
      +i.min,
      Math.min(+i.max, Math.round((d.v + (e.clientX - d.x) * d.f) / st) * st),
    );
    if (v !== +i.value) {
      z(v);
    }
  };
  w.onpointerup = w.onpointercancel = () => (d = null);
  return w;
}
// Regler mit Minus und Plus
function regler(key, name, lo, hi, st, f) {
  const w = E('div', 'fd');
  const i = E('input');
  Object.assign(i, { type: 'range', min: lo, max: hi, step: st });
  i.setAttribute('aria-label', name);
  const s = drossel(f);
  const z = (v) => {
    i.value = v;
    zieh[key] = performance.now();
    w.zeig?.(+i.value);
    s(+i.value);
  };
  i.oninput = () => z(i.value);
  const zg = zugAn(i, z);
  w.i = i;
  const m = B('−', () => z(+i.value - st));
  const p = B('+', () => z(+i.value + st));
  m.setAttribute('aria-label', name + ' niedriger');
  p.setAttribute('aria-label', name + ' höher');
  w.append(m, zg, p);
  w.setze = (v) => {
    if (!jung(key)) {
      i.value = v;
      w.zeig?.(v);
    }
  };
  w.aus = (x) => {
    for (const e of [m, i, p]) {
      e.disabled = x;
    }
    zg.classList.toggle('aus', x);
  };
  return w;
}
function balken(c) {
  const b = E('div', 'm ' + (c || ''));
  const i = E('i');
  const p = E('b');
  const l = E('u');
  const d = E('s');
  b.append(i, p, l, d);
  l.hidden = d.hidden = true;
  let sp = 0;
  let st = 0;
  b.z = (a, li, da) => {
    a = Math.max(0, Math.min(1, a || 0));
    i.style.clipPath = `inset(0 ${100 - a * 100}% 0 0)`;
    const n = performance.now();
    if (a >= sp || n - st > 1500) {
      sp = a;
      st = n;
    }
    p.style.left = `calc(${sp * 100}% - 2px)`;
    p.style.opacity = sp > 0.005 ? 1 : 0;
    l.hidden = li == null;
    if (li != null) {
      l.style.left = `calc(${Math.min(1, li) * 100}% - 2px)`;
    }
    d.hidden = !(da > 0);
    if (da > 0) {
      d.style.left = `calc(${Math.min(1, da) * 100}% - 4px)`;
    }
  };
  return b;
}
// Zahlen: Hoechstwert der letzten 1 bis 3 s, damit man sie lesen kann. Balken in Echtzeit.
const HZ = {};
const halte = (k, v, ms) => {
  const n = performance.now();
  const h = HZ[k] || (HZ[k] = []);
  while (h.length && h[h.length - 1].v <= v) {
    h.pop();
  }
  h.push({ v, t: n });
  while (n - h[0].t > ms) {
    h.shift();
  }
  return h[0].v;
};
const da = (a) => a.alter_ms !== null && a.alter_ms < 1500;
const volt = (M, q) => ((M.ein || [])[q] || 0) * 10 ** ((43 - ((M.amp_gain || [])[q] ?? 37)) / 20);
// Ein Ausgang, fertig gerechnet fuer jede Ansicht. Einmal je Abfrage.
function rechne(a) {
  const M = a.mess;
  const ok = da(a) && !a.leih;
  a.heiss = Math.max(0, ...(M.temp || []).filter((x) => x < 200));
  a.K = [];
  for (let k = 0; k < a.kanaele; k++) {
    const q = a.id + '/' + k;
    const stumm = a.ist['mute/' + k] === 1;
    const aus = !ok || stumm || a.standby;
    const x = {
      q,
      k,
      stumm,
      aus,
      warte: !!a.warten['mute/' + k],
      sub: (a.sub || [])[k],
      be: 0,
      ba: 0,
      li: null,
      da: 0,
      e: '–',
      ein: [],
      W: '–',
      D: '–',
      R: '–',
      knapp: false,
      ueber: false,
    };
    const r = halte(q + 'r', aus ? 0 : Math.abs((M.red || [])[k] || 0), 1000);
    x.red = r;
    x.lim = r >= 0.3 && !aus;
    if (a.typ === 'IPD') {
      x.name = 'Ausgang ' + 'AB'[k];
      const e = ok ? ((M.ein || [])[k] ?? -100) : -100;
      const o = aus ? -100 : ((M.aus || [])[k] ?? -100);
      const eh = halte(q + 'e', e, 1000);
      const oh = halte(q + 'a', o, 1000);
      x.be = (e + 60) / 84;
      x.e = eh > -100 ? eh + ' dB' : '–';
      x.eT = 'Eingang';
      x.ba = aus ? 0 : (o + 48) / 68;
      x.W = oh > -100 ? oh + ' dB' : '–';
      x.t = aus ? '' : x.W;
    } else {
      x.name = (M.kanalname || [])[k] || 'Kanal ' + (k + 1);
      const w = (M.weg || [])[k] || { q: [] };
      const O = ohm(x.name);
      const P = (u) => (watt ? wt((u * u) / O) : n1(u) + ' V');
      const L = (M.limit || [])[k];
      const PK = (M.peak || [])[k];
      // Mehrere Eingaenge: Leistungssumme nach dem Mixer
      x.ein = w.q.map(([i, , m]) => {
        const v = ok ? volt(M, i) : 0;
        const d = v > 0.0008 ? L20(v / 0.775) : -99;
        return { i, m, d, clip: ok && (M.clip || [])[i] === 'Clip' };
      });
      const v = Math.sqrt(
        x.ein.reduce(
          (p, z) => p + (z.d > -99 ? 10 ** ((z.d + (x.ein.length > 1 ? z.m : 0)) / 10) : 0),
          0,
        ),
      );
      const d = v > 0 ? L20(v) : -99;
      const dh = halte(q + 'e', d, 1000);
      x.eT = w.q.length ? 'Eingang ' + w.q.map((z) => z[0] + 1).join('+') : 'kein Eingang';
      x.be = d > -60 ? (d + 60) / 84 : 0;
      x.e = dh > -60 ? Math.round(dh) + ' dBu' : '–';
      x.clip = x.ein.some((z) => z.clip);
      const u = aus ? 0 : (M.aus || [])[k] || 0;
      const D = aus ? 0 : (M.dauer || [])[k] || 0;
      const sp = halte(q + 's', u, 3000);
      const s30 = halte(q + 'S', u, 30000);
      const oben = PK ? L20(PK / Math.SQRT2) : L ? L20(L) + 8 : 0;
      const sk = (y) => 1 + (y - oben) / 60;
      const h = HZ[q + 'h'] || (HZ[q + 'h'] = { v: -99, t: 0 });
      const n = performance.now();
      h.v = Math.max(L20(u), h.v - 60 * Math.min(1, (n - h.t) / 1000));
      h.t = n;
      x.ba = !aus && h.v > -6 ? sk(h.v) : 0;
      x.li = L && !aus ? sk(L20(L)) : null;
      x.da = D > 0.5 ? sk(L20(D)) : 0;
      if (!aus) {
        x.W = s30 > 0.5 ? P(s30) : v > 0.001 ? (watt ? 'unter 1 W' : 'unter 2 V') : '–';
        x.D = D > 0.5 ? P(D) : '–';
        if (L) {
          const f = Math.min(D > 0 ? L20(L) - L20(D) : 99, oben - L20(sp));
          x.frei = Math.max(0, f);
          x.ueber = D > L;
          x.R = sp > 0.5 ? (x.frei > 30 ? '> 30' : Math.round(x.frei)) + ' dB' : '–';
          x.knapp = x.frei < 3;
        }
      }
      x.t = aus
        ? ''
        : x.W === '–'
          ? 'kein Signal'
          : (x.D !== '–' ? 'Ø ' + x.D + ' · ' : '') + 'Spitze ' + x.W;
    }
    x.zust = !ok
      ? ''
      : a.standby
        ? 'Standby'
        : stumm
          ? 'stumm'
          : x.lim
            ? 'Limiter −' + n1(r) + ' dB'
            : x.ueber
              ? 'Dauerleistung über dem RMS-Limiter'
              : x.t;
    x.zk = x.lim ? 'lim' : x.ueber ? 'wt' : '';
    a.K.push(x);
  }
  // Meldungen, das Wichtigste zuerst
  const N = [];
  const W = [];
  if (a.leih) {
    W.push('Setup arbeitet gerade mit diesem Amp');
  } else if (!ok) {
    N.push(
      a.fehler && a.fehler !== 'verbinde ...'
        ? a.fehler
        : a.alter_ms === null
          ? 'noch keine Verbindung'
          : 'keine Daten',
    );
  }
  if (ok) {
    if (M.schutz) {
      N.push('Schutzschaltung aktiv');
    }
    if ((a.wieder_offen || []).length) {
      N.push(
        'Preset gewechselt: Ausgang ' +
          a.wieder_offen.join(', ') +
          ' war stumm und ist jetzt offen',
      );
    }
    const c = [...new Set(a.K.flatMap((x) => x.ein.filter((z) => z.clip).map((z) => z.i + 1)))];
    if (halte(a.id + 'c', c.length, 2000)) {
      N.push('Eingang ' + (c.join(', ') || '') + ' übersteuert');
    }
    if (a.fehler) {
      W.push(a.fehler);
    }
    if (a.vorb !== null) {
      W.push('Standby in ' + a.vorb + ' s');
    }
    if (a.offen_s && !a.dicht) {
      N.push(
        'Frisch eingeschaltet: Ausgang kann trotz Mute noch ' +
          a.offen_s +
          ' s offen sein, kein Signal anlegen',
      );
    }
    if (a.eq_neu) {
      W.push('Anderes Preset, der Gruppen-EQ fehlt hier');
    }
    if (a.eq_fremd) {
      W.push('Eingangs-EQ weicht vom Gruppen-EQ ab');
    }
    if (
      a.eq_aus &&
      Object.values(S.regie.gruppen).some(
        (g) =>
          g.ein && g[g.seite].some((b) => b.db) && g.kanaele.some((c) => c.startsWith(a.id + '/')),
      )
    ) {
      W.push(a.eq_aus);
    }
    if (a.fremd) {
      W.push(a.fremd);
    }
    W.push(...a.hinweis);
    for (const [p, t] of Object.entries(a.warten)) {
      if (!t.startsWith('wird gesendet')) {
        W.push(
          p
            .replace('gain/', 'Pegel Kanal ')
            .replace('mute/', 'Mute Kanal ')
            .replace(/\d+$/, (z) => +z + 1) +
            ': ' +
            t,
        );
      }
    }
  }
  a.not = N;
  a.warn = W;
  a.ok = ok;
  a.preset = String(a.preset)
    .replace(/^\(M\)/, '')
    .replace(/^#\d+\./, '')
    .replace(/^PC Recall$/, 'vom PC geladen');
}
const schalte = (a, k) =>
  post('/setzen', {
    amp: a.id,
    p: 'mute/' + k,
    wert: S.amps.find((x) => x.id === a.id)?.ist['mute/' + k] === 1 ? 0 : 1,
  });
const muteT = (b, an, w, t = 'Mute') => {
  b.classList.toggle('an', an);
  txt(b, w ? '…' : an ? 'Stumm' : t);
  b.setAttribute('aria-pressed', an);
};
// ---------- Uebersicht ----------
let KA = {};
let KG = {};
function ampKarte(a) {
  const c = E('div', 'amp');
  const h = E('header');
  const p = E('span', 'p');
  const n = E('a');
  const s = E('span', 's');
  const t = E('span', 's');
  const m = E('div', 's');
  n.href = '#amp/' + a.id;
  s.style.cssText = 'flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis';
  m.style.cssText = 'padding:7px 14px';
  h.append(p, n, s, t);
  const w = B('Entfernen', () =>
    dialog(
      '„' + nm(a) + '“ entfernen?',
      E(
        'p',
        's',
        'Er verschwindet aus der Übersicht und aus den Gruppen. Taucht er wieder auf, findet ihn das Programm neu.',
      ),
      ['Entfernen', () => post('/anlage/weg', { amp: a.id }), 'pri'],
    ),
  );
  w.style.cssText = 'min-height:34px;font-size:13px';
  h.append(w);
  const an = B('Einschalten', () => strom(a.id), 'pri');
  an.style.cssText = w.style.cssText;
  an.hidden = true;
  h.append(an);
  c.append(h, m);
  const z = [];
  const os = E('div', 'os');
  c.append(os);
  for (let k = 0; k < a.kanaele; k++) {
    const o = E('div', 'o');
    const l = E('div');
    const n = E('div', 'n');
    const t2 = E('div', 't2');
    const r = E('div');
    const ba = balken();
    const be = balken('e');
    const mu = B('Mute', () => schalte(a, k), 'mute');
    l.append(n, t2);
    r.append(ba, be);
    o.append(l, r, mu);
    os.append(o);
    z.push({ n, t2, ba, be, mu, o });
  }
  return { c, p, n, s, t, m, w, an, z };
}
const pkt = (a) =>
  a.leih
    ? 'p w'
    : a.not.length
      ? 'p x'
      : a.standby
        ? 'p o'
        : a.warn.length || Object.keys(a.warten).length
          ? 'p w'
          : 'p';
function zAmps() {
  const ids = S.amps.map((a) => a.id).join();
  if ($('#amps').dataset.i !== ids) {
    $('#amps').dataset.i = ids;
    KA = {};
    $('#amps').replaceChildren(...S.amps.map((a) => (KA[a.id] = ampKarte(a)).c));
  }
  for (const a of S.amps) {
    const q = KA[a.id];
    kls(q.p, pkt(a));
    txt(q.n, nm(a));
    txt(q.s, a.ok ? (a.standby ? 'Standby' : a.preset) : '');
    txt(q.t, a.ok && a.heiss ? Math.round(a.heiss) + ' °C' : '');
    q.c.classList.toggle('not', a.not.length > 0);
    q.w.hidden = a.ok || a.leih || !frei;
    q.an.hidden = !a.ok || !a.standby || a.leih || a.vorb !== null;
    q.m.hidden = !(a.not.length || a.warn.length);
    kls(q.m, 's' + (a.not.length ? ' er' : ' wt'));
    txt(q.m, [...a.not, ...a.warn].join(' · '));
    a.K.forEach((x, k) => {
      const z = q.z[k];
      z.o.hidden = !a.ok && !a.leih;
      txt(z.n, (a.typ === 'CVR' ? k + 1 + ' ' : '') + x.name);
      txt(z.t2, x.zust || '–');
      kls(z.t2, 't2 ' + (x.zk || (x.stumm ? 'stu' : 'ruhig')));
      z.ba.classList.toggle('l', x.lim);
      z.ba.z(x.ba, x.li, x.da);
      z.be.z(x.be);
      muteT(z.mu, x.stumm, x.warte);
      z.mu.disabled = !frei || !a.ok;
    });
  }
}
const kan = (c) => {
  const m = c.match(/^(.*)\/(\d+)$/);
  const a = S.amps.find((x) => x.id === m[1]);
  return a ? { a, x: a.K[+m[2]] } : null;
};
function gInfo(g) {
  const l = g.kanaele.map(kan);
  const d = l.filter((x) => x && x.a.ok);
  return {
    alle: l.length,
    da: d,
    fehlt: l.length - d.length,
    stumm: d.filter((x) => x.x.stumm).length,
    warte: d.filter(({ a, x }) =>
      Object.keys(a.warten).some((p) => p.split('/')[1] === String(x.k)),
    ).length,
    tops: d.some((x) => !x.x.sub),
    subs: d.some((x) => x.x.sub),
  };
}
function gKarte(n) {
  const c = E('section', 'g');
  const k = E('div', 'row');
  const h = E('h2', '', n);
  const p = E('span', 'p');
  const st = E('span', 's');
  const ba = balken();
  const r = E('div', 'row');
  const big = E('span', 'big');
  const mu = B(
    'Mute',
    () => post('/gruppe/mute', { gruppe: n, an: !mu.classList.contains('an') }),
    'mute',
  );
  const eq = B(
    'EQ',
    () => {
      gw = n;
      location.hash = 'gruppen';
    },
    'eqk',
  );
  const stu = E('span', 'stu');
  const re = regler('p' + n, 'Pegel ' + n, -40, 12, 0.5, (v) =>
    post('/gruppe/gain', { gruppe: n, wert: v }),
  );
  const bt = E('div', 's bt');
  const bl = regler('b' + n, 'Verhältnis Top zu Sub ' + n, -12, 12, 0.5, (v) =>
    post('/gruppe/balance', { gruppe: n, wert: v }),
  );
  re.zeig = (v) => txt(big, db(v));
  bl.zeig = (v) =>
    txt(
      bt,
      'Top/Sub: ' +
        (v ? (v > 0 ? 'Tops ' : 'Subs ') + n1(Math.abs(v)) + ' dB leiser' : 'wie im Preset'),
    );
  bl.title =
    'Links weniger Bass (Subs leiser), rechts mehr Bass (Tops leiser). Lauter wird dabei nichts.';
  k.append(h, E('span', 'sp'), p, st);
  r.append(big, E('span', 'sp'), stu, eq, mu);
  c.append(k, ba, r, re, bt, bl);
  c.onclick = () => {
    if (HANDY.matches) {
      blatt(n);
    }
  };
  return { c, stu, p, st, ba, big, mu, re, bl, bt, eq };
}
// Handy: Die Uebersicht zeigt nur an. Verstellt wird im eigenen Blatt einer Gruppe.
let BL = null;
function blatt(n) {
  const d = $('#blatt');
  const x = gKarte(n);
  const z = E('div', 'row');
  const ab = B('Bedienen', () => $('#frei').click(), 'pri');
  const un = B('↶ Rückgängig', () => post('/undo'));
  x.c.onclick = null;
  const h = E('div', 'row');
  const kz = [...x.c.children];
  h.append(
    E('h2', '', n),
    E('span', 'sp'),
    B('Fertig', () => d.close()),
  );
  const u = E('div', 'row');
  x.eq.onclick = () => {
    d.close();
    gw = n;
    location.hash = 'gruppen';
  };
  txt(x.eq, 'EQ …');
  u.append(un, E('span', 'sp'), x.eq, x.mu);
  z.append(ab, E('span', 's', 'Gesperrt gegen versehentliches Verstellen'));
  d.replaceChildren(h, z, x.ba, x.big, x.re, x.bt, x.bl, u);
  BL = { n, ...x, z, un };
  d.showModal();
  S && zeigen();
}
function zBlatt() {
  if (!BL || !$('#blatt').open) {
    return;
  }
  const g = S.regie.gruppen[BL.n];
  if (!g) {
    return $('#blatt').close();
  }
  gZeig(g, BL);
  BL.z.hidden = frei;
  BL.un.disabled = !frei || !S.regie.zurueck;
}
function gZeig(g, q) {
  const i = gInfo(g);
  kls(q.p, 'p' + (!i.da.length ? ' o' : i.fehlt || i.warte ? ' w' : ''));
  txt(
    q.st,
    i.fehlt
      ? `${i.da.length} von ${i.alle} Kanälen da`
      : i.warte
        ? 'sendet'
        : HANDY.matches
          ? ''
          : i.alle + ' Kanäle',
  );
  const l = i.da.reduce((a, b) => (!a || b.x.ba > a.x.ba ? b : a), null);
  q.ba.classList.toggle(
    'l',
    i.da.some((x) => x.x.lim),
  );
  q.ba.z(l ? l.x.ba : 0);
  const alle = i.da.length > 0 && i.stumm === i.da.length;
  const te = i.stumm ? `Mute (${i.stumm}/${i.da.length})` : 'Mute';
  muteT(q.mu, alle, false, te);
  txt(
    q.stu,
    HANDY.matches && i.stumm ? (alle ? 'Stumm' : i.stumm + ' von ' + i.da.length + ' stumm') : '',
  );
  q.mu.disabled = !frei || !i.da.length;
  q.re.setze(g.gain);
  q.bl.setze(g.balance || 0);
  q.re.aus(!frei || !i.da.length);
  q.bl.aus(!frei);
  q.bl.hidden = q.bt.hidden = !(i.tops && i.subs) && !g.balance;
  q.eq.classList.toggle('pri', g.ein && g[g.seite].some((b) => b.db));
}
function zGruppen() {
  const R = S.regie.gruppen;
  const N = Object.keys(R).filter((n) => R[n].kanaele.length);
  if ($('#gruppen').dataset.i !== N.join('|')) {
    $('#gruppen').dataset.i = N.join('|');
    KG = {};
    $('#gruppen').replaceChildren(...N.map((n) => (KG[n] = gKarte(n)).c));
  }
  for (const n of N) {
    gZeig(R[n], KG[n]);
  }
}
function kopf() {
  const x = S.amps.filter((a) => a.not.length);
  const w = S.amps.filter((a) => !a.not.length && a.warn.length);
  const l = S.amps.filter((a) => a.K.some((k) => k.lim));
  const la = $('#lage');
  const t = !S.amps.length
    ? S.sucht
      ? 'Suche Amps …'
      : 'Noch kein Amp gefunden'
    : x.length
      ? x.length === 1
        ? nm(x[0]) + ': ' + x[0].not[0]
        : x.length + ' Amps brauchen dich'
      : w.length
        ? w.length + (w.length > 1 ? ' Hinweise' : ' Hinweis')
        : S.amps.length > 1
          ? 'Alle ' + S.amps.length + ' Amps in Ordnung'
          : 'Alles in Ordnung';
  if (la.dataset.t !== t + x.length + w.length) {
    la.dataset.t = t + x.length + w.length;
    la.replaceChildren(
      E('span', 'p' + (x.length ? ' x' : w.length || !S.amps.length ? ' w' : '')),
      E('span', '', t),
    );
    la.classList.toggle('er', x.length > 0);
  }
  const am = S.amps.some((a) => a.ok) && S.amps.every((a) => !a.ok || a.K.every((k) => k.stumm));
  const al = $('#alles');
  txt(al, am && S.regie.alles_stumm ? 'Wieder an …' : 'Alles stumm …');
  al.disabled = !frei || (am && !S.regie.alles_stumm) || !S.amps.some((a) => a.ok);
  $('#undo').disabled = !frei || !S.regie.zurueck;
  txt($('#frei'), frei ? 'Sperren' : 'Bedienen');
  if ($('#blatt').open) {
    zBlatt();
  }
  $('#frei').classList.toggle('pri', !frei);
  $('#frei').title = frei
    ? 'Schützt vor versehentlichem Verstellen an diesem Gerät'
    : 'Regler und Mute freigeben';
  const N = $('#namps');
  const i = S.amps.map((a) => a.id).join();
  if (N.dataset.i !== i) {
    N.dataset.i = i;
    N.replaceChildren(
      ...S.amps.map((a) => {
        const e = E('a');
        e.href = '#amp/' + a.id;
        e.append(E('span', 'p'), E('span'));
        return e;
      }),
    );
    nav();
  }
  S.amps.forEach((a, j) => {
    const e = N.children[j];
    kls(e.firstChild, pkt(a));
    txt(e.lastChild, nm(a));
  });
  const lt = l.length && !x.length;
  if (lt && !w.length) {
    txt(la.lastChild, 'Limiter arbeitet: ' + l.map(nm).join(', '));
  }
}
function uebersicht() {
  const x = S.amps.filter((a) => a.not.length);
  const A = $('#alarm');
  const t = x.map((a) => nm(a) + ': ' + a.not.join(' · '));
  A.hidden = !t.length;
  if (A.dataset.t !== t.join()) {
    A.dataset.t = t.join();
    A.replaceChildren(...t.map((y) => E('div', '', y)));
  }
  $('#leer').hidden = S.amps.length > 0;
  if (!S.amps.length) {
    txt(
      $('#leer'),
      S.fehler ||
        'Ich suche alle paar Sekunden nach CVR und IPD. Ist der Rechner im selben Netz, sind CVR-Software und IntelliDrive geschlossen, und lässt die Firewall das Programm zu?',
    );
  }
  $('#leg').hidden = !S.amps.some((a) => a.typ === 'CVR');
  zGruppen();
  zAmps();
}
// ---------- Einzelner Amp ----------
let AV = null;
function ampAnsicht(id) {
  const a = S.amps.find((x) => x.id === id);
  const v = $('#v-amp');
  if (!a) {
    if (!AV || AV.id !== null) {
      AV = { id: null };
      v.replaceChildren(E('h1', '', 'Diesen Amp gibt es nicht mehr'));
    }
    return;
  }
  if (!AV || AV.id !== id) {
    AV = { id, k: [] };
    const h = E('div', 'row');
    const H = E('h1');
    const s = E('span', 's');
    const su = B('Im Setup bearbeiten', () => setupAmp(a));
    const pw = B('', () => strom(id));
    AV.H = H;
    AV.s = s;
    AV.pw = pw;
    AV.su = su;
    AV.p = E('span', 'p');
    h.append(AV.p, H, s, E('span', 'sp'), su, pw);
    AV.m = E('div', 'alarm');
    const g = E('div', 'gross');
    for (let k = 0; k < a.kanaele; k++) {
      const c = E('div', 'k zu');
      const det = E('div', 'det');
      const r = E('div', 'row kopfz');
      const T = E('h2');
      const mu = B('Mute', () => schalte(a, k), 'mute');
      const ba = balken();
      const z = E('div', 's');
      const W = E('div', 'werte');
      const w = ['Ø 30 s', 'Spitze', 'Reserve'].map((t) => {
        const d = E('div');
        const b = E('span');
        d.append(E('small', '', t), b);
        W.append(d);
        b.d = d;
        return b;
      });
      const ein = E('div');
      const gz = E('div', 'zz f');
      const gw = E('span');
      const ga = regler(
        id + 'g' + k,
        'Pegel Kanal ' + (k + 1),
        a.typ === 'IPD' ? -48 : -60,
        0,
        0.5,
        (v) => post('/setzen', { amp: id, p: 'gain/' + k, wert: v }),
      );
      ein.style.cssText = 'display:grid;gap:6px';
      ga.zeig = (v) => txt(gw, n1(v) + ' dB');
      gz.append(E('span', '', a.typ === 'IPD' ? 'Gain' : 'Volume'), ga, gw);
      r.append(T, E('span', 'sp'), mu);
      r.onclick = (e) => {
        if (!e.target.closest('button')) {
          c.classList.toggle('zu');
        }
      };
      c.append(r, ba, z, det);
      det.append(W, ein, gz);
      let so = null;
      if (a.typ === 'CVR') {
        const l = E('label', 'row s', 'Last je Kanal');
        so = E('input');
        so.inputMode = 'decimal';
        so.maxLength = 5;
        so.style.cssText = 'width:70px;min-height:36px';
        so.title = 'Nur für die Wattanzeige, am Amp ändert sich nichts';
        so.onfocus = () => so.select();
        so.onchange = () => {
          const o = parseFloat(so.value.replace(',', '.'));
          if (!(o >= 1 && o <= 100)) {
            meld('Last: 1 bis 100 Ω');
          } else {
            OHM[so.dataset.n] = Math.round(o * 100) / 100;
            merke('ohm', JSON.stringify(OHM));
          }
          so.blur();
          so.value = String(ohm(so.dataset.n)).replace('.', ',');
        };
        so.onkeydown = (e) => {
          if (e.key === 'Enter') {
            so.blur();
          }
        };
        l.append(so, 'Ω');
        det.append(l);
      }
      if (a.typ === 'IPD') {
        w[0].d.hidden = w[2].d.hidden = true;
      }
      g.append(c);
      AV.k.push({ T, mu, ba, z, w, ein, ga, so, W });
    }
    const pv = E('div', 'pan');
    const pk = E('div', 'row');
    AV.svg = E('div');
    AV.zeit = hole('zeit') || '30';
    const zs = E('select');
    zs.setAttribute('aria-label', 'Zeitraum');
    for (const [m, t] of [
      [10, '10 Minuten'],
      [30, '30 Minuten'],
      [120, '2 Stunden'],
      [360, '6 Stunden'],
    ]) {
      zs.append(new Option(t, m));
    }
    zs.value = AV.zeit;
    zs.onchange = () => {
      AV.zeit = zs.value;
      merke('zeit', zs.value);
      verlauf();
    };
    pk.append(E('h2', '', 'Verlauf'), E('span', 'sp'), zs);
    pv.append(pk, AV.svg);
    AV.info = E('p', 's');
    v.replaceChildren(h, AV.m, g, pv, AV.info);
    verlauf();
  }
  txt(AV.H, nm(a));
  kls(AV.p, pkt(a));
  txt(
    AV.s,
    a.ok
      ? (a.standby ? 'Standby' : 'Preset ' + a.preset) +
          (a.heiss ? ' · ' + Math.round(a.heiss) + ' °C' : '')
      : '',
  );
  txt(AV.pw, a.vorb !== null ? 'Standby abbrechen' : a.standby ? 'Einschalten' : 'In den Standby');
  AV.pw.disabled = !a.ok || !(frei || a.standby);
  AV.su.disabled = !a.ok;
  const t = [...a.not, ...a.warn].join(' · ');
  AV.m.hidden = !t;
  kls(AV.m, a.not.length ? 'alarm' : 'hinw');
  txt(AV.m, t);
  txt(
    AV.info,
    `${a.typ} · ${a.ip}` +
      (a.ok ? ` · ${Math.round(a.rate)} Messwerte je Sekunde` : '') +
      (a.ms ? ` · Schreiben ${a.ms} ms` : '') +
      (a.typ === 'CVR' && a.K.some((x) => x.sub)
        ? ' · An Sub-Kanälen meldet die CVR ihren Limiter nach einer Pause oft erst nach rund 20 s. Bis dahin zählt die Dauerleistung.'
        : ''),
  );
  a.K.forEach((x, k) => {
    const z = AV.k[k];
    txt(z.T, (a.typ === 'CVR' ? k + 1 + ' ' : '') + x.name);
    muteT(z.mu, x.stumm, x.warte);
    z.mu.disabled = !frei || !a.ok;
    z.ba.classList.toggle('l', x.lim);
    z.ba.z(x.ba, x.li, x.da);
    txt(z.z, x.lim || x.ueber || x.aus ? x.zust || '–' : 'Kein Limiter aktiv');
    kls(z.z, 's ' + x.zk);
    txt(z.w[0], x.D);
    txt(z.w[1], x.W);
    txt(z.w[2], x.R);
    kls(z.w[2], x.knapp && !x.aus ? 'wt' : '');
    const l =
      a.typ === 'IPD'
        ? [{ t: 'Eingang', b: x.be, w: x.e }]
        : x.ein.length
          ? x.ein.map((e) => ({
              t: 'Eingang ' + (e.i + 1),
              b: e.d > -60 ? (e.d + 60) / 84 : 0,
              w: e.clip
                ? 'Clip'
                : halte(x.q + 'i' + e.i, e.d, 1000) > -60
                  ? Math.round(halte(x.q + 'i' + e.i, e.d, 1000)) + ' dBu'
                  : '–',
              m: e.m,
            }))
          : [{ t: 'kein Eingang', b: 0, w: '–' }];
    const i = l.map((y) => y.t + (y.m || '')).join();
    if (z.ein.dataset.i !== i) {
      z.ein.dataset.i = i;
      z.ein.replaceChildren(
        ...l.map((y) => {
          const q = E('div', 'zz');
          const b = balken('e');
          q.append(E('span', '', y.t), b, E('span'));
          q.b = b;
          if (y.m) {
            q.title = 'Mixer ' + db(y.m);
          }
          return q;
        }),
      );
    }
    l.forEach((y, j) => {
      const q = z.ein.children[j];
      q.b.z(y.b);
      txt(q.lastChild, y.w);
      kls(q.lastChild, y.w === 'Clip' ? 'er' : '');
    });
    const gn = a.ist['gain/' + k];
    if (gn !== undefined) {
      z.ga.setze(gn);
    }
    z.ga.aus(!frei || !a.ok);
    if (z.so && document.activeElement !== z.so) {
      z.so.dataset.n = x.name;
      z.so.value = String(ohm(x.name)).replace('.', ',');
    }
  });
}
async function verlauf() {
  const V = AV;
  if (!V?.svg) {
    return;
  }
  let P;
  try {
    P = (await (await fetch('/verlauf?amp=' + encodeURIComponent(V.id))).json()).punkte || [];
  } catch {
    return;
  }
  const a = S.amps.find((x) => x.id === V.id);
  if (!a || V !== AV) {
    return;
  }
  const n = V.zeit * 12;
  const jetzt = Date.now() / 5000;
  const p = P.filter((q) => q.t > jetzt - n);
  if (p.length < 3) {
    V.svg.replaceChildren(E('p', 's', 'Die Kurven erscheinen nach etwa 20 Sekunden.'));
    return;
  }
  const F = ['#6cbcf0', '#ff9f45', '#58c98a', '#d58bff'];
  const w = Math.max(320, V.svg.clientWidth || 800);
  const X = (t) => 40 + ((t - jetzt + n) / n) * (w - 52);
  const sch = Math.ceil(p.length / 500);
  const R = [];
  for (let i = 0; i < p.length; i += sch) {
    const s = p.slice(i, i + sch);
    R.push({
      t: s[0].t,
      ...Object.fromEntries(
        ['aus', 'dauer', 'red'].map((f) => [
          f,
          s.reduce((m, q) => q[f].map((v, k) => Math.max(v, m[k] ?? -999)), []),
        ]),
      ),
      temp: Math.max(...s.map((q) => q.temp ?? -1)),
    });
  }
  const bild = (t, h, lo, hi, ein, f, ks, li) => {
    const Y = (v) => h - 20 - ((Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo)) * (h - 44);
    let s = `<text x="40" y="14" style="fill:#f1f1ee">${t}</text>`;
    for (let i = 0; i <= 2; i++) {
      const v = lo + ((hi - lo) * i) / 2;
      s += `<path d="M40 ${Y(v)}H${w - 12}" stroke="#2a2d30"/><text x="34" y="${Y(v) + 4}" text-anchor="end">${Math.round(v)}</text>`;
    }
    for (let i = 0; i <= (w < 600 ? 2 : 4); i++) {
      const q = i / (w < 600 ? 2 : 4);
      const T = new Date((jetzt - n + n * q) * 5000);
      s += `<text x="${40 + q * (w - 52)}" y="${h - 4}" text-anchor="${q === 0 ? 'start' : q === 1 ? 'end' : 'middle'}">${T.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}</text>`;
    }
    for (const l of li || []) {
      s += `<path d="M40 ${Y(l.v)}H${w - 12}" stroke="${l.c}" stroke-dasharray="5 4"/>`;
    }
    for (const k of ks) {
      let d = '';
      let v = 0;
      for (const q of R) {
        const y = f(q, k);
        if (y == null || y === -1 || isNaN(y)) {
          v = 0;
          continue;
        }
        d += (v && q.t - v <= 2 * sch ? 'L' : 'M') + X(q.t).toFixed(1) + ' ' + Y(y).toFixed(1);
        v = q.t;
      }
      s += `<path d="${d}" fill="none" stroke="${F[k]}" stroke-width="2"/>`;
    }
    return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${t}" style="margin-top:8px">${s}</svg>`;
  };
  const ks = a.K.map((x) => x.k);
  const M = a.mess;
  const cvr = a.typ === 'CVR';
  const W = (v, k) => (watt ? (v * v) / ohm(a.K[k].name) : v);
  const mx = (f) => Math.max(1, ...R.flatMap((q) => q[f].map((v, k) => W(v, k))));
  const rund = (v) => {
    const e = 10 ** Math.floor(Math.log10(v));
    return (Math.ceil((v / e) * 2) / 2) * e;
  };
  const mr = Math.max(3, ...R.flatMap((q) => q.red.map(Math.abs)));
  const lg = E('div', 'row s');
  a.K.forEach((x) => {
    const e = E('span', 'row');
    const i = E('span');
    i.style.cssText = 'width:16px;height:4px;border-radius:2px;background:' + F[x.k];
    e.style.gap = '6px';
    e.append(i, E('span', '', (cvr ? x.k + 1 + ' ' : '') + x.name));
    lg.append(e);
  });
  const d = E('div');
  d.innerHTML =
    (cvr
      ? bild(
          'Dauerleistung (30 s) in ' + (watt ? 'Watt' : 'Volt'),
          170,
          0,
          rund(mx('dauer')),
          '',
          (q, k) => (q.dauer[k] == null ? null : W(q.dauer[k], k)),
          ks,
        ) +
        bild(
          'Spitze in ' + (watt ? 'Watt' : 'Volt'),
          150,
          0,
          rund(mx('aus')),
          '',
          (q, k) => (q.aus[k] == null ? null : W(q.aus[k], k)),
          ks,
        )
      : bild('Ausgang in dB, Spitze', 170, -48, 24, '', (q, k) => q.aus[k], ks)) +
    bild(
      'Limiter, Absenkung in dB',
      110,
      0,
      Math.ceil(mr),
      '',
      (q, k) => (q.red[k] == null ? null : Math.abs(q.red[k])),
      ks,
    ) +
    (cvr ? bild('Temperatur in °C, wärmster Kanal', 110, 20, 90, '', (q) => q.temp, [0]) : '');
  V.svg.replaceChildren(lg, d);
}
setInterval(() => {
  if (!$('#v-amp').hidden && S && !document.hidden) {
    verlauf();
  }
}, 5000);
const danach = (a) =>
  a.oeffnet.length
    ? 'Danach offen: ' +
      a.oeffnet
        .map((k) => {
          const x = a.K?.[k - 1];
          return (
            (a.typ === 'CVR' ? k : 'AB'[k - 1]) + (x?.name && a.typ === 'CVR' ? ' ' + x.name : '')
          );
        })
        .join(', ')
    : 'Alle Ausgänge waren stumm und bleiben es.';
function strom(id) {
  const los = () => {
    if (!frei) {
      frei = true;
      merke('frei', 1);
      zeigen();
    }
  };
  const a = S.amps.find((x) => x.id === id);
  if (a.typ === 'IPD') {
    if (a.vorb !== null) {
      return post('/power', { amp: id, an: true });
    }
    const an = a.standby;
    return dialog(
      an ? 'IPD einschalten?' : 'IPD in den Standby?',
      E(
        'p',
        's',
        an
          ? a.dicht
            ? 'Er startet stumm und stellt nach etwa 10 Sekunden den Zustand von vorher wieder her. Beim Einschalten knackt er hörbar.'
            : 'Er wurde nicht hier in den Standby geschickt: Nach 5 bis 7 Sekunden kann der Ausgang trotz Mute rund 2 Sekunden offen sein. Bitte vorher das Signal wegnehmen.'
          : 'Er wird sofort stumm, der Standby folgt nach etwa 12 Sekunden.',
      ),
      an ? E('p', '', danach(a)) : '',
      [
        an ? 'Einschalten' : 'In den Standby',
        () => {
          los();
          post('/power', { amp: id, an });
        },
        'pri',
      ],
    );
  }
  const an = !!a.standby;
  dialog(
    an ? 'CVR einschalten?' : 'CVR in den Standby?',
    E(
      'p',
      's',
      an
        ? 'Nach etwa 5 Sekunden gilt wieder der Stand von vor dem Ausschalten.'
        : 'Alle Ausgänge werden sofort stumm. Das Netzwerk bleibt an, du kannst sie hier wieder wecken.',
    ),
    an ? E('p', '', danach(a)) : '',
    [
      an ? 'Einschalten' : 'In den Standby',
      () => {
        los();
        auftrag('/amp/strom', { amp: 'CVR', ip: a.ip, an }).then(
          (r) =>
            r &&
            meld(
              an
                ? r.auf?.length
                  ? 'Eingeschaltet, offen: ' + r.auf.join(', ')
                  : 'Eingeschaltet, alle Ausgänge stumm'
                : 'Im Standby',
              true,
            ),
        );
      },
      'pri',
    ],
  );
}
// ---------- Gruppen: EQ und Einteilung ----------
let gw = null;
let GV = null;
const bw = {};
let teil = null;
const fT = (f) =>
  f >= 1000 ? (f / 1000).toFixed(f >= 10000 ? 1 : 2).replace('.', ',') + ' kHz' : f + ' Hz';
function glocke(b, f) {
  const A = 10 ** (b.db / 40);
  const w = (2 * Math.PI * b.hz) / 48000;
  const al = Math.sin(w) / 2 / b.q;
  const c = Math.cos(w);
  const z = (2 * Math.PI * f) / 48000;
  const H = (b0, b1, b2) =>
    Math.hypot(
      b0 + b1 * Math.cos(z) + b2 * Math.cos(2 * z),
      b1 * Math.sin(z) + b2 * Math.sin(2 * z),
    );
  return 20 * Math.log10(H(1 + al * A, -2 * c, 1 - al * A) / H(1 + al / A, -2 * c, 1 - al / A));
}
const GX = (f) => (1000 * Math.log10(f / 20)) / 3;
const GY = (d) => 150 - d * 10;
const kurve = (l) => {
  let s = '';
  for (let i = 0; i <= 200; i++) {
    const f = 20 * 1000 ** (i / 200);
    const y = l.reduce((a, b) => a + (b.db ? glocke(b, f) : 0), 0);
    s += (i ? 'L' : 'M') + i * 5 + ' ' + GY(Math.max(-14, Math.min(14, y))).toFixed(1);
  }
  return s;
};
// CVR: Der Eingangs-EQ sitzt vor der Matrix. Wer aus demselben Eingang kommt, bekommt denselben EQ.
function mitEq(g) {
  const r = [];
  for (const a of S.amps) {
    const W = a.mess?.weg;
    if (a.typ !== 'CVR' || !W) {
      continue;
    }
    const h = (k) => g.kanaele.includes(a.id + '/' + k);
    const E = new Set(W.flatMap((w, k) => (h(k) ? w.q.map((x) => x[0]) : [])));
    W.forEach((w, k) => {
      if (!h(k) && w.q.some((x) => E.has(x[0]))) {
        const n = Object.keys(S.regie.gruppen).find((n) =>
          S.regie.gruppen[n].kanaele.includes(a.id + '/' + k),
        );
        r.push(
          nm(a) +
            ' ' +
            (k + 1) +
            ' ' +
            (a.mess.kanalname?.[k] || '') +
            (n ? ' (Gruppe ' + n + ')' : ''),
        );
      }
    });
  }
  return r.length
    ? 'Dieser EQ gilt auch für: ' + r.join(', ') + '. Sie kommen aus denselben Eingängen.'
    : '';
}
// Umgangene Eingangs-EQ der Gruppe: [Text, alte Filter des Presets]
function einAus(g) {
  const r = [];
  for (const a of S.amps) {
    const W = a.mess?.weg;
    const X = a.mess?.ein_aus;
    if (a.typ !== 'CVR' || !W || !X) {
      continue;
    }
    const q = new Set(
      W.flatMap((w, k) => (g.kanaele.includes(a.id + '/' + k) ? w.q.map((x) => x[0]) : [])),
    );
    for (const i of [...q].sort()) {
      if (X[i]) {
        r.push([nm(a) + ' Eingang ' + (i + 1), X[i]]);
      }
    }
  }
  return r;
}
function einschalten() {
  const l = einAus(S.regie.gruppen[gw]);
  const alt = l.filter((x) => x[1].length);
  const u = E('ul', 'log');
  for (const [t, f] of alt) {
    u.append(
      E(
        'li',
        '',
        t +
          ': ' +
          f
            .map(
              (x) =>
                (x.art ? x.art + ' ' : '') + fT(Math.round(x.hz)) + (x.art ? '' : ' ' + db(x.db)),
            )
            .join(', '),
      ),
    );
  }
  dialog(
    'Eingangs-EQ einschalten?',
    E('p', '', l.map((x) => x[0]).join(', ')),
    alt.length
      ? E('p', '', 'Diese Filter stehen noch im Preset und wirken dann sofort mit:')
      : E('p', 's', 'Im Preset stehen dort keine weiteren Filter. Es wirkt nur der Gruppen-EQ.'),
    alt.length ? u : '',
    E(
      'p',
      's',
      (alt.length ? 'Ändern oder löschen kannst du sie im Setup unter „Eingangs-EQ“. ' : '') +
        '„Rückgängig“ schaltet wieder aus.',
    ),
    ['Einschalten', () => post('/gruppe/eingang', { gruppe: gw }), 'pri'],
  );
}
function gruppen() {
  const R = S.regie.gruppen;
  const N = Object.keys(R);
  if (!R[gw]) {
    gw = N[0];
  }
  const v = $('#v-gruppen');
  const sig =
    N.join('|') +
    '#' +
    gw +
    '#' +
    S.amps.map((a) => a.id + (a.name || '') + (a.mess.kanalname || '')).join();
  if (!GV || GV.sig !== sig) {
    GV = { sig };
    const eq = (d) => post('/gruppe/eq', { gruppe: gw, ...d });
    const tabs = E('div', 'row gt');
    tabs.append(
      ...N.map((n) =>
        B(
          n,
          () => {
            gw = n;
            gruppen();
          },
          n === gw ? 'wahl' : '',
        ),
      ),
    );
    const pan = E('div', 'pan');
    const r = E('div', 'row');
    const seg = E('span', 'seg');
    const me = E('details');
    const mr = E('div', 'row');
    GV.A = B('Alt (A)', () => eq({ seite: 'A' }));
    GV.B = B('Neu (B)', () => eq({ seite: 'B' }));
    GV.ko = B('', () => eq({ kopie: true }));
    GV.ein = B('', () => eq({ ein: !S.regie.gruppen[gw].ein }));
    GV.fl = B('Flach', () => eq({ flach: true }));
    GV.st = E('span', 's');
    seg.append(GV.A, GV.B);
    r.append(seg, GV.ein, E('span', 'sp'), GV.st);
    mr.style.margin = '8px 0';
    mr.append(GV.ko, GV.fl);
    me.append(
      E('summary', 's', 'Mehr'),
      mr,
      E(
        'p',
        's',
        'Wirkt auf die Eingänge, die diese Gruppe speisen. Das Boxen-Setup in den Ausgängen bleibt unberührt, Tops und Subs bleiben also aufeinander abgestimmt.',
      ),
    );
    me.open = !!GM;
    me.ontoggle = () => (GM = me.open);
    GV.g = E('div');
    GV.g.style.touchAction = 'pan-y';
    const b = E('div', 'bd');
    GV.b = [0, 1, 2, 3].map((i) => {
      const x = B('', () => {
        bw[gw] = i;
        gruppen();
      });
      b.append(x);
      return x;
    });
    const lies = () => ({
      hz: Math.round(20 * 1000 ** (GV.r.hz.i.value / 1000)),
      db: +GV.r.db.i.value,
      q: Math.round(4 * 62.5 ** (GV.r.q.i.value / 100)) / 10,
    });
    const se = drossel((i, d) => eq({ band: i, ...d }));
    GV.r = {};
    const f = E('div');
    f.style.cssText = 'display:grid;gap:2px';
    for (const [k, t, lo, hi, st] of [
      ['hz', 'Frequenz', 0, 1000, 4],
      ['db', 'Anhebung', -12, 12, 0.5],
      ['q', 'Güte', 0, 100, 2],
    ]) {
      const z = E('div', 'zz fm');
      const w = E('span');
      const re = regler('eq', t, lo, hi, st, () => {
        const d = lies();
        se(bw[gw] || 0, { [k]: d[k] });
      });
      re.zeig = () => {
        const d = lies();
        txt(w, k === 'hz' ? fT(d.hz) : k === 'db' ? db(d.db) : n1(d.q));
      };
      z.append(E('span', '', t), re, w);
      f.append(z);
      GV.r[k] = re;
    }
    let zg = -1;
    GV.g.onpointerdown = (e) => {
      const p = e.target.dataset?.b;
      if (p == null || !frei) {
        return;
      }
      if (e.pointerType !== 'mouse' && +p !== (bw[gw] || 0)) {
        bw[gw] = +p;
        return gruppen();
      }
      zg = +p;
      bw[gw] = zg;
      GV.g.setPointerCapture(e.pointerId);
      gruppen();
    };
    GV.g.onpointermove = (e) => {
      if (zg < 0) {
        return;
      }
      const q = GV.g.getBoundingClientRect();
      const hz = Math.round(20 * 1000 ** Math.max(0, Math.min(1, (e.clientX - q.left) / q.width)));
      const d =
        Math.round(Math.max(-12, Math.min(12, 15 - ((e.clientY - q.top) / q.height) * 30)) * 2) / 2;
      GV.r.hz.i.value = GX(hz);
      GV.r.db.i.value = d;
      zieh.eq = performance.now();
      for (const k in GV.r) {
        GV.r[k].zeig();
      }
      se(zg, { hz, db: d });
    };
    GV.g.onpointerup = GV.g.onpointercancel = () => (zg = -1);
    pan.append(r, GV.g, b, f, (GV.mit = E('p', 'hinw s')), (GV.aus = E('div', 'hinw row')), me);
    GV.aust = E('span', 'sp');
    GV.ausb = B('Eingangs-EQ einschalten …', einschalten, 'pri');
    GV.aus.append(GV.aust, GV.ausb);
    GV.nach = B('Gruppen-EQ neu senden', () => post('/nachsenden'), 'pri');
    pan.append(GV.nach);
    const ein = E('details', 'pan');
    const su = E('summary', '', 'Kanäle auf Gruppen verteilen');
    teil = teil || { n: [...N], w: {} };
    const li = E('div');
    const nn = E('input');
    nn.placeholder = 'Neue Gruppe, z. B. Subs';
    nn.maxLength = 24;
    nn.setAttribute('aria-label', 'Name der neuen Gruppe');
    const male = () =>
      li.replaceChildren(
        ...S.amps.flatMap((a) =>
          a.K.map((x) => {
            const c = x.q;
            teil.w[c] ??= teil.n.find((n) => R[n]?.kanaele.includes(c)) || '';
            const l = E(
              'label',
              'k2',
              `${nm(a)} · ${a.typ === 'CVR' ? x.k + 1 + ' ' : ''}${x.name}`,
            );
            const s = E('select');
            s.append(new Option('keine Gruppe', ''), ...teil.n.map((n) => new Option(n, n)));
            s.value = teil.w[c];
            s.onchange = () => (teil.w[c] = s.value);
            l.append(s);
            return l;
          }),
        ),
      );
    GV.ok = B(
      'Einteilung übernehmen',
      async () => {
        const g = Object.fromEntries(teil.n.map((n) => [n, []]));
        for (const [c, n] of Object.entries(teil.w)) {
          if (n) {
            g[n]?.push(c);
          }
        }
        for (const n in g) {
          if (!g[n].length) {
            delete g[n];
          }
        }
        if (!Object.keys(g).length) {
          return meld('Mindestens eine Gruppe braucht Kanäle');
        }
        if (await post('/gruppen', { gruppen: g })) {
          teil = null;
          GV = null;
          meld('Gruppen übernommen', true);
        }
      },
      'pri',
    );
    const zr = E('div', 'row');
    zr.append(
      nn,
      B('Anlegen', () => {
        const n = nn.value.trim();
        if (n && !teil.n.includes(n)) {
          teil.n.push(n);
          nn.value = '';
          male();
        }
      }),
      GV.ok,
    );
    male();
    ein.append(
      su,
      E('p', 's', 'Ein Kanal gehört zu höchstens einer Gruppe. Leere Gruppen verschwinden.'),
      li,
      zr,
    );
    ein.open = !!GO;
    ein.ontoggle = () => (GO = ein.open);
    v.replaceChildren(E('h1', '', 'Gruppen'), tabs, pan, ein);
  }
  const g = R[gw];
  if (!g) {
    return;
  }
  {
    const t = mitEq(g);
    GV.mit.hidden = !t;
    txt(GV.mit, t);
    const x = einAus(g);
    GV.aus.hidden = !x.length;
    GV.ausb.disabled = !frei;
    txt(
      GV.aust,
      'Der Eingangs-EQ ist im Preset ausgeschaltet, der Gruppen-EQ wirkt dort nicht: ' +
        x.map((y) => y[0]).join(', '),
    );
  }
  const l = g[g.seite];
  const an = g.seite === 'A' ? 'B' : 'A';
  const i = bw[gw] || 0;
  const inf = gInfo(g);
  kls(GV.A, g.seite === 'A' ? 'wahl' : '');
  kls(GV.B, g.seite === 'B' ? 'wahl' : '');
  txt(GV.ko, g.seite === 'A' ? 'A nach B kopieren' : 'B nach A kopieren');
  txt(GV.ein, g.ein ? 'EQ ist ein' : 'EQ ist aus');
  kls(GV.ein, g.ein ? '' : 'mute an');
  txt(GV.st, inf.fehlt ? inf.fehlt + ' Kanäle nicht da' : inf.warte ? 'sendet …' : 'bestätigt');
  GV.b.forEach((b, j) => {
    txt(b, `${j + 1}\n${l[j].db ? fT(l[j].hz) + '\n' + db(l[j].db) : 'frei'}`);
    kls(b, j === i ? 'wahl' : '');
  });
  if (!jung('eq')) {
    GV.r.hz.setze(GX(l[i].hz));
    GV.r.db.setze(l[i].db);
    GV.r.q.setze((100 * Math.log(l[i].q / 0.4)) / Math.log(62.5));
  }
  for (const b of [GV.A, GV.B, GV.ko, GV.ein, GV.fl, GV.nach, GV.ok]) {
    b.disabled = !frei;
  }
  for (const k in GV.r) {
    GV.r[k].aus(!frei);
  }
  GV.nach.hidden = !S.amps.some((a) => a.eq_neu || a.eq_fremd);
  const s2 = JSON.stringify([l, g[an], g.ein, i]);
  if (GV.s2 !== s2) {
    GV.s2 = s2;
    let r = '';
    for (const f of [50, 100, 200, 500, 1000, 2000, 5000, 10000]) {
      r += `<path d="M${GX(f)} 0V300" stroke="#25282a"/><text x="${GX(f) + 4}" y="294" style="font-size:15px">${f < 1000 ? f : f / 1000 + 'k'}</text>`;
    }
    for (const d of [-12, -6, 0, 6, 12]) {
      r += `<path d="M0 ${GY(d)}H1000" stroke="${d ? '#25282a' : '#4b5054'}"/><text x="4" y="${GY(d) - 4}" style="font-size:15px">${d > 0 ? '+' : ''}${d}</text>`;
    }
    GV.g.innerHTML = `<svg viewBox="0 0 1000 300" role="img" aria-label="Eingangs-EQ der Gruppe">${r}<path d="${kurve(g[an])}" fill="none" stroke="#a2a7aa" stroke-dasharray="5 5"/><path d="${kurve(g.ein ? l : [])}" fill="none" stroke="var(--ac)" stroke-width="3"/>${l.map((b, j) => `<g style="cursor:grab"><circle data-b="${j}" cx="${GX(b.hz)}" cy="${GY(b.db)}" r="${FINGER ? 46 : 30}" fill="transparent" ${j === i ? 'style="touch-action:none"' : ''}/><circle data-b="${j}" ${j === i ? 'style="touch-action:none"' : ''} cx="${GX(b.hz)}" cy="${GY(b.db)}" r="15" fill="${j === i ? 'var(--ac)' : b.db ? '#eee' : '#777'}"/><text x="${GX(b.hz)}" y="${GY(b.db) + 6}" text-anchor="middle" style="fill:#111;font-size:17px;font-weight:700;pointer-events:none">${j + 1}</text></g>`).join('')}</svg>`;
  }
}
let GO = false;
let GM = false;
// ---------- Programm ----------
function programm() {
  const R = S.regie;
  const l = R.log
    .slice()
    .reverse()
    .map((x) => x.join('  '));
  const L = $('#log');
  if (L.dataset.s !== l[0] + l.length) {
    L.dataset.s = l[0] + l.length;
    L.replaceChildren(...l.map((t) => E('li', '', t)));
  }
  const s = $('#sliste');
  if (s.dataset.s !== R.staende.join()) {
    s.dataset.s = R.staende.join();
    s.replaceChildren(...R.staende.map((x) => new Option(x, x)));
  }
  s.hidden = $('#svg').hidden = !R.staende.length;
  $('#spr').checked = !!R.sperre;
  for (const x of ['#ssp', '#slad', '#spr', '#ende']) {
    $(x).disabled = !frei;
  }
  txt(
    $('#sfehl'),
    [
      S.fehler || (S.sucht ? 'Suche läuft …' : ''),
      S.ohne_ipd
        ? 'Kein IPD meldet sich. Falls einer eingeschaltet im Netz ist: Die Windows-Firewall blockiert vermutlich pythonw.exe. In der Firewall zulassen oder die Adresse des IPD hier eintragen.'
        : '',
    ]
      .filter(Boolean)
      .join(' '),
  );
  txt($('#einheit'), watt ? 'Anzeige: Watt' : 'Anzeige: Volt');
  $('#netz').checked = S.netz;
  $('#netz').disabled = !frei;
  txt(
    $('#adr'),
    S.netz
      ? 'Im selben Netz im Browser öffnen: ' +
          (S.adresse.join(' oder ') || 'keine Netzadresse gefunden') +
          ($('#zugang').dataset.pw
            ? ''
            : '. Achtung: Ohne Passwort kann jeder in diesem Netz alles bedienen.')
      : 'Aus: Nur dieser Rechner kann bedienen.',
  );
}
const dateien = async () => {
  try {
    const l = await (await fetch('/dateien')).json();
    $('#dateien').replaceChildren(
      ...l.slice(0, 30).map((d) => {
        const a = E('a', '', d.name + ' (' + d.kb + ' KB)');
        a.href = '/datei/' + encodeURIComponent(d.name);
        a.download = d.name;
        a.style.cssText = 'display:block;color:var(--ac);padding:8px 0';
        return a;
      }),
    );
  } catch {}
};
$('#bibaus').onclick = () => {
  const a = E('a');
  a.href = '/bibliothek.zip';
  a.download = 'Ampsteuerung_Bibliothek.zip';
  a.click();
};
$('#bibein').onclick = () => $('#bibf').click();
$('#bibf').onchange = async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) {
    return;
  }
  if (f.size > 2.8e6) {
    return meld('Die Datei ist zu groß');
  }
  const d = await new Promise((r) => {
    const x = new FileReader();
    x.onload = () => r(x.result.split(',')[1] || '');
    x.readAsDataURL(f);
  });
  const r = await post('/bib/einlesen', { daten: d });
  if (r) {
    meld(
      r.neu +
        ' neu, ' +
        r.ersetzt +
        ' ersetzt, ' +
        r.gleich +
        ' unverändert' +
        (r.uebergangen.length ? ', nicht lesbar: ' + r.uebergangen.join(', ') : ''),
      !r.uebergangen.length,
    );
    const s = $('#setup');
    if (s.src) {
      s.contentWindow.bibNeu?.();
    }
  }
};
$('#ssp').onclick = async () => {
  if (await post('/stand/speichern', { name: $('#sname').value })) {
    $('#sname').value = '';
    meld('Gemerkt', true);
  }
};
$('#sliste').onchange = () => {
  $('#slad').hidden = true;
  $('#sdiff').textContent = '';
};
$('#svg').onclick = async () => {
  const r = await post('/stand/vergleich', { name: $('#sliste').value });
  if (r) {
    $('#sdiff').replaceChildren(
      ...(r.zeilen.length ? r.zeilen : ['Kein Unterschied zu jetzt']).map((t) => E('li', '', t)),
    );
    $('#slad').hidden = !r.zeilen.length;
  }
};
$('#slad').onclick = async () => {
  if (await post('/stand/laden', { name: $('#sliste').value })) {
    meld('Geladen', true);
  }
  $('#slad').hidden = true;
  $('#sdiff').textContent = '';
};
$('#netz').onchange = (e) => post('/netz', { an: e.target.checked });
$('#spr').onchange = (e) => post('/sperre', { an: e.target.checked });
$('#einheit').onclick = () => {
  watt = !watt;
  merke('einheit', watt ? 'W' : 'V');
};
$('#suchen').onclick = async () => {
  meld('Suche …', true);
  const r = await post('/anlage/suchen');
  if (r) {
    meld(r.fehler_suche || S.amps.filter((a) => a.ok).length + ' Amps verbunden', !r.fehler_suche);
  }
};
$('#idazu').onclick = async () => {
  if (await post('/anlage/ip', { amp: $('#ityp').value, ip: $('#iip').value.trim() })) {
    $('#iip').value = '';
    meld('Hinzugefügt, ich verbinde', true);
  }
};
const ende = async (z) => {
  meld('Beende …', true);
  const r = await post('/ende', { zurueck: z });
  if (!r) {
    return;
  }
  tot = true;
  document.body.replaceChildren(
    Object.assign(E('div', 'pan'), { style: 'max-width:560px;margin:12vh auto' }),
  );
  document.body.firstChild.append(
    E('h1', '', 'Programm beendet'),
    E(
      'p',
      '',
      r.offen.length
        ? 'Nicht zurückgestellt: ' + r.offen.join(', ') + '. Bitte am Gerät prüfen.'
        : z
          ? 'Alle Amps stehen wieder wie beim Programmstart.'
          : 'Alle Amps behalten ihren jetzigen Stand.',
    ),
    E('p', 's', 'Dieses Fenster kannst du schließen.'),
  );
};
$('#ende').onclick = SITE.quitNote
  ? () => meld(SITE.quitNote, true)
  : () =>
      dialog(
        'Programm beenden?',
        E('p', '', 'Die Amps spielen weiter. Beobachtung und Aufzeichnung hören auf.'),
        ['Alles auf den Stand vom Programmstart', () => ende(true)],
        ['Beenden, Stand behalten', () => ende(false), 'pri'],
      );
// ---------- Kopf, Navigation, Zugang ----------
$('#lage').onclick = () => (location.hash = 'uebersicht');
let tipp = null;
addEventListener(
  'pointerdown',
  (e) => {
    tipp = { x: e.clientX, y: e.clientY };
    ruhe = Date.now();
  },
  true,
);
addEventListener(
  'pointerup',
  (e) => {
    const w = tipp;
    tipp = null;
    if (frei || !S || !w || Math.hypot(e.clientX - w.x, e.clientY - w.y) > 8) {
      return;
    }
    const k = document
      .elementsFromPoint(e.clientX, e.clientY)
      .find((x) => x.matches('button:disabled,input:disabled'));
    if (k && k.id !== 'undo' && k.closest('#main')) {
      meld('Gesperrt: erst oben auf „Bedienen“ drücken', false, 2500);
      const f = $('#frei');
      f.classList.remove('hier');
      void f.offsetWidth;
      f.classList.add('hier');
    }
  },
  true,
); // Handy und Tablet: nach 2 Minuten ohne Beruehrung wieder sperren
let ruhe = Date.now();
if (FINGER) {
  setInterval(() => {
    if (frei && Date.now() - ruhe > 120000) {
      frei = false;
      merke('frei', 0);
      S && zeigen();
    }
  }, 5000);
}
$('#zsetup').onclick = () => (location.hash = 'setup');
$('#undo').onclick = () => post('/undo');
$('#frei').onclick = () => {
  ruhe = Date.now();
  frei = !frei;
  merke('frei', frei ? 1 : 0);
  S && zeigen();
};
$('#alles').onclick = () =>
  $('#alles').textContent.startsWith('Wieder')
    ? dialog(
        'Wieder öffnen?',
        E('p', 's', 'Es gehen die Ausgänge auf, die beim letzten „Alles stumm“ offen waren.'),
        ['Öffnen', () => post('/alles/stumm', { an: false }), 'pri'],
      )
    : dialog(
        'Alle Ausgänge stumm schalten?',
        E(
          'p',
          '',
          'Betroffen: ' +
            S.amps
              .filter((a) => a.ok)
              .map(nm)
              .join(', '),
        ),
        E('p', 's', 'Die ganze Anlage ist danach sofort still.'),
        ['Alles stumm', () => post('/alles/stumm', { an: true }), 'mute an'],
      );
const wo = () => {
  const h = decodeURIComponent(location.hash.slice(1));
  return /^(uebersicht|gruppen|setup|programm|amp\/.+)$/.test(h) ? h : 'uebersicht';
};
function nav() {
  const h = wo();
  const v = h.split('/')[0];
  for (const n of ['uebersicht', 'amp', 'gruppen', 'programm']) {
    $('#v-' + n).hidden = n !== v;
  }
  const f = $('#setup');
  f.hidden = v !== 'setup';
  $('#main').hidden = $('#undo').hidden = $('#frei').hidden = v === 'setup';
  if (v !== 'setup') {
    $('#undo').hidden = $('#frei').hidden = false;
  }
  $('#main').hidden = v === 'setup';
  if (v === 'setup' && !f.src) {
    f.src = SITE.setupUrl || '/setup';
  }
  for (const a of document.querySelectorAll('#nav a')) {
    decodeURIComponent(a.getAttribute('href').slice(1)) === h
      ? a.setAttribute('aria-current', 'page')
      : a.removeAttribute('aria-current');
  }
  if (v === 'programm') {
    dateien();
  }
  if (v !== 'gruppen') {
    teil = GV = null;
  }
  if (v !== 'amp') {
    AV = null;
  }
}
onhashchange = () => {
  nav();
  $('#main').scrollTop = 0;
  S && zeigen();
};
function setupAmp(a) {
  const f = $('#setup');
  const d = { amp: a.typ, ip: a.ip, name: a.name };
  location.hash = 'setup';
  let n = 0;
  const t = setInterval(() => {
    const w = f.contentWindow;
    if (w?.setupBereit?.()) {
      clearInterval(t);
      w.setupAmp(d);
    } else if (++n > 60) {
      clearInterval(t);
    }
  }, 100);
}
function zeigen() {
  S.amps.forEach((a) => {
    if (!a.K) {
      rechne(a);
    }
  });
  kopf();
  const h = wo();
  const v = h.split('/')[0];
  if (v === 'uebersicht') {
    uebersicht();
  } else if (v === 'amp') {
    ampAnsicht(h.slice(4));
  } else if (v === 'gruppen') {
    gruppen();
  } else if (v === 'programm') {
    programm();
  }
  txt($('#ver'), SITE.versionNote ? S.version + ' ' + SITE.versionNote : 'Version ' + S.version);
}
async function zugang() {
  try {
    const z = await (await fetch('/zugang')).json();
    $('#zugang').textContent = z.passwort ? 'Sperren oder Passwort …' : 'Passwort einrichten …';
    $('#zugang').dataset.pw = z.passwort ? 1 : '';
    const war = $('#zu').hidden;
    $('#zu').hidden = z.frei;
    $('#app').inert = !z.frei;
    if (!z.frei && war) {
      $('#dlg').close();
      $('#zupw').value = '';
      $('#zupw').focus();
    }
    return z.frei;
  } catch {
    return false;
  }
}
$('#zuform').onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch('/anmelden', {
    method: 'POST',
    headers: { 'X-Amp': '1' },
    body: JSON.stringify({ passwort: $('#zupw').value }),
  });
  const j = await r.json();
  $('#zufehl').textContent = j.fehler || '';
  if (!j.fehler) {
    await zugang();
    if ($('#setup').src) {
      $('#setup').contentWindow.location.reload();
    }
  }
};
$('#zugang').onclick = () => {
  const da = $('#zugang').dataset.pw;
  const a = E('input');
  const c = E('input');
  for (const [i, t] of [
    [a, 'Neues Passwort'],
    [c, 'Wiederholen'],
  ]) {
    i.type = 'password';
    i.autocomplete = 'new-password';
    i.placeholder = t;
    i.setAttribute('aria-label', t);
    i.style.width = '100%';
  }
  dialog(
    'Zugang',
    E(
      'p',
      's',
      'Ein Passwort für alle Techniker: Mit ihm ist alles erlaubt, ohne ist die ganze Oberfläche gesperrt. Vergessen? Datei daten/zugang.json löschen und neu starten. Bitte keins nehmen, das du anderswo benutzt.',
    ),
    a,
    c,
    ...(da
      ? [
          [
            'Jetzt sperren',
            async () => {
              await post('/abmelden');
              zugang();
            },
          ],
          [
            'Passwort entfernen',
            async () => {
              await post('/passwort', { neu: '' });
              zugang();
            },
          ],
        ]
      : []),
    [
      'Setzen',
      async () => {
        if (a.value !== c.value || !a.value) {
          meld('Beide Eingaben müssen gleich sein');
          return false;
        }
        if (!(await post('/passwort', { neu: a.value }))) {
          return false;
        }
        zugang();
        meld('Passwort gesetzt', true);
      },
      'pri',
    ],
  );
};
async function runde() {
  if (tot) {
    return;
  }
  const v = wo().split('/')[0];
  try {
    const c = new AbortController();
    const t = setTimeout(() => c.abort(), 2500);
    const r = await fetch('/stand', { signal: c.signal });
    clearTimeout(t);
    if (r.status === 401) {
      await zugang();
    } else {
      S = await r.json();
      weg = 0;
      zeigen();
    }
  } catch (e) {
    if (e instanceof TypeError && S && !/fetch|network|load/i.test(e.message)) {
      console.error(e);
    }
    if (++weg > 3) {
      $('#lage').replaceChildren(E('span', 'p x'), E('span', '', 'Das Programm antwortet nicht'));
      $('#lage').dataset.t = '';
      $('#lage').classList.add('er');
    }
  }
  setTimeout(runde, document.hidden ? 1000 : v === 'amp' ? 60 : v === 'setup' ? 500 : 120);
}
nav();
zugang();
runde();
