# Lucide icon subset

- Source: <https://github.com/lucide-icons/lucide>
- Vendored commit: `35d535a4772079a360e932c608d6f7ba103f0b26` (2026-07-02)
- License: ISC, with Feather-derived icons covered by the bundled MIT notice; see `LICENSE`.

Only the SVG files used by the management interface are retained. Run
`python3 tools/build_icon_sprite.py` to rebuild `static/icons.svg`. The browser
loads one local sprite and no JavaScript icon package, keeping the J4125 server
and iPad client lightweight.
