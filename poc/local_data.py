"""CUSTOM step: read JSON and GeoTIFF/GeoJSON locally. Nothing is sent to a model.

Output is plain text with a file name and a locator per line, so KnowledgeCurator
can cite it (the quote must occur verbatim in this text).
"""

from __future__ import annotations

import json
from pathlib import Path

from identify import read_tiff_tags

MAX_JSON_LINES = 400


def _flatten(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _flatten(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node[:50]):
            yield from _flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, node


def json_to_text(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = [f"JSON file: {path.name}"]
    for i, (key, value) in enumerate(_flatten(data)):
        if i >= MAX_JSON_LINES:
            lines.append("... (truncated)")
            break
        lines.append(f"{key}: {value}")
    return "\n".join(lines)


def geojson_to_text(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    feats = data.get("features", [data]) if isinstance(data, dict) else []
    coords: list[tuple[float, float]] = []

    def walk(c):
        if isinstance(c, list) and len(c) >= 2 and all(isinstance(x, (int, float)) for x in c[:2]):
            coords.append((float(c[0]), float(c[1])))
        elif isinstance(c, list):
            for x in c:
                walk(x)

    for f in feats:
        geom = f.get("geometry") if isinstance(f, dict) and "geometry" in f else f
        if isinstance(geom, dict):
            walk(geom.get("coordinates", []))
    lines = [f"GeoJSON file: {path.name}", f"feature count: {len(feats)}"]
    if coords:
        xs, ys = [c[0] for c in coords], [c[1] for c in coords]
        lines.append(f"bounding box (x_min, y_min, x_max, y_max): {min(xs)}, {min(ys)}, {max(xs)}, {max(ys)}")
    crs = data.get("crs") if isinstance(data, dict) else None
    lines.append(f"crs: {crs if crs else 'not stated (GeoJSON default WGS 84)'}")
    return "\n".join(lines)


def geotiff_to_text(path: Path, rasterio_module=None) -> str:
    lines = [f"GeoTIFF file: {path.name}"]
    if rasterio_module is not None:
        try:
            with rasterio_module.open(path) as ds:
                lines.append(f"crs: {ds.crs}")
                b = ds.bounds
                lines.append(f"bounding box (left, bottom, right, top): {b.left}, {b.bottom}, {b.right}, {b.top}")
                lines.append(f"width x height: {ds.width} x {ds.height}")
                for k, v in (ds.tags() or {}).items():
                    lines.append(f"tag {k}: {v}")
                return "\n".join(lines)
        except Exception as exc:  # fall through to the pure-Python reader
            lines.append(f"(rasterio could not read it: {type(exc).__name__}; using fallback reader)")
    tags = read_tiff_tags(path)
    w, h = tags.get("ImageWidth", [None])[0], tags.get("ImageLength", [None])[0]
    lines.append(f"width x height: {w} x {h}")
    if "DateTime" in tags:
        lines.append(f"date: {tags['DateTime']}")
    if "Software" in tags:
        lines.append(f"sensor/software: {tags['Software']}")
    if "ImageDescription" in tags:
        lines.append(f"description: {tags['ImageDescription']}")
    scale, tie = tags.get("ModelPixelScale"), tags.get("ModelTiepoint")
    if scale and tie and w and h:
        x0, y0 = tie[3], tie[4]
        x1, y1 = x0 + scale[0] * w, y0 - scale[1] * h
        lines.append(f"bounding box (left, bottom, right, top): {x0}, {y1}, {x1}, {y0}")
    keys = tags.get("GeoKeyDirectory")
    if keys and len(keys) >= 4:
        for i in range(keys[3]):
            key_id, _loc, _cnt, value = keys[4 + i * 4: 8 + i * 4]
            if key_id in (2048, 3072):  # GeographicType / ProjectedCSType (EPSG code)
                lines.append(f"crs: EPSG:{value}")
    if not (scale and tie):
        lines.append("bounding box: not available (no tiepoint/scale tags)")
    return "\n".join(lines)
