// SPDX-License-Identifier: GPL-3.0-or-later
// Names in the order a person expects. One collator each, made once: a string's own
// localeCompare makes its way to one at every comparison, some 90,000 times for a list of
// 7,000 albums (decision 0094).

/** Capitals and accents aside. */
export const nameOrder = new Intl.Collator(undefined, { sensitivity: 'base' }).compare;
/** The same, with numbers in their order: CD 2 before CD 10. */
export const numberOrder = new Intl.Collator(undefined, { sensitivity: 'base', numeric: true }).compare;
/** As written. */
export const textOrder = new Intl.Collator().compare;
