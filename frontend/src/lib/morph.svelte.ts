/**
 * The character whose portrait morphs between the roster and their page (a shared
 * `view-transition-name: portrait`; layout.css, "Page transitions"). Set when a roster tile
 * is tapped and when a character's page opens, so the way back morphs too.
 */
export const morph = $state({ name: '' });
