// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
'use strict';
// Beispieldaten fuer die Webseite: beantwortet alle Anfragen der Oberflaeche im Browser. Kein Amp, kein Server.
(() => {
  const echt = window.fetch.bind(window);
  const kl = (x) => JSON.parse(JSON.stringify(x));
  const VORLAGE = __NEU__;
  if (window.parent !== window && window.parent.DEMO) {
    const D = window.parent.DEMO;
    window.DEMO = D;
    // Nachfrage ab 6 dB: gerechnet wird mit den Filterformeln der Setup-Seite
    window.fetch = async (u, o) => {
      if (u === '/live/setzen') {
        const d = JSON.parse(o.body);
        if (!d.ja) {
          const a = (await (await D('/live/doc', { method: 'POST', body: '{}' })).json()).doc;
          const b = d.preset;
          const h = [];
          b.kanaele.forEach((_, k) => {
            let m = [0, 0];
            let u = 99;
            for (const f of FQ) {
              const g = (x) =>
                ges(x, k) +
                20 *
                  Math.log10(
                    Math.hypot(...mul(gang(x.kanaele[k], f, 'CVR'), vorEq(x, k, f))) + 1e-9,
                  );
              const p = g(b) - g(a);
              if (p > m[0]) {
                m = [p, f];
              }
              u = Math.min(u, p);
            }
            if (m[0] > 6.01) {
              h.push(
                'Kanal ' +
                  (k + 1) +
                  ' wird ' +
                  Math.round(m[0]) +
                  ' dB lauter' +
                  (m[0] - u < 0.1
                    ? ''
                    : ' (bei ' +
                      (m[1] < 1000
                        ? Math.round(m[1]) + ' Hz'
                        : (m[1] / 1000).toFixed(1).replace('.', ',') + ' kHz') +
                      ')'),
              );
            }
          });
          if (h.length) {
            return new Response(JSON.stringify({ fehler: 'LAUTER|' + h.join('\n') }), {
              status: 400,
            });
          }
        }
      }
      return D(u, o, echt);
    };
    return;
  }
  const AMPS = [
    [
      'CVR',
      '10.10.0.21',
      'Main links',
      ['Top 12 L', 'Sub 18 L', 'Top 12 L', 'Sub 18 L'],
      'Top12 + Sub18',
    ],
    [
      'CVR',
      '10.10.0.22',
      'Main rechts',
      ['Top 12 R', 'Sub 18 R', 'Top 12 R', 'Sub 18 R'],
      'Top12 + Sub18',
    ],
    [
      'CVR',
      '10.10.0.23',
      'Seite und Bar',
      ['Side L', 'Side R', 'Bar L', 'Bar R'],
      'Top 8 Fullrange',
    ],
    ['IPD', '10.10.0.31', 'Delay', [,], 'Delay 8'],
    ['IPD', '10.10.0.32', 'Monitor 1+2', [,], 'Monitor 12'],
    ['IPD', '10.10.0.33', 'Monitor 3+4', [,], 'Monitor 12'],
  ];
  const flach = () => [100, 400, 1600, 6400].map((hz) => ({ hz, db: 0, q: 1.4 }));
  const z = [];
  const v = [];
  const log = [];
  const staende = {};
  let A;
  let G;
  let offen = null;
  const netz = false;
  let sperre = false;
  let nr = 0;
  let job = { nr: 0, fertig: true };
  A = AMPS.map(([typ, ip, name, n, preset], i) => {
    const K = typ === 'CVR' ? 4 : 2;
    const sub = [...Array(K)].map((_, k) => /^Sub/.test(n[k] || ''));
    const ist = {};
    for (let k = 0; k < K; k++) {
      ist['gain/' + k] = typ === 'CVR' ? -3 : -6;
      ist['mute/' + k] = 0;
    }
    return {
      ip,
      typ,
      name,
      preset,
      kanaele: K,
      id: typ + ' ' + ip,
      sub,
      leih: false,
      ist,
      warten: {},
      fehlt: i === 5,
      standby: false,
      dicht: true,
      eq_fremd: false,
      fremd: '',
      vorb: null,
      oeffnet: [],
      fehler: '',
      hinweis: [],
      eq_aus: '',
      wieder_offen: [],
      eq_neu: false,
      offen_s: 0,
      rate: typ === 'CVR' ? 43 : 36,
      ms: typ === 'CVR' ? 24 : 310,
      mess: {
        kanalname: typ === 'CVR' ? n : undefined,
        limit: sub.map((s) => (s ? 49 : 35)),
        peak: sub.map((s) => (s ? 139 : 98)),
        rms_ms: sub.map(() => 2000),
        amp_gain: sub.map(() => 37),
        weg: sub.map((s, k) => ({
          q: s
            ? [
                [0, 37, 0],
                [1, 37, 0],
              ]
            : [[i === 1 ? 1 : k % 2 && i === 2 ? 1 : 0, 37, 0]],
          sub: s,
        })),
        clip: ['ok', 'ok', 'ok', 'ok'],
        strom: [],
        schutz: false,
      },
      q: Array(K).fill(0),
      verlauf: [],
    };
  });
  const alle = (i) => A[i].sub.map((_, k) => A[i].id + '/' + k);
  const gr = (...i) => ({
    kanaele: i.flatMap(alle),
    seite: 'A',
    A: flach(),
    B: flach(),
    ein: true,
    gain: 0,
    balance: 0,
    basis: {},
  });
  G = { Main: gr(0, 1), Seite: gr(2), Delay: gr(3), Monitore: gr(4, 5) };
  G.Main.A[1] = { hz: 315, db: -3, q: 1.4 };
  G.Main.B = kl(G.Main.A);
  A[2].eaus = [true, true, false, false];
  const sag = (t) => {
    log.push([new Date().toLocaleTimeString('de-DE'), t]);
    log.splice(0, log.length - 30);
  };
  sag('Beispielanlage gestartet');
  const bild = () => JSON.stringify({ G, offen, I: A.map((a) => a.ist), X: A.map((a) => a.eaus) });
  const stell = (s) => {
    const x = JSON.parse(s);
    G = x.G;
    offen = x.offen;
    A.forEach((a, i) => {
      a.ist = x.I[i];
      a.eaus = x.X[i] || undefined;
    });
  };
  let mt = 0;
  let ma = '';
  const merk = (a) => {
    const n = performance.now();
    if (a !== ma || n - mt > 1500) {
      z.push(bild());
      z.splice(0, z.length - 60);
    }
    ma = a;
    mt = n;
    v.length = 0;
  };
  const amp = (id) => A.find((a) => a.id === id);
  const kan = (c) => {
    const m = c.match(/^(.*)\/(\d+)$/);
    return [amp(m[1]), +m[2]];
  };
  const vers = (g, a, k) => g.gain + (a.sub[k] ? Math.min(0, g.balance) : -Math.max(0, g.balance));
  function pegel(g, neu) {
    for (const c of g.kanaele) {
      const [a, k] = kan(c);
      if (a && !a.fehlt) {
        const b = a.ist['gain/' + k] - vers(g, a, k);
        const n = b + vers({ ...g, ...neu }, a, k);
        if (n > 0) {
          return 'Mehr geht nicht: ' + a.name + ' steht dann über 0 dB';
        }
      }
    }
    for (const c of g.kanaele) {
      const [a, k] = kan(c);
      if (a && !a.fehlt) {
        a.ist['gain/' + k] += vers({ ...g, ...neu }, a, k) - vers(g, a, k);
      }
    }
    Object.assign(g, neu);
  }
  let t0 = performance.now();
  function takt() {
    const n = performance.now();
    const dt = Math.min(1, (n - t0) / 1000);
    t0 = n;
    const T = n / 1000;
    const laut = 0.75 + 0.25 * Math.sin(T / 9);
    const kick = Math.exp(-((T * 2) % 1) * 5);
    const mus = 0.45 + 0.3 * Math.abs(Math.sin(T * 3.1)) + 0.25 * Math.random();
    A.forEach((a, i) => {
      const M = a.mess;
      const g = (k) =>
        a.standby || a.ist['mute/' + k]
          ? 0
          : 10 ** ((a.ist['gain/' + k] + (a.typ === 'CVR' ? 3 : 6)) / 20);
      const p = a.sub.map(
        (s, k) => (s ? 0.15 + 0.85 * kick : mus) * laut * (1 + 0.04 * Math.sin(T * 7 + k + i)),
      );
      M.temp =
        a.typ === 'CVR'
          ? a.sub.map((_, k) => 48 + (k % 2) * 3 + i * 2 + 2 * Math.sin(T / 200))
          : [];
      if (a.typ === 'CVR') {
        M.ein = [0.62 * mus * laut, 0.6 * mus * laut, 0, 0];
        M.aus = p.map((x, k) => x * g(k) * (a.sub[k] ? 84 : i === 2 ? 17 : 27));
        M.red = M.aus.map((u, k) => {
          const s = M.peak[k] / Math.SQRT2;
          return u > s * 0.8 ? Math.min(3, (u / s - 0.8) * 9) : 0;
        });
        a.q = a.q.map((x, k) => x + (M.aus[k] ** 2 * 0.5 - x) * (1 - Math.exp(-dt / 30)));
        if (!a.warm) {
          a.warm = 1;
          a.q = M.aus.map((u, k) => (a.sub[k] ? 26 : i === 2 ? 9 : 14) ** 2);
        }
        M.dauer = a.q.map(Math.sqrt);
      } else {
        const d = (x) => (x > 0 ? Math.round(20 * Math.log10(x)) : -100);
        M.ein = p.map((x) => d(x * 1.6));
        M.aus = p.map((x, k) => (g(k) ? d(x * g(k) * 1.9) : -100));
        M.red = [0, 0];
      }
      const t = Math.floor(Date.now() / 5000);
      if (!a.verlauf.length) {
        for (let j = 360; j > 0; j--) {
          const w = 0.7 + 0.25 * Math.sin(j / 23) + 0.12 * Math.random();
          a.verlauf.push({
            t: t - j,
            aus: a.sub.map((s) =>
              a.typ === 'IPD' ? Math.round(-4 + 8 * w) : (s ? 80 : i === 2 ? 16 : 26) * w,
            ),
            dauer:
              a.typ === 'IPD'
                ? []
                : a.sub.map((s) => (s ? 28 : i === 2 ? 9 : 14) * (0.6 + 0.4 * w)),
            red: a.sub.map((s) => (s && w > 0.98 ? (w - 0.98) * 25 : 0)),
            temp: a.typ === 'CVR' ? 50 + i * 2 + (360 - j) / 90 : null,
          });
        }
      }
      const l = a.verlauf[a.verlauf.length - 1];
      if (l.t < t) {
        a.verlauf.push({
          t,
          aus: M.aus.map((x) => Math.max(-48, x)),
          dauer: [...(M.dauer || [])],
          red: [...M.red],
          temp: a.typ === 'CVR' ? M.temp[1] : null,
        });
      }
    });
  }
  function live() {
    if (!L) {
      return { aktiv: false };
    }
    takt();
    const M = L.a.mess;
    const s = JSON.stringify(doc(L.a));
    if (s !== L.b) {
      L.b = s;
      L.nr++;
    }
    return {
      aktiv: true,
      ip: L.a.ip,
      nr: L.nr,
      preset: 1,
      alter: 0,
      fehler: '',
      mess: {
        netzteil_c: 44,
        eingang_v: M.ein,
        ausgang_v: M.aus,
        ausgang_a: M.aus.map((x) => x / 8),
        begrenzung_db: M.red,
        temperatur_c: M.temp,
        zustand: M.aus.map(() => 'normal'),
      },
    };
  }
  const AUS = 'Das geht nur mit einem echten Amp. Hier auf der Webseite siehst du Beispieldaten.';
  function preset(typ, name) {
    const d = kl(VORLAGE[typ]);
    d.name = name;
    d.kanaele.forEach((k) => (k.ein.aus = false));
    const C = [
      [
        'Top 12',
        95,
        0,
        [
          [210, -3, 1.4],
          [1250, -2.5, 2],
          [3400, 2, 1.2],
        ],
      ],
      [
        'Sub 18',
        32,
        95,
        [
          [42, 3, 1.8],
          [74, -2, 2.5],
        ],
      ],
    ];
    d.kanaele.forEach((k, i) => {
      const [n, h, t, e] = C[typ === 'CVR' ? i % 2 : 0];
      k.name = n;
      k.hp.an = !!h;
      k.hp.hz = h || 20;
      if (t) {
        k.lp.an = true;
        k.lp.hz = t;
      }
      e.forEach(([hz, db, q], j) => Object.assign(k.eq[j], { an: true, hz, db, q }));
    });
    return d;
  }
  const PL = {
    CVR: ['Top12 + Sub18', 'Top 8 Fullrange', 'Monitor 12', 'Top12 + Sub18 laut'],
    IPD: ['Delay 8', 'Monitor 12', 'Top 12'],
  };
  const BOX = { Top12_95: 0, Sub18_95: 1, Top8_FR: 0, Monitor12: 0 };
  let L = null;
  const quellen = (a, i) => (a.typ === 'CVR' ? a.mess.weg[i].q.map((q) => q[0]) : [i]);
  function matrix(a) {
    if (a.typ === 'CVR' && !a.doc.mx) {
      a.doc.kanaele.forEach((k, i) =>
        k.mix.forEach((m, q) => {
          m.an = quellen(a, i).includes(q);
          m.db = 0;
        }),
      );
      Object.defineProperty(a.doc, 'mx', { value: 1 });
    }
  }
  // Der Gruppen-EQ belegt die letzten vier Baender des Eingangs-EQ. Umgekehrt landen Aenderungen aus dem Setup wieder in der Gruppe.
  const gruppeVon = (a, q) =>
    Object.values(G).find((g) =>
      g.kanaele.some((c) => {
        const [b, k] = kan(c);
        return b === a && quellen(a, k).includes(q);
      }),
    );
  function eqRein(a) {
    a.doc.kanaele.forEach((k, q) => {
      const g = gruppeVon(a, q);
      if (!g) {
        return;
      }
      const b = g[g.seite];
      const n = k.ein.eq.length - 4;
      b.forEach((x, i) => {
        const z = k.ein.eq[n + i];
        if (!z || (!x.db && !z.gr)) {
          return;
        }
        Object.assign(z, { an: true, typ: 'Glocke', hz: x.hz, db: g.ein ? x.db : 0, q: x.q });
        Object.defineProperty(z, 'gr', { value: 1, configurable: true });
      });
    });
  }
  function eqRaus(a, d) {
    a.doc.kanaele.forEach((k, q) => {
      const g = gruppeVon(a, q);
      if (!g || !g.ein) {
        return;
      }
      const n = k.ein.eq.length - 4;
      g[g.seite].forEach((x, i) => {
        const z = d.kanaele[q].ein.eq[n + i];
        const alt = k.ein.eq[n + i];
        if (z && JSON.stringify(z) !== JSON.stringify(alt)) {
          Object.assign(x, { hz: Math.round(z.hz), db: z.an ? z.db : 0, q: z.q });
        }
      });
    });
  }
  const doc = (a) => {
    a.doc = a.doc || preset(a.typ, a.preset);
    a.doc.kanaele.forEach((k, i) => {
      k.offen = !a.ist['mute/' + i];
      if (a.typ === 'CVR') {
        k.volume = a.ist['gain/' + i];
      } else {
        k.gain = a.ist['gain/' + i];
      }
      k.ein.aus = !!a.eaus?.[i];
    });
    matrix(a);
    if (a.eaus && !a.doc.af) {
      Object.defineProperty(a.doc, 'af', { value: 1 });
      Object.assign(a.doc.kanaele[0].ein.eq[0], {
        an: true,
        typ: 'Glocke',
        hz: 160,
        db: -4,
        q: 1.2,
      });
    }
    eqRein(a);
    return a.doc;
  };
  const rein = (a, d, mute) => {
    if (a.doc) {
      eqRaus(a, d);
    }
    a.doc = kl(d);
    Object.defineProperty(a.doc, 'mx', { value: 1 });
    Object.defineProperty(a.doc, 'af', { value: 1 });
    a.eaus = a.doc.kanaele.map((k) => !!k.ein.aus);
    if (a.typ === 'CVR') {
      a.mess.weg = a.doc.kanaele.map((k, i) => ({
        q: k.mix.flatMap((m, q) => (m.an ? [[q, 37 + m.db, m.db]] : [])),
        sub: !!(k.lp.an && k.lp.hz < 400),
      }));
    }
    a.doc.kanaele.forEach((k, i) => {
      a.ist['gain/' + i] = a.typ === 'CVR' ? k.volume : k.gain;
      if (mute) {
        a.ist['mute/' + i] = k.offen ? 0 : 1;
      }
    });
    if (a.typ === 'CVR') {
      a.mess.kanalname = a.doc.kanaele.map((k) => k.name);
    }
  };
  const wecken = (a, an) => {
    if (an === !a.standby) {
      return [];
    }
    const m = a.sub.map((_, k) => 'mute/' + k);
    if (!an) {
      a.vor = m.map((p) => a.ist[p]);
      m.forEach((p) => (a.ist[p] = 1));
      a.oeffnet = a.vor.flatMap((x, k) => (x ? [] : [k + 1]));
    } else {
      (a.vor || []).forEach((x, k) => (a.ist[m[k]] = x));
      a.oeffnet = [];
    }
    a.standby = !an;
    sag(a.name + ': ' + (an ? 'eingeschaltet' : 'Standby'));
    return an ? m.flatMap((p, k) => (a.ist[p] ? [] : [k + 1])) : [];
  };
  const ldoc = () => ({
    nr: L.nr,
    preset: 1,
    doc: kl(doc(L.a)),
    anfang: L.anf,
    ip: L.a.ip,
    name: L.a.name,
    sicherung: 'Beispiel',
    vorher_geaendert: false,
  });
  function ampauftrag(w, d) {
    const a = A.find((x) => x.ip === d.ip);
    if (w === '/amps') {
      return {
        amps: A.filter((x) => !x.fehlt).map((x) => ({ amp: x.typ, ip: x.ip, name: x.name })),
      };
    }
    if (!a || a.fehlt) {
      return null;
    }
    const auf = () => a.sub.map((_, k) => !a.ist['mute/' + k]);
    const fertig = (x) => ({
      geprueft: a.typ === 'CVR' ? 412 : 198,
      geschrieben: 37,
      offen: auf(),
      sicherung: '',
      warnungen: [],
      ...x,
    });
    a.pl = a.pl || [...Array(a.typ === 'CVR' ? 40 : 100)].map((_, i) => PL[a.typ][i] || '');
    switch (w) {
      case '/amp/lesen':
        return { preset: { ...kl(doc(a)), name: a.preset.replace(' (vom PC)', '') } };
      case '/amp/namen':
        return { namen: a.pl };
      case '/amp/platz': {
        a.preset = a.pl[d.platz - 1];
        rein(a, preset(a.typ, a.preset));
        a.sub.forEach((_, k) => (a.ist['mute/' + k] = 1));
        sag(a.name + ': Preset „' + a.preset + '“ geladen');
        return { preset: kl(doc(a)) };
      }
      case '/amp/senden':
        rein(a, d.preset, d.mute === 'preset');
        if (d.mute === 'stumm') {
          a.sub.forEach((_, k) => (a.ist['mute/' + k] = 1));
        }
        a.preset = d.preset.name + ' (vom PC)';
        sag(a.name + ': Preset übertragen');
        return fertig();
      case '/amp/speichern':
        rein(a, d.preset);
        a.pl[d.platz - 1] = a.preset = d.name;
        a.sub.forEach((_, k) => (a.ist['mute/' + k] = 1));
        return fertig({ platz: d.platz, name: d.name });
      case '/amp/geraet':
        if (d.name != null) {
          a.name = d.name;
        }
        if (d.sperre != null) {
          a.sperre = d.sperre;
        }
        return { name: a.name, sperre: a.typ === 'CVR' ? !!a.sperre : null, an: !a.standby };
      case '/amp/strom': {
        const x = d.an == null ? [] : wecken(a, d.an);
        return { an: !a.standby, auf: x };
      }
    }
    return null;
  }
  function post(u, d) {
    const g = G[d.gruppe];
    switch (u) {
      case '/setzen': {
        const a = amp(d.amp);
        merk(d.amp + d.p);
        a.ist[d.p] = d.wert;
        if (offen) {
          offen = offen.filter((x) => x !== d.amp + '|' + d.p);
        }
        if (offen && !offen.length) {
          offen = null;
        }
        sag(
          a.name +
            ' ' +
            d.p
              .replace('mute/', 'Mute ')
              .replace('gain/', 'Pegel ')
              .replace(/\d$/, (x) => +x + 1) +
            ' = ' +
            d.wert,
        );
        return;
      }
      case '/gruppe/gain':
        merk('g' + d.gruppe);
        return pegel(g, { gain: d.wert });
      case '/gruppe/balance':
        merk('b' + d.gruppe);
        return pegel(g, { balance: d.wert });
      case '/gruppe/mute':
        merk('m' + performance.now());
        for (const c of g.kanaele) {
          const [a, k] = kan(c);
          if (a && !a.fehlt) {
            a.ist['mute/' + k] = d.an ? 1 : 0;
          }
        }
        offen = null;
        sag(d.gruppe + ': ' + (d.an ? 'stumm' : 'offen'));
        return;
      case '/gruppe/eq':
        merk('e' + d.gruppe + d.band);
        if (d.seite) {
          g.seite = d.seite;
        }
        if (d.kopie) {
          g[g.seite === 'A' ? 'B' : 'A'] = kl(g[g.seite]);
        }
        if ('ein' in d) {
          g.ein = d.ein;
        }
        if (d.flach) {
          g[g.seite] = flach();
        }
        if ('band' in d) {
          for (const k of ['hz', 'db', 'q']) {
            if (k in d) {
              g[g.seite][d.band][k] = d[k];
            }
          }
        }
        {
          const O = (x) =>
            x.kanaele.flatMap((c) => {
              const [a, k] = kan(c);
              return a ? (a.typ === 'CVR' ? a.mess.weg[k].q.map((q) => a.id + q[0]) : [c]) : [];
            });
          const da = [g];
          for (let i = 0; i < da.length; i++) {
            const o = O(da[i]);
            for (const n in G) {
              if (!da.includes(G[n]) && O(G[n]).some((x) => o.includes(x))) {
                da.push(G[n]);
              }
            }
          }
          da.slice(1).forEach((x) => {
            for (const f of ['A', 'B', 'seite', 'ein']) {
              x[f] = kl(g[f]);
            }
          });
        }
        return;
      case '/gruppe/eingang':
        merk('ei' + performance.now());
        for (const c of g.kanaele) {
          const [a, k] = kan(c);
          if (a?.eaus) {
            for (const q of quellen(a, k)) {
              a.eaus[q] = false;
            }
          }
        }
        sag(d.gruppe + ': Eingangs-EQ eingeschaltet');
        return;
      case '/gruppen': {
        merk('t');
        const n = {};
        for (const k in d.gruppen) {
          n[k] = { ...(G[k] ? kl(G[k]) : gr()), kanaele: d.gruppen[k] };
        }
        G = n;
        return;
      }
      case '/alles/stumm':
        merk('a' + performance.now());
        if (d.an) {
          const alt = offen;
          offen = [];
          A.forEach((a) => {
            for (const p in a.ist) {
              if (p.startsWith('mute')) {
                if (!a.ist[p]) {
                  offen.push(a.id + '|' + p);
                }
                a.ist[p] = 1;
              }
            }
          });
          if (!offen.length && alt) {
            offen = alt;
          }
        } else {
          (offen || []).forEach((x) => {
            const [i, p] = x.split('|');
            amp(i).ist[p] = 0;
          });
          offen = null;
        }
        sag(d.an ? 'Alles stumm' : 'Wieder an');
        return;
      case '/undo':
        if (!z.length) {
          return 'nichts zum Zurücknehmen';
        }
        v.push(bild());
        stell(z.pop());
        ma = '';
        sag('Zurückgenommen');
        return;
      case '/power':
        wecken(amp(d.amp), d.an);
        return;
      case '/sperre':
        sperre = d.an;
        return;
      case '/netz':
        return AUS;
      case '/stand/speichern':
        if (!d.name) {
          return 'Bitte einen Namen eingeben';
        }
        staende[d.name] = bild();
        return;
      case '/stand/laden':
        merk('s');
        stell(staende[d.name]);
        return;
      case '/anlage/suchen':
        return;
      case '/anlage/weg': {
        const a = amp(d.amp);
        A = A.filter((x) => x !== a);
        for (const n in G) {
          G[n].kanaele = G[n].kanaele.filter((c) => !c.startsWith(a.id + '/'));
        }
        return;
      }
      case '/nachsenden':
      case '/abmelden':
        return;
      case '/live/ende':
        L = null;
        return;
    }
    return AUS;
  }
  window.DEMO = async (u, o, ec = echt) => {
    u = String(u);
    if (/^(feedback\.php|index\.html|https?:)/.test(u)) {
      return ec(u, o);
    }
    const J = (x, s = 200) =>
      new Response(JSON.stringify(x), {
        status: s,
        headers: { 'Content-Type': 'application/json' },
      });
    const w = u.split('?')[0];
    if (o?.method === 'POST') {
      const d = JSON.parse(o.body || '{}');
      if (w === '/stand/vergleich') {
        return J({
          zeilen:
            staende[d.name] === bild()
              ? []
              : ['Pegel, Mute oder EQ weichen vom gemerkten Stand ab'],
        });
      }
      if (w === '/pruefen') {
        return J({ ok: true });
      }
      if (w === '/neu') {
        return J({ preset: kl(VORLAGE[d.amp || 'CVR']) });
      }
      if (w.startsWith('/amp/') || w === '/amps') {
        const e = L && L.a.ip === d.ip ? null : ampauftrag(w, d);
        job = {
          nr: ++nr,
          fertig: true,
          text: 'Beispiel',
          anteil: 1,
          ...(e
            ? { ergebnis: e }
            : {
                fehler:
                  L && L.a.ip === d.ip
                    ? 'Dieser Amp ist gerade live im Setup. Bitte erst Live beenden.'
                    : AUS,
              }),
        };
        return J({ nr });
      }
      if (w === '/live/start') {
        const a = A.find((x) => x.ip === d.ip);
        if (a.standby) {
          return J({ fehler: 'Der Amp ist im Standby' }, 400);
        }
        L = { a, nr: 1, b: '' };
        L.anf = kl(doc(a));
        L.b = JSON.stringify(L.anf);
        return J(ldoc());
      }
      if (w === '/live/doc') {
        return L ? J(ldoc()) : J({ fehler: 'Live ist beendet' }, 400);
      }
      if (w === '/live/setzen') {
        if (!L) {
          return J({ fehler: 'Live ist beendet' }, 400);
        }
        rein(L.a, d.preset, true);
        L.b = JSON.stringify(doc(L.a));
        return J({ nr: ++L.nr });
      }
      if (w === '/bib/laden') {
        const n = d.pfad.split('/').pop().replace('.json', '');
        const c = d.fuer || 'CVR';
        if (d.pfad.startsWith('Boxen/')) {
          const k = preset(c, n).kanaele[c === 'CVR' ? BOX[n] : 0];
          k.name = n;
          if (n === 'Top8_FR') {
            k.hp.hz = 70;
          }
          return J({ art: 'daten', teil: 'kanal', amp: c, name: n, daten: k });
        }
        return J({ preset: preset('CVR', n) });
      }
      const f = post(w, d);
      return J(f ? { fehler: f } : { ok: true }, f ? 400 : 200);
    }
    if (w === '/stand') {
      takt();
      A.forEach((a) => {
        if (a.typ === 'CVR') {
          a.mess.ein_aus = (a.eaus || []).map((x, q) =>
            !x || !a.mess.weg.some((w) => w.q.some((y) => y[0] === q))
              ? null
              : doc(a)
                  .kanaele[q].ein.eq.filter((b) => b.an && b.db && !b.gr)
                  .map((b) => ({ hz: b.hz, db: b.db, art: '' })),
          );
        }
      });
      return J({
        version: 'Entwurf __V__',
        amps: A.map(({ q, verlauf, warm, fehlt, ...a }) => ({
          ...a,
          fehler: fehlt ? 'keine Antwort' : '',
          alter_ms: fehlt ? 60000 : 40,
        })),
        regie: {
          gruppen: G,
          log,
          zurueck: z.length,
          vor: v.length,
          staende: Object.keys(staende),
          sperre,
          alles_stumm: !!offen,
        },
        sucht: false,
        fehler: '',
        ohne_ipd: false,
        adresse: [],
        netz,
      });
    }
    if (w === '/verlauf') {
      return J({
        punkte: (amp(decodeURIComponent(u.split('amp=')[1])) || { verlauf: [] }).verlauf,
      });
    }
    return J(
      w === '/zugang'
        ? { passwort: false, frei: true }
        : w === '/auftrag'
          ? job
          : w === '/bib'
            ? {
                version: '__V__',
                dateien: [
                  ...Object.keys(BOX).map((n) => 'Boxen/' + n + '.json'),
                  'Kombis/Top12 + Sub18',
                ].map((pfad) => ({ pfad, zeit: 'Beispiel' })),
                sicherungen: [],
              }
            : w === '/live'
              ? live()
              : w === '/dateien'
                ? []
                : {},
    );
  };
  window.fetch = (u, o) => window.DEMO(u, o);
})();
