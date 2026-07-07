# Magic UI component adaptations

The management UI studies the interaction principles from the following Magic UI components:

- `animated-grid-pattern.tsx`: low-opacity structural background grid;
- `particles.tsx`: bounded particle counts and visibility-aware animation;
- `border-beam.tsx`: restrained path-travel timing.

The upstream source snapshots in `source/` came from
[`magicuidesign/magicui`](https://github.com/magicuidesign/magicui) `main` on
2026-07-05. Magic UI is MIT licensed; its license is preserved in
`LICENSE.md`. No React runtime code is shipped. The production layer is an
original framework-free vector-field implementation in `static/effects.js`,
with reduced-motion, pause, visibility and low-power fallbacks.
