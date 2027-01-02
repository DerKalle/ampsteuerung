// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Notes that must stay visible while a dialog is open.

/**
 * Shows a node with the attribute popover="manual" above everything else, also above an open
 * dialog. Setting `hidden` hides it again. Browsers without popovers show it below the dialog.
 */
export function showOnTop(node) {
  node.hidden = false;
  if (!node.showPopover) {
    return;
  }
  if (node.matches(':popover-open')) {
    node.hidePopover(); // Shown again below, so that it gets above a dialog opened meanwhile
  }
  node.showPopover();
}
