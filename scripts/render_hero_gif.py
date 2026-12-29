#!/usr/bin/env python3
"""Render the profile hero SVG into a real animated GIF for GitHub README.

GitHub may display SVG images in a static mode. This renderer turns the same
vector artwork into raster frames so that project transitions and moving gears
remain animated in the profile README.
"""
from __future__ import annotations

import copy
import io
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "hero.svg"
OUTPUT = ROOT / "assets" / "hero.gif"
WIDTH = 760
FPS = 10
SCENE_SECONDS = 4.0
SCENE_COUNT = 3
TRANSITION_SECONDS = 0.7
COLORS = 160


def classes(element: ET.Element) -> set[str]:
    return set(element.attrib.get("class", "").split())


def find_class(root: ET.Element, class_name: str) -> list[ET.Element]:
    return [node for node in root.iter() if class_name in classes(node)]


def seconds_from_style(element: ET.Element, fallback: float) -> float:
    match = re.search(r"animation-duration\s*:\s*([0-9.]+)s", element.attrib.get("style", ""))
    return float(match.group(1)) if match else fallback


def scene_opacities(time_value: float) -> list[float]:
    """Hold each scene, then crossfade smoothly into the next one."""
    cycle = SCENE_SECONDS * SCENE_COUNT
    t = time_value % cycle
    current = int(t // SCENE_SECONDS)
    within = t - current * SCENE_SECONDS
    values = [0.0] * SCENE_COUNT
    fade_start = SCENE_SECONDS - TRANSITION_SECONDS
    if within < fade_start:
        values[current] = 1.0
    else:
        amount = min(1.0, max(0.0, (within - fade_start) / TRANSITION_SECONDS))
        values[current] = 1.0 - amount
        values[(current + 1) % SCENE_COUNT] = amount
    return values


def render_frame(source_root: ET.Element, time_value: float) -> Image.Image:
    root = copy.deepcopy(source_root)

    # Mechanical gears: rotate the inner gear geometry around each gear's origin.
    for class_name, fallback_direction in (("gear-spin", 1), ("gear-reverse", -1)):
        for element in find_class(root, class_name):
            duration = seconds_from_style(element, 42.0 if fallback_direction > 0 else 31.0)
            angle = fallback_direction * (time_value % duration) * 360.0 / duration
            element.set("transform", f"rotate({angle:.3f})")

    # Orbiting paths and their moving dashes.
    for element in find_class(root, "orbit"):
        element.set("transform", f"rotate({time_value * 360.0 / 35.0:.3f} 642 275)")
    for element in find_class(root, "orbit-dash"):
        element.set("stroke-dashoffset", f"{-time_value * 12.0:.2f}")

    # Floating particles follow distinct, subtle paths.
    for index, element in enumerate(find_class(root, "particle")):
        phase = index * 1.9
        dx = math.sin(time_value * 0.8 + phase) * 7.0
        dy = math.cos(time_value * 0.65 + phase) * 11.0
        element.set("transform", f"translate({dx:.2f} {dy:.2f})")

    # A soft light scan crosses the project panels.
    for element in find_class(root, "scan"):
        phase = (time_value % 8.0) / 8.0
        y = -160.0 + phase * 590.0
        opacity = 0.0 if phase < 0.08 or phase > 0.9 else 0.36
        element.set("transform", f"translate(0 {y:.2f})")
        element.set("opacity", f"{opacity:.3f}")

    # Ambient light gently breathes without changing the base artwork.
    for index, element in enumerate(find_class(root, "bg-pulse")):
        element.set("opacity", f"{0.72 + 0.16 * math.sin(time_value * 0.52 + index):.3f}")

    for element in find_class(root, "status-dot"):
        element.set("opacity", f"{0.58 + 0.42 * math.sin(time_value * math.pi / 1.2):.3f}")

    # The three featured/project pages crossfade as an actual raster animation.
    scene_classes = ("page-pinned", "page-one", "page-two")
    for class_name, opacity in zip(scene_classes, scene_opacities(time_value)):
        for element in find_class(root, class_name):
            element.set("opacity", f"{opacity:.4f}")
            element.set("transform", "translate(0 0)" if opacity > 0.98 else "translate(0 5)")

    # A tiny vertical drift keeps the cards from feeling completely frozen.
    drift = math.sin(time_value * math.tau / 7.0) * 1.1
    for element in find_class(root, "project-card"):
        element.set("transform", f"translate(0 {drift:.2f})")

    svg_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    png_bytes = cairosvg.svg2png(
        bytestring=svg_bytes,
        output_width=WIDTH,
        output_height=round(550 * WIDTH / 1280),
    )
    return Image.open(io.BytesIO(png_bytes)).convert("RGB")


def main() -> int:
    if not SOURCE.is_file():
        print(f"Missing source SVG: {SOURCE}", file=sys.stderr)
        return 1

    try:
        tree = ET.parse(SOURCE)
    except ET.ParseError as error:
        print(f"Invalid source SVG: {error}", file=sys.stderr)
        return 1

    source_root = tree.getroot()
    required = ("gear-spin", "gear-reverse", "page-pinned", "page-one", "page-two")
    missing = [name for name in required if not find_class(source_root, name)]
    if missing:
        print("Hero SVG is missing animation hooks: " + ", ".join(missing), file=sys.stderr)
        return 1

    total_frames = round(SCENE_SECONDS * SCENE_COUNT * FPS)
    frames: list[Image.Image] = []
    for frame_index in range(total_frames):
        timestamp = frame_index / FPS
        frames.append(render_frame(source_root, timestamp))
        if frame_index % 15 == 0:
            print(f"Rendered frame {frame_index + 1}/{total_frames}")

    paletted = [frame.quantize(colors=COLORS, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG) for frame in frames]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    paletted[0].save(
        OUTPUT,
        format="GIF",
        save_all=True,
        append_images=paletted[1:],
        duration=round(1000 / FPS),
        loop=0,
        optimize=True,
        disposal=2,
    )
    size_mb = OUTPUT.stat().st_size / (1024 * 1024)
    print(f"Created {OUTPUT} ({WIDTH}x{round(550 * WIDTH / 1280)}, {total_frames} frames, {size_mb:.2f} MiB)")
    if size_mb > 8:
        print("Warning: GIF is larger than 8 MiB; consider reducing WIDTH, FPS or COLORS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
