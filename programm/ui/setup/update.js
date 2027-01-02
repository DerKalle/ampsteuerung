// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Brings elements up to date without replacing them. A replaced element would lose the focus,
// a half-typed number, or the click of somebody who is just pressing it.

/**
 * Attributes, properties and handlers each element was built with. What is set after build() is
 * not in here and would get lost with the next update.
 */
const attributesOf = new WeakMap();
/** The text that the page last wrote into a field. */
const writtenTexts = new WeakMap();

// From now on the text is no draft: the handler of the field takes it over or refuses it
document.addEventListener('change', (event) => writtenTexts.delete(event.target), true);

/** True while somebody is typing something that no handler knows yet. */
const isDraft = (input) =>
  input === document.activeElement &&
  writtenTexts.has(input) &&
  input.value !== writtenTexts.get(input);

/** Shows a text in a field, but never over what is being typed. */
export function showText(input, text) {
  if (!isDraft(input) && input.value !== text) {
    input.value = text;
  }
  writtenTexts.set(input, text);
}

function setAttribute(node, name, value) {
  if (name === 'class') {
    node.className = value;
  } else if (name.startsWith('on') || name in node) {
    node[name] = value;
  } else {
    node.setAttribute(name, value);
  }
}

/** For new elements. */
export function setAttributes(node, attributes) {
  for (const [name, value] of Object.entries(attributes)) {
    setAttribute(node, name, value);
  }
  attributesOf.set(node, attributes);
}

/** Only elements that have the same attributes, with other values, can take over from another. */
function isSameKind(node, next) {
  const before = attributesOf.get(node);
  const after = attributesOf.get(next);
  return (
    node.nodeName === next.nodeName &&
    node.id === next.id &&
    node.type === next.type &&
    String(before && Object.keys(before)) === String(after && Object.keys(after))
  );
}

function updateNode(node, next) {
  if (node.nodeType === Node.TEXT_NODE) {
    if (node.data !== next.data) {
      node.data = next.data;
    }
    return;
  }
  const { value, ...attributes } = attributesOf.get(next) || {};
  for (const [name, content] of Object.entries(attributes)) {
    // Setting even the same value can close a list that is open
    if (node[name] !== content) {
      setAttribute(node, name, content);
    }
  }
  if (node.nodeName === 'INPUT' && value !== undefined) {
    showText(node, value);
  } else if (value !== undefined) {
    node.value = value;
  }
  updateChildren(node, ...next.childNodes);
}

/** Like replaceChildren, but elements that are still needed stay and only change. */
export function updateChildren(parent, ...children) {
  children.forEach((next, i) => {
    const node = parent.childNodes[i];
    if (!node) {
      parent.append(next);
    } else if (isSameKind(node, next)) {
      updateNode(node, next);
    } else {
      node.replaceWith(next);
    }
  });
  while (parent.childNodes.length > children.length) {
    parent.lastChild.remove();
  }
}
