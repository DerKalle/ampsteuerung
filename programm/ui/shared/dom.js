// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Small helpers for building and updating the page.

export const $ = (selector) => document.querySelector(selector);

export function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

export function button(label, onClick, className) {
  const node = element('button', className || '', label);
  node.onclick = onClick;
  return node;
}

export const spacer = () => element('span', 'spacer');

/** Joins the children in one flex row. */
export function row(...children) {
  const node = element('div', 'row');
  node.append(...children);
  return node;
}

// The page is refreshed up to 16 times per second: only touch the DOM when something changed.
export function setText(node, text) {
  if (node.textContent !== text) {
    node.textContent = text;
  }
}

export function setClass(node, className) {
  if (node.className !== className) {
    node.className = className;
  }
}

/** Runs `rebuild` only if `signature` differs from the last call for this node. */
export function rebuildIfChanged(node, signature, rebuild) {
  if (node.dataset.signature !== signature) {
    node.dataset.signature = signature;
    rebuild();
  }
}

export function remember(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Private windows may refuse storage. The setting then lasts until the page is closed.
  }
}

export function recall(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
