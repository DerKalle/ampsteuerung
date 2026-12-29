// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Puts the cards of the selected channel on the page.

import { $ } from '../shared/dom.js';
import { channelCard, inputLevelCard } from './channel-card.js';
import { editor, onRedraw } from './editor.js';
import { forgetFields } from './fields.js';
import { crossoverCard, eqCard } from './filter-cards.js';
import { inputCard } from './input-card.js';
import { limiterCard } from './limiter-card.js';
import { build } from './ui.js';

onRedraw(() => {
  forgetFields();
  const column = build(
    'div',
    { style: 'display:grid;gap:12px;align-content:start' },
    crossoverCard(),
    channelCard(),
    inputCard(),
    limiterCard(),
    editor.side === 'input' ? inputLevelCard() : null,
  );
  $('#cards').replaceChildren(eqCard(), column);
});
