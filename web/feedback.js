// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Feedback form of the public demo page; loaded after ui/console.js.
const FK = 'amp-feedback-1';
let fb = { n: '', d: '', l: [] };
try {
  const x = JSON.parse(localStorage.getItem(FK));
  if (x && Array.isArray(x.l)) {
    fb = x;
    fb.l = x.l.filter((y) => y.e === SITE.version);
  }
} catch {}
const fsave = () => merke(FK, JSON.stringify(fb));
const fview = () => {
  const v = wo().split('/')[0];
  return v === 'amp'
    ? 'Einzelner Amp'
    : v === 'uebersicht'
      ? 'Übersicht'
      : v[0].toUpperCase() + v.slice(1);
};
const fdraw = () =>
  $('#fl').replaceChildren(
    ...(fb.l.length
      ? [
          E('h2', '', 'Schon geschickt'),
          ...fb.l.flatMap((x) => [E('div', 's', x.a + ', ' + x.w + ', ' + x.v), E('p', '', x.t)]),
        ]
      : []),
  );
$('#fb').onclick = () => {
  $('#fn').value = fb.n;
  $('#ft').value = fb.d;
  $('#fv').textContent = fview();
  $('#fm').textContent = '';
  fdraw();
  $('#fd').showModal();
  $('#ft').focus();
};
$('#fx').onclick = () => $('#fd').close();
$('#fn').oninput = (e) => {
  fb.n = e.target.value.trim();
  fsave();
};
$('#ft').oninput = (e) => {
  fb.d = e.target.value;
  fsave();
};
$('#ff').onsubmit = async (e) => {
  e.preventDefault();
  const t = $('#ft').value.trim();
  const b = $('#fgo');
  const m = $('#fm');
  if (!t) {
    return $('#ft').focus();
  }
  const x = {
    n: fb.n,
    a: $('#fa').value,
    w: $('#fw').value,
    t,
    v: fview(),
    e: SITE.version,
    website: $('#fz').value,
  };
  b.disabled = true;
  m.textContent = 'Wird geschickt';
  try {
    const r = await fetch('feedback.php', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(x),
    });
    if (!r.ok || (await r.text()).trim() !== 'ok') {
      throw 0;
    }
    fb.l.unshift({ a: x.a, w: x.w, t, v: x.v, e: x.e });
    fb.d = $('#ft').value = '';
    fsave();
    fdraw();
    m.textContent = 'Danke, ist angekommen.';
  } catch {
    m.textContent = 'Hat nicht geklappt. Dein Text bleibt stehen, versuch es gleich noch mal.';
  }
  b.disabled = false;
};
