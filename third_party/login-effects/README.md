# Login motion references

The login scene is an original, dependency-free Canvas 2D implementation informed by three MIT-licensed projects:

- [`Rezmason/matrix`](https://github.com/Rezmason/matrix) — 3.8k stars on 2026-07-06; reference for layered digital-rain depth and trail compositing.
- [`hustcc/canvas-nest.js`](https://github.com/hustcc/canvas-nest.js) — 4.3k stars; reference for bounded Canvas geometry and pointer-local response.
- [`tsparticles/tsparticles`](https://github.com/tsparticles/tsparticles) — 8.9k stars; reference for particle budgets, visibility pausing, reduced-motion control and lifecycle cleanup.

No upstream runtime or source file is shipped. `static/login-effects.js` implements the scene specifically for QILIO with no CDN, React, WebGL or third-party JavaScript dependency.

Vanta.js was evaluated but not included: its own documentation estimates about 120KB compressed, mostly Three.js. That cost is not justified for the J4125/iPad target.
