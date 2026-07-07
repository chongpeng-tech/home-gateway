#!/usr/bin/env python3
"""Build one tiny SVG sprite from the vendored Lucide icon subset."""

from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "third_party" / "lucide" / "icons"
OUTPUT = ROOT / "static" / "icons.svg"


def main() -> None:
    symbols = []
    for path in sorted(SOURCE.glob("*.svg")):
        root = ET.parse(path).getroot()
        view_box = root.attrib.get("viewBox", "0 0 24 24")
        children = "".join(ET.tostring(child, encoding="unicode") for child in root)
        children = children.replace(' xmlns="http://www.w3.org/2000/svg"', "")
        symbols.append(f'<symbol id="icon-{path.stem}" viewBox="{view_box}">{children}</symbol>')
    payload = '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(symbols) + "</svg>\n"
    OUTPUT.write_text(payload, encoding="utf-8")
    print(f"built {OUTPUT.name} with {len(symbols)} icons ({len(payload)} bytes)")


if __name__ == "__main__":
    main()
