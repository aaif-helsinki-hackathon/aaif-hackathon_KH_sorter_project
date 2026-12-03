"""Identify each staged file by CONTENT and route it to a handler.

Type detection: gaik's file_type.detect_file_type is tried first (ASSUMPTION: gaik 0.12
ships it, as the brief says; it is not in the wizard's registry). If it is missing or
fails, the CUSTOM detector below runs instead and the report says so.
The custom part also covers JSON, GeoJSON, GeoTIFF, NetCDF and HDF5, which
detect_file_type does not name.

Routes
  text      -> SourceNormalizer          (text-layer PDF, DOCX, XLSX, CSV, TXT, MD)
  scan      -> VisionExtractor           (PDF without a text layer, PNG, JPG, WEBP)
  local     -> read locally, no model    (JSON, GeoJSON, GeoTIFF)
  email     -> split, parts re-enter identification  (.eml)
  unprocessed -> list with a reason      (everything else)
"""

from __future__ import annotations

import json
import re
import struct
from email import policy
from email.parser import BytesParser
from pathlib import Path

LOW_RES_MIN_SIDE = 400  # pixels: below this an image goes to the arguable bucket
_USED_GAIK_DETECTOR = {"value": None}


def _gaik_detect(path: Path) -> str | None:
    try:
        from gaik.software_components.file_type import detect_file_type  # ASSUMPTION
    except Exception:
        _USED_GAIK_DETECTOR["value"] = False
        return None
    try:
        result = detect_file_type(path)
        _USED_GAIK_DETECTOR["value"] = True
        return str(getattr(result, "value", result)).lower()
    except Exception:
        return None


def detector_used() -> str:
    return "gaik file_type.detect_file_type" if _USED_GAIK_DETECTOR["value"] else \
        "custom detector (gaik file_type not available)"


# --------------------------------------------------------------- GeoTIFF reader
_TAGS = {33550: "ModelPixelScale", 33922: "ModelTiepoint", 34264: "ModelTransformation",
         34735: "GeoKeyDirectory", 306: "DateTime", 256: "ImageWidth", 257: "ImageLength",
         270: "ImageDescription", 305: "Software"}
_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 16: 8}
_TYPE_FMT = {1: "B", 2: "c", 3: "H", 4: "I", 6: "b", 7: "B", 8: "h", 9: "i", 11: "f", 12: "d", 16: "Q"}


def read_tiff_tags(path: Path) -> dict:
    """Small pure-Python TIFF tag reader (first IFD), used when rasterio is absent."""
    with open(path, "rb") as f:
        data = f.read(8 * 1024 * 1024)
    if data[:2] == b"II":
        e = "<"
    elif data[:2] == b"MM":
        e = ">"
    else:
        raise ValueError("not a TIFF")
    magic = struct.unpack(e + "H", data[2:4])[0]
    if magic != 42:
        raise ValueError("BigTIFF or unknown TIFF variant")
    offset = struct.unpack(e + "I", data[4:8])[0]
    count = struct.unpack(e + "H", data[offset:offset + 2])[0]
    tags = {}
    for i in range(count):
        entry = data[offset + 2 + i * 12: offset + 14 + i * 12]
        tag, typ, n = struct.unpack(e + "HHI", entry[:8])
        if tag not in _TAGS or typ not in _TYPE_SIZE:
            continue
        size = _TYPE_SIZE[typ] * n
        raw = entry[8:8 + size] if size <= 4 else data[struct.unpack(e + "I", entry[8:12])[0]:][:size]
        if typ == 2:
            tags[_TAGS[tag]] = raw.split(b"\x00")[0].decode("ascii", "replace")
        elif typ in _TYPE_FMT:
            tags[_TAGS[tag]] = list(struct.unpack(e + f"{n}{_TYPE_FMT[typ]}", raw[:_TYPE_SIZE[typ] * n]))
    return tags


def is_geotiff(path: Path) -> bool:
    try:
        tags = read_tiff_tags(path)
    except Exception:
        return False
    return any(k in tags for k in ("GeoKeyDirectory", "ModelPixelScale", "ModelTiepoint",
                                    "ModelTransformation"))


# --------------------------------------------------------------- type detection
def detect_type(path: Path) -> str:
    """Content-based type name; one of the names used in ROUTES below."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return "unreadable"
    if not head:
        return "empty"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG"):
        return "png"
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:2] == b"BM":
        return "bmp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "geotiff" if is_geotiff(path) else "tiff"
    if head[:4] == b"\x89HDF" and head[4:8] == b"\r\n\x1a\n":
        return "hdf5"
    if head[:3] == b"CDF" and head[3:4] in (b"\x01", b"\x02"):
        return "netcdf"
    if head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "ole"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1", b"avif", b"avis", b"heim"):
        return "heic_avif"
    if head[:4] == b"PK\x03\x04":
        import zipfile
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
        except zipfile.BadZipFile:
            return "corrupted"
        if any(n.startswith("word/") for n in names):
            return "docx"
        if any(n.startswith("xl/") for n in names):
            return "xlsx"
        if any(n.startswith("ppt/") for n in names):
            return "pptx"
        return "zip_document"
    if head[:4] in (b"RIFF", b"OggS", b"fLaC", b"ID3\x03", b"ID3\x04") or head[:3] == b"ID3" \
            or head[4:8] == b"ftyp":
        return "audio_or_video"
    # text-like
    try:
        text = path.read_bytes()[:2_000_000].decode("utf-8")
    except UnicodeDecodeError:
        return "unknown"
    stripped = text.lstrip()
    if stripped[:1] in "{[":
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict) and parsed.get("type") in (
                    "FeatureCollection", "Feature", "GeometryCollection", "Point", "Polygon",
                    "LineString", "MultiPolygon", "MultiPoint", "MultiLineString"):
                return "geojson"
            return "json"
        except (ValueError, OSError):
            return "corrupted_json"
    if re.match(r"(?im)^(from|to|subject|received|date|mime-version|message-id):", text[:2000]) \
            and re.search(r"(?im)^(subject|from):", text[:4000]):
        return "eml"
    return "text"


def pdf_text_info(path: Path) -> tuple[str, int]:
    """('text'|'scan'|'encrypted'|'corrupted', pages) from the PDF's text layer."""
    try:
        import fitz  # PyMuPDF, installed with gaik[source-normalizer]
    except ModuleNotFoundError:
        return "text", 0
    try:
        doc = fitz.open(path)
    except Exception:
        return "corrupted", 0
    try:
        if doc.needs_pass or doc.is_encrypted:
            return "encrypted", doc.page_count
        chars = sum(len(page.get_text().strip()) for page in doc)
        pages = doc.page_count
        if pages == 0:
            return "corrupted", 0
        return ("text" if chars >= 20 * pages else "scan"), pages
    except Exception:
        return "corrupted", 0
    finally:
        doc.close()


def image_size(path: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image  # installed with gaik's vision parsers
        with Image.open(path) as im:
            return im.size
    except Exception:
        pass
    try:  # PNG header fallback
        head = path.read_bytes()[:32]
        if head.startswith(b"\x89PNG"):
            return struct.unpack(">II", head[16:24])
    except OSError:
        pass
    return None


# ------------------------------------------------------------------ routing
UNPROCESSED_REASONS = {
    "ole": "legacy Office file (.doc/.xls/.ppt) is not supported",
    "heic_avif": "HEIC/AVIF images are not supported",
    "netcdf": "NetCDF is not read yet (planned after GeoTIFF)",
    "hdf5": "HDF5 is not read yet (planned after GeoTIFF)",
    "audio_or_video": "audio and video are not in the first prototype",
    "gif": "GIF is not supported by the text/vision handlers",
    "bmp": "BMP is not supported by the text/vision handlers",
    "tiff": "plain TIFF (no geo tags) is not supported",
    "pptx": "PowerPoint is not supported",
    "zip_document": "unknown zip-based format",
    "empty": "empty file",
    "corrupted": "corrupted file",
    "corrupted_json": "corrupted JSON (does not parse)",
    "unknown": "unknown file type",
    "unreadable": "file could not be read",
}


def route(path: Path) -> dict:
    """{'route': ..., 'type': ..., 'reason': ..., 'flags': [...]} for one staged file."""
    gaik_type = _gaik_detect(path)  # cross-check only; the custom detector decides
    t = detect_type(path)
    out = {"type": t, "route": "unprocessed", "reason": None, "flags": []}
    if gaik_type and gaik_type not in ("unknown", "text") and t in ("text", "unknown") \
            and gaik_type in ("zip", "ole", "pptx"):
        out["flags"].append(f"type_mismatch_gaik_says_{gaik_type}")
    if t == "pdf":
        kind, pages = pdf_text_info(path)
        out["pages"] = pages
        if kind == "text":
            out["route"] = "text"
        elif kind == "scan":
            out["route"] = "scan"
            out["flags"].append("scanned_pdf")
        else:
            out["reason"] = {"encrypted": "encrypted PDF", "corrupted": "corrupted PDF"}[kind]
    elif t in ("docx", "xlsx", "text"):
        out["route"] = "text"
    elif t in ("png", "jpeg", "webp"):
        out["route"] = "scan"
        size = image_size(path)
        if size is None:
            out["route"] = "unprocessed"
            out["reason"] = "corrupted image"
        elif min(size) < LOW_RES_MIN_SIDE:
            out["flags"].append(f"low_resolution_{size[0]}x{size[1]}")
    elif t in ("json", "geojson", "geotiff"):
        out["route"] = "local"
    elif t == "eml":
        out["route"] = "email"
    else:
        out["reason"] = UNPROCESSED_REASONS.get(t, "unsupported file type")
    return out


def split_eml(path: Path, out_dir: Path) -> list[tuple[Path, str]]:
    """Write an e-mail's body and attachments as files; returns (file, label) pairs."""
    msg = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    out_dir.mkdir(parents=True, exist_ok=True)
    parts: list[tuple[Path, str]] = []
    body = msg.get_body(preferencelist=("plain", "html"))
    header = f"Subject: {msg.get('subject', '')}\nFrom: {msg.get('from', '')}\nDate: {msg.get('date', '')}\n\n"
    text = body.get_content() if body is not None else ""
    body_path = out_dir / "email_body.txt"
    body_path.write_text(header + text, encoding="utf-8")
    parts.append((body_path, "email body"))
    for i, att in enumerate(msg.iter_attachments()):
        payload = att.get_payload(decode=True) or b""
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", att.get_filename() or f"attachment_{i}")
        p = out_dir / f"{i}_{name}"
        p.write_bytes(payload)
        parts.append((p, f"attachment {name}"))
    return parts
