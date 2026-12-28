#!/usr/bin/env python3
"""Post-process yoshi389111/github-profile-3d-contrib SVGs into Monochrome Noir Editorial Telemetry cards."""

from __future__ import annotations

import pathlib
import re
import sys
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

THEMES = {
    "dark": {
        "card_bg": "#111318",
        "header_bg": "#161920",
        "border": "#272b33",
        "tick": "#5c6573",
        "title": "#e6edf3",
        "muted": "#7a8494",
        "dot": "#e6edf3",
        "grid_dot": "#9aa4b2",
        "grid_opacity": "0.10",
        "donut_palette": [
            "#e6edf3",
            "#b4bcc8",
            "#7e8896",
            "#555e6b",
            "#373e48",
            "#242930",
        ],
    },
    "light": {
        "card_bg": "#f6f8fa",
        "header_bg": "#eef1f5",
        "border": "#d0d7de",
        "tick": "#8c959f",
        "title": "#1f2328",
        "muted": "#57606a",
        "dot": "#24292f",
        "grid_dot": "#57606a",
        "grid_opacity": "0.10",
        "donut_palette": [
            "#1f2328",
            "#424a53",
            "#656d76",
            "#8c959f",
            "#afb8c1",
            "#d0d7de",
        ],
    },
}

HEADER_HEIGHT = 56
ORIG_WIDTH = 1280
ORIG_HEIGHT = 850
NEW_HEIGHT = ORIG_HEIGHT + HEADER_HEIGHT


def qname(tag: str) -> str:
    return f"{{{SVG_NS}}}{tag}"


def detect_theme(path: pathlib.Path, root: ET.Element) -> str:
    name = path.name.lower()
    if "light" in name:
        return "light"
    if "dark" in name:
        return "dark"
    style_el = root.find(qname("style"))
    if style_el is not None and style_el.text and "#ffffff" in style_el.text.lower():
        return "light"
    return "dark"


def extract_int(text: str | None) -> int | None:
    if not text:
        return None
    m = re.search(r"\d+", text.strip())
    return int(m.group(0)) if m else None


def remap_donut_and_legend(root: ET.Element, palette: list[str]) -> None:
    """Remap language donut slices and legend swatches to a refined monochrome scale."""
    for g in root.iter(qname("g")):
        if g.attrib.get("transform") == "translate(40, 520)":
            for child in g:
                tf = child.attrib.get("transform", "")
                if tf.startswith("translate(273"):
                    rects = [el for el in child if el.tag == qname("rect")]
                    for idx, rect in enumerate(rects):
                        color = palette[min(idx, len(palette) - 1)]
                        rect.set("fill", color)
                    # Remove delayed fade-in so legend swatches & labels are immediately crisp
                    for el in child:
                        for anim in list(el.findall(qname("animate"))):
                            if anim.attrib.get("attributeName") == "fill-opacity":
                                el.remove(anim)
                elif tf.startswith("translate(130"):
                    paths = [el for el in child if el.tag == qname("path")]
                    for idx, p in enumerate(paths):
                        color = palette[min(idx, len(palette) - 1)]
                        style = p.attrib.get("style", "")
                        if "fill:" in style:
                            style = re.sub(r"fill\s*:\s*[^;]+", f"fill: {color}", style)
                            p.set("style", style)
                        else:
                            p.set("fill", color)
                        for anim in list(p.findall(qname("animate"))):
                            if anim.attrib.get("attributeName") == "fill-opacity":
                                p.remove(anim)


def clean_footer_and_extract_date(root: ET.Element) -> str:
    """Extract date period from footer group, remove duplicate date text, and hide star/fork=0..1 clutter."""
    date_range = "365-DAY WINDOW"
    for g in list(root):
        if g.tag != qname("g") or g.attrib:
            continue
        texts = [el for el in g if el.tag == qname("text")]
        if not any((t.text or "").strip().lower() == "contributions" for t in texts):
            continue

        children = list(g)
        to_remove: set[ET.Element] = set()

        for i, el in enumerate(children):
            if el.tag == qname("text") and el.attrib.get("x") == "1260" and el.attrib.get("y") == "20":
                if el.text and el.text.strip():
                    date_range = el.text.strip()
                to_remove.add(el)
            elif el.tag == qname("g") and "translate(608" in el.attrib.get("transform", ""):
                # Star icon + adjacent star count text
                val = extract_int(children[i + 1].text) if i + 1 < len(children) else 0
                if val is None or val <= 1:
                    to_remove.add(el)
                    if i + 1 < len(children) and children[i + 1].tag == qname("text"):
                        to_remove.add(children[i + 1])
            elif el.tag == qname("g") and "translate(736" in el.attrib.get("transform", ""):
                # Fork icon + adjacent fork count text (hide when low-signal alongside hidden stars)
                val = extract_int(children[i + 1].text) if i + 1 < len(children) else 0
                if val is None or val <= 1:
                    to_remove.add(el)
                    if i + 1 < len(children) and children[i + 1].tag == qname("text"):
                        to_remove.add(children[i + 1])

        for el in to_remove:
            g.remove(el)

        # Center the remaining "N contributions" metric cleanly at bottom
        remaining_texts = [el for el in g if el.tag == qname("text")]
        if len(remaining_texts) == 2:
            remaining_texts[0].set("x", "620")
            remaining_texts[1].set("x", "632")
        break

    return date_range


def update_style_block(style_el: ET.Element, theme: dict[str, str]) -> None:
    css = style_el.text or ""
    css = re.sub(
        r"\*\s*\{[^}]*\}",
        "* { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; }",
        css,
        count=1,
    )
    css = re.sub(r"\.fill-bg\s*\{[^}]*\}", f".fill-bg {{ fill: {theme['card_bg']}; }}", css)
    css = re.sub(r"\.stroke-bg\s*\{[^}]*\}", f".stroke-bg {{ stroke: {theme['card_bg']}; }}", css)
    css += (
        "\n.telemetry-mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }"
        "\n.telemetry-pulse { animation: tPulse 3.2s ease-in-out infinite; }"
        "\n@keyframes tPulse { 0%, 100% { opacity: 0.45; } 50% { opacity: 1; } }"
        "\n@media (prefers-reduced-motion: reduce) { .telemetry-pulse { animation: none; opacity: 0.9; } }"
    )
    style_el.text = css


def process_svg(path: pathlib.Path) -> bool:
    tree = ET.parse(path)
    root = tree.getroot()

    if root.attrib.get("data-noir-telemetry") == "v1":
        print(f"Skipping already-themed SVG: {path}")
        return False

    theme_name = detect_theme(path, root)
    theme = THEMES[theme_name]

    remap_donut_and_legend(root, theme["donut_palette"])
    date_range = clean_footer_and_extract_date(root)

    style_el = root.find(qname("style"))
    if style_el is not None:
        update_style_block(style_el, theme)

    # Separate style from body elements (drop original full-canvas background rect)
    body_children: list[ET.Element] = []
    for child in list(root):
        if child is style_el:
            continue
        if (
            child.tag == qname("rect")
            and child.attrib.get("class") == "fill-bg"
            and child.attrib.get("width") == str(ORIG_WIDTH)
        ):
            root.remove(child)
            continue
        root.remove(child)
        body_children.append(child)

    # Update root canvas dimensions
    root.set("width", str(ORIG_WIDTH))
    root.set("height", str(NEW_HEIGHT))
    root.set("viewBox", f"0 0 {ORIG_WIDTH} {NEW_HEIGHT}")
    root.set("data-noir-telemetry", "v1")

    # Build <defs> for rounded clip, subtle dot-grid, and ambient top sheen
    defs = ET.Element(qname("defs"))
    clip = ET.SubElement(defs, qname("clipPath"), {"id": "card-clip"})
    ET.SubElement(clip, qname("rect"), {"x": "0", "y": "0", "width": str(ORIG_WIDTH), "height": str(NEW_HEIGHT), "rx": "14", "ry": "14"})

    pat = ET.SubElement(defs, qname("pattern"), {"id": "telemetry-dots", "width": "26", "height": "26", "patternUnits": "userSpaceOnUse"})
    ET.SubElement(pat, qname("circle"), {"cx": "1.5", "cy": "1.5", "r": "0.85", "fill": theme["grid_dot"], "opacity": theme["grid_opacity"]})

    rad = ET.SubElement(defs, qname("radialGradient"), {"id": "top-sheen", "cx": "50%", "cy": "0%", "r": "65%"})
    ET.SubElement(rad, qname("stop"), {"offset": "0%", "stop-color": "#ffffff", "stop-opacity": "0.05" if theme_name == "dark" else "0.0"})
    ET.SubElement(rad, qname("stop"), {"offset": "100%", "stop-color": "#ffffff", "stop-opacity": "0"})

    root.insert(0, defs)

    # Framed card container
    frame = ET.SubElement(root, qname("g"), {"clip-path": "url(#card-clip)"})
    ET.SubElement(frame, qname("rect"), {"x": "0", "y": "0", "width": str(ORIG_WIDTH), "height": str(NEW_HEIGHT), "fill": theme["card_bg"]})
    ET.SubElement(frame, qname("rect"), {"x": "0", "y": str(HEADER_HEIGHT), "width": str(ORIG_WIDTH), "height": str(ORIG_HEIGHT), "fill": "url(#telemetry-dots)"})
    ET.SubElement(frame, qname("rect"), {"x": "0", "y": "0", "width": str(ORIG_WIDTH), "height": "260", "fill": "url(#top-sheen)"})

    # Telemetry Header Bar
    ET.SubElement(frame, qname("rect"), {"x": "0", "y": "0", "width": str(ORIG_WIDTH), "height": str(HEADER_HEIGHT), "fill": theme["header_bg"]})
    ET.SubElement(frame, qname("line"), {"x1": "0", "y1": str(HEADER_HEIGHT), "x2": str(ORIG_WIDTH), "y2": str(HEADER_HEIGHT), "stroke": theme["border"], "stroke-width": "1"})

    # Left header label + pulse dot
    ET.SubElement(frame, qname("circle"), {"cx": "40", "cy": "28", "r": "4", "fill": theme["dot"], "class": "telemetry-pulse"})
    left_label = ET.SubElement(
        frame,
        qname("text"),
        {
            "x": "56",
            "y": "33",
            "fill": theme["title"],
            "font-size": "14",
            "font-weight": "600",
            "letter-spacing": "1.8",
            "class": "telemetry-mono",
        },
    )
    left_label.text = "CONTRIBUTION TELEMETRY // 365D ISOMETRIC"

    # Right header date range
    right_label = ET.SubElement(
        frame,
        qname("text"),
        {
            "x": str(ORIG_WIDTH - 40),
            "y": "33",
            "text-anchor": "end",
            "fill": theme["muted"],
            "font-size": "13.5",
            "letter-spacing": "1.2",
            "class": "telemetry-mono",
        },
    )
    right_label.text = date_range

    # Original 3D graph shifted cleanly below telemetry bar
    chart_group = ET.SubElement(frame, qname("g"), {"transform": f"translate(0, {HEADER_HEIGHT})"})
    for child in body_children:
        chart_group.append(child)

    # Hairline outer border + precision corner brackets
    ET.SubElement(
        frame,
        qname("rect"),
        {
            "x": "0.5",
            "y": "0.5",
            "width": str(ORIG_WIDTH - 1),
            "height": str(NEW_HEIGHT - 1),
            "rx": "14",
            "ry": "14",
            "fill": "none",
            "stroke": theme["border"],
            "stroke-width": "1.5",
        },
    )
    ticks = ET.SubElement(frame, qname("g"), {"stroke": theme["tick"], "stroke-width": "1.4", "fill": "none", "opacity": "0.85"})
    ET.SubElement(ticks, qname("path"), {"d": "M14,26 L14,14 L26,14"})
    ET.SubElement(ticks, qname("path"), {"d": f"M{ORIG_WIDTH - 26},14 L{ORIG_WIDTH - 14},14 L{ORIG_WIDTH - 14},26"})
    ET.SubElement(ticks, qname("path"), {"d": f"M14,{NEW_HEIGHT - 26} L14,{NEW_HEIGHT - 14} L26,{NEW_HEIGHT - 14}"})
    ET.SubElement(ticks, qname("path"), {"d": f"M{ORIG_WIDTH - 26},{NEW_HEIGHT - 14} L{ORIG_WIDTH - 14},{NEW_HEIGHT - 14} L{ORIG_WIDTH - 14},{NEW_HEIGHT - 26}"})

    tree.write(path, encoding="utf-8", xml_declaration=False)
    print(f"Themed ({theme_name}): {path} [{date_range}]")
    return True


def main() -> int:
    targets = [pathlib.Path(p) for p in sys.argv[1:]]
    if not targets:
        contrib_dir = pathlib.Path("profile-3d-contrib")
        targets = sorted(contrib_dir.glob("*.svg"))
    if not targets:
        print("No SVG files found to process.", file=sys.stderr)
        return 1
    for target in targets:
        process_svg(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
