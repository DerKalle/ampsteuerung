// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Complex numbers as pairs [real, imaginary].

export const ONE = [1, 0];

export const add = (a, b) => [a[0] + b[0], a[1] + b[1]];
export const scale = (a, factor) => [a[0] * factor, a[1] * factor];
export const multiply = (a, b) => [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]];
export const conjugate = (a) => [a[0], -a[1]];
export const magnitude = (a) => Math.hypot(...a);
export const phase = (a) => Math.atan2(a[1], a[0]);
export const rotation = (angle) => [Math.cos(angle), Math.sin(angle)];

export function divide(a, b) {
  const square = b[0] ** 2 + b[1] ** 2 || 1e-30;
  return [(a[0] * b[0] + a[1] * b[1]) / square, (a[1] * b[0] - a[0] * b[1]) / square];
}

/** Polynomial with real coefficients (highest power first) at a complex point. */
export function polynomial(coefficients, point) {
  return coefficients.reduce((sum, c) => add(multiply(sum, point), [c, 0]), [0, 0]);
}

export const decibelsOf = (a) => 20 * Math.log10(magnitude(a) + 1e-9);
