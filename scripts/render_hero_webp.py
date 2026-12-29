#!/usr/bin/env python3
"""Render the animated portfolio hero as animated WebP for GitHub Markdown."""
from __future__ import annotations
import copy
import io
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import cairosvg
from PIL import Image, features

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "hero.svg"
OUTPUT = ROOT / "assets" / "hero.webp"
WIDTH = 960
FPS = 10
SCENE_SECONDS = 4.0
SCENE_COUNT = 3
TRANSITION_SECONDS = 0.7
QUALITY = 78


def classes(element: ET.Element) -> set[str]:
    return set(element.attrib.get("class", "").split())


def find_class(root: ET.Element, class_name: str) -> list[ET.Element]:
    return [node for node in root.iter() if class_name in classes(node)]


def seconds_from_style(element: ET.Element, fallback: float) -> float:
    match = re.search(r"animation-duration\s*:\s*([0-9.]+)s", element.attrib.get("style", ""))
    return float(match.group(1)) if match else fallback


def smoothstep(value: float) -> float:
    value = min(1.0, max(0.0, value))
    return value * value * (3.0 - 2.0 * value)


def scene_opacities(time_value: float) -> list[float]:
    cycle = SCENE_SECONDS * SCENE_COUNT
    t = time_value % cycle
    current = int(t // SCENE_SECONDS)
    within = t - current * SCENE_SECONDS
    values = [0.0] * SCENE_COUNT
    fade_start = SCENE_SECONDS - TRANSITION_SECONDS
    if within < fade_start:
        values[current] = 1.0
    else:
        amount = smoothstep((within - fade_start) / TRANSITION_SECONDS)
        values[current] = 1.0 - amount
        values[(current + 1) % SCENE_COUNT] = amount
    return values


def render_frame(source_root: ET.Element, time_value: float) -> Image.Image:
    root = copy.deepcopy(source_root)
    for class_name, direction in (("gear-spin", 1), ("gear-reverse", -1)):
        for element in find_class(root, class_name):
            duration = seconds_from_style(element, 44.0 if direction > 0 else 34.0)
            angle = direction * (time_value % duration) * 360.0 / duration
            element.set("transform", f"rotate({angle:.3f})")
    for element in find_class(root, "orbit"):
        element.set("transform", f"rotate({time_value * 360.0 / 50.0:.3f} 640 285)")
    for element in find_class(root, "orbit-dash"):
        element.set("stroke-dashoffset", f"{-time_value * 12.0:.2f}")
    for index, element in enumerate(find_class(root, "particle")):
        phase = index * 1.9
        dx = math.sin(time_value * 0.7 + phase) * 7.0
        dy = math.cos(time_value * 0.6 + phase) * 10.0
        element.set("transform", f"translate({dx:.2f} {dy:.2f})")
    for element in find_class(root, "scan"):
        phase = (time_value % 10.0) / 10.0
        y = -120.0 + phase * 620.0
        opacity = 0.0 if phase < 0.07 or phase > 0.92 else 0.3
        element.set("transform", f"translate(0 {y:.2f})")
        element.set("opacity", f"{opacity:.3f}")
    for index, element in enumerate(find_class(root, "bg-pulse")):
        element.set("opacity", f"{0.68 + 0.13 * math.sin(time_value * 0.48 + index):.3f}")
    for class_name, opacity in zip(("page-pinned", "page-one", "page-two"), scene_opacities(time_value)):
        for element in find_class(root, class_name):
            element.set("opacity", f"{opacity:.4f}")
            element.set("transform", "translate(0 0)" if opacity > 0.98 else "translate(0 3)")
    png = cairosvg.svg2png(
        bytestring=ET.tostring(root, encoding="utf-8", xml_declaration=True),
        output_width=WIDTH,
        output_height=round(560 * WIDTH / 1280),
    )
    return Image.open(io.BytesIO(png)).convert("RGB")


def main() -> int:
    if not features.check("webp_anim"):
        print("Pillow does not support animated WebP encoding.", file=sys.stderr)
        return 2
    try:
        tree = ET.parse(SOURCE)
    except (OSError, ET.ParseError) as error:
        print(f"Cannot parse source SVG: {error}", file=sys.stderr)
        return 1
    root = tree.getroot()
    required = ("gear-spin", "gear-reverse", "page-pinned", "page-one", "page-two")
    missing = [name for name in required if not find_class(root, name)]
    if missing:
        print("Missing SVG animation hooks: " + ", ".join(missing), file=sys.stderr)
        return 1

    count = round(SCENE_SECONDS * SCENE_COUNT * FPS)
    frames = []
    for index in range(count):
        frames.append(render_frame(root, index / FPS))
        if index % 20 == 0:
            print(f"Rendered frame {index + 1}/{count}")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        OUTPUT, format="WEBP", save_all=True, append_images=frames[1:],
        duration=round(1000 / FPS), loop=0, quality=QUALITY, method=6,
        lossless=False, minimize_size=True,
    )
    with Image.open(OUTPUT) as check:
        if not getattr(check, "is_animated", False) or getattr(check, "n_frames", 1) != count:
            print("Animated WebP validation failed.", file=sys.stderr)
            return 3
        print(f"Verified animated WebP: {check.size[0]}x{check.size[1]}, {check.n_frames} frames")
    print(f"Created {OUTPUT} ({OUTPUT.stat().st_size / (1024 * 1024):.2f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
