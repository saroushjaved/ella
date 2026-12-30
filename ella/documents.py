"""Read local documents without Office automation, macros, external links or uploads."""

from __future__ import annotations

import math
import posixpath
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile

from .catalog import IMAGES, NOTES

MAX_TEXT = 16 * 1024**2
MAX_PARTS = 20_000
MAX_PIXELS = 60_000_000


@dataclass
class Part:
    label: str
    text: str
    ocr: bool = False


@dataclass
class Extraction:
    title: str = ""
    parts: list[Part] = field(default_factory=list)
    properties: dict = field(default_factory=dict)
    links: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    characters: int = 0

    def add(self, label, text, ocr=False):
        text = text.replace("\x00", "").replace("\x01", "").replace("\x02", "").strip()
        self.characters += len(text)
        if self.characters > MAX_TEXT or len(self.parts) >= MAX_PARTS:
            raise ValueError(
                "This document exceeds the text or page limit. Split it into smaller files."
            )
        self.parts.append(Part(label[:300], text, ocr))

    def details(self):
        # Store bounded, flat metadata. Alias and tag lists remain structured.
        keywords = []
        for k, v in self.properties.items():
            keywords.append(k)
            keywords.extend(v if isinstance(v, list) else [v])
        return {"properties": self.properties, "keywords": keywords, "links": sorted(self.links)}


def _frontmatter(block):
    import yaml

    # Avoid YAML object construction, aliases, and excessively deep structures.
    if len(block) > 32768:
        return {}
    level = 0
    try:
        for token in yaml.scan(block):
            if isinstance(
                token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken, yaml.tokens.TagToken)
            ):
                return {}
            if isinstance(
                token,
                (
                    yaml.tokens.BlockMappingStartToken,
                    yaml.tokens.BlockSequenceStartToken,
                    yaml.tokens.FlowMappingStartToken,
                    yaml.tokens.FlowSequenceStartToken,
                ),
            ):
                level += 1
                if level > 8:
                    return {}
            elif isinstance(
                token,
                (
                    yaml.tokens.BlockEndToken,
                    yaml.tokens.FlowMappingEndToken,
                    yaml.tokens.FlowSequenceEndToken,
                ),
            ):
                level -= 1
        result = yaml.load(block, Loader=yaml.BaseLoader)
    except yaml.YAMLError:
        return {}
    if not isinstance(result, dict):
        return {}
    return {
        k[:80]: (
            [i[:256] for i in v[:64] if isinstance(i, str)] if isinstance(v, list) else v[:512]
        )
        for k, v in list(result.items())[:64]
        if isinstance(k, str) and isinstance(v, (str, list))
    }


def _text(path, result):
    if path.stat().st_size > MAX_TEXT:
        raise ValueError("Text larger than 16 MiB. Split the file for indexing.")
    data = path.read_bytes()
    try:
        text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    start = 0
    if path.suffix.lower() != ".txt" and lines[0].strip() == "---":
        try:
            end = lines.index("---", 1, 1024)
        except ValueError:
            pass
        else:
            if path.suffix.lower() == ".ellanote":
                # Legacy ELLA writes raw, unquoted key/value lines. A colon or #
                # in the title is data, even when the block is not valid YAML.
                metadata = {}
                for item in lines[1:end]:
                    key, sep, value = item.partition(":")
                    if sep and key in {
                        "title",
                        "author",
                        "source",
                        "type",
                        "domain",
                        "subject",
                        "subtopic",
                        "location",
                        "created",
                    }:
                        metadata[key] = value.strip()[:512]
            else:
                metadata = _frontmatter("\n".join(lines[1:end]))
            if metadata:
                result.properties = metadata
                title = metadata.get("title")
                if isinstance(title, str):
                    result.title = title.strip()[:256]
                start = end + 1
    tags = set()
    buffer, length, heading, fence = [], 0, "", ""
    first = start + 1

    def flush():
        if buffer:
            label = f"Line {first}" + (" · " + heading if heading else "")
            result.add(label, "\n".join(buffer))
            buffer.clear()

    for line_no, line in enumerate(lines[start:], start + 1):
        marker = line.lstrip()[:3]
        if marker in ("~~~", "```"):
            if not fence:
                fence = marker
            elif marker == fence:
                fence = ""
        if path.suffix.lower() != ".txt" and not fence:
            if match := re.match(r"^ {0,3}#{1,6}\s+(.+)", line):
                flush()
                heading = match[1].strip("# ").strip()[:240]
                length = 0
            if len(tags) < 128:
                tags.update(re.findall(r"(?<![\w#])#([\w/-]+)", line)[:128])
            for target in re.findall(r"\[\[([^\[\]\n]{1,512})\]\]", line):
                name = unquote(target.split("|", 1)[0].split("#", 1)[0].strip()).replace("\\", "/")
                if name and len(result.links) < 2000:
                    result.links.add(name)
        if len(line) > 32768:
            flush()
            label = f"Line {line_no}" + (" · " + heading if heading else "")
            for i in range(0, len(line), 32768):
                result.add(label, line[i : i + 32768])
            length = 0
            continue
        if length >= 4096:
            flush()
            length = 0
        if not buffer:
            first = line_no
        buffer.append(line)
        length += len(line) + 1
    flush()
    if tags:
        current = result.properties.get("tags", [])
        if isinstance(current, str):
            current = [current]
        result.properties["tags"] = sorted(set(current) | {t[:100] for t in sorted(tags)[:128]})


def _xml(archive, member, budget):
    from defusedxml import ElementTree as ET

    info = archive.getinfo(member)
    budget[0] -= info.file_size
    if info.file_size > 32 * 1024**2 or budget[0] < 0 or info.flag_bits & 1:
        raise ValueError("Encrypted or oversized Office content.")
    return ET.fromstring(archive.read(info), forbid_dtd=True)


def _office(path, result):
    budget = [80 * 1024**2]
    with ZipFile(path) as archive:
        if len(archive.filelist) > 30000:
            raise ValueError("This Office archive has too many parts.")
        if "docProps/core.xml" in archive.namelist():
            for node in _xml(archive, "docProps/core.xml", budget):
                key = node.tag.split("}")[-1]
                if key in {"title", "creator", "subject", "keywords", "description"} and node.text:
                    result.properties[key] = node.text[:512]
        if path.suffix.lower() == ".docx":
            root = _xml(archive, "word/document.xml", budget)
            for number, para in enumerate(root.iterfind(".//{*}p"), 1):
                text = "".join(t.text or "" for t in para.iterfind(".//{*}t"))
                if text.strip():
                    result.add(f"Paragraph {number}", text)
        else:
            root = _xml(archive, "ppt/presentation.xml", budget)
            rels = _xml(archive, "ppt/_rels/presentation.xml.rels", budget)
            targets = {
                r.get("Id"): r.get("Target", "")
                for r in rels
                if r.get("TargetMode") != "External" and r.get("Type", "").endswith("/slide")
            }
            for n, slide in enumerate(root.findall("{*}sldIdLst/{*}sldId"), 1):
                rid = next((v for k, v in slide.attrib.items() if k.endswith("}id")), "")
                part = posixpath.normpath(posixpath.join("ppt", targets[rid])).lstrip("/")
                if not part.startswith("ppt/slides/") or not part.endswith(".xml"):
                    raise ValueError("This presentation has an invalid slide reference.")
                page = _xml(archive, part, budget)
                result.add(
                    f"Slide {n}",
                    "\n".join(
                        "".join(t.text or "" for t in p.iterfind(".//{*}t"))
                        for p in page.iterfind(".//{*}p")
                    ),
                )


@lru_cache(maxsize=1)
def _recognizer():
    import onnxruntime
    import rapidocr

    onnxruntime.disable_telemetry_events()
    models = Path(rapidocr.__file__).parent / "models"
    if not all(
        (models / file).is_file()
        for file in (
            "PP-OCRv6_det_small.onnx",
            "PP-OCRv6_rec_small.onnx",
            "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
        )
    ):
        raise FileNotFoundError("Missing local OCR files")
    options = {
        "Global.log_level": "error",
        "Det.limit_type": "max",
        "Det.limit_side_len": 1280,
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "Det.model_path": str(models / "PP-OCRv6_det_small.onnx"),
        "Rec.model_path": str(models / "PP-OCRv6_rec_small.onnx"),
        "Cls.model_path": str(models / "ch_ppocr_mobile_v2.0_cls_mobile.onnx"),
    }
    return rapidocr.RapidOCR(params=options)


def recognize(image):
    return "\n".join(_recognizer()(image).txts or ())


def _render(page, edge, region=None):
    width, height = page.get_size()
    if not (0 < width <= 100000 and 0 < height <= 100000):
        raise ValueError("Invalid page dimensions.")
    scale = min(edge / max(width, height), 4.0)
    bitmap = page.render(scale=scale)
    try:
        image = bitmap.to_pil().convert("RGB").copy()
        if region:
            # Only recognize visible pixels. Extracting raw PDF image objects could
            # expose cropped portions of a scan or text behind an annotation.
            convert = bitmap.get_posconv(page)
            left, bottom, right, top = region
            x0, y0 = convert.to_bitmap(left, bottom)
            x1, y1 = convert.to_bitmap(right, top)
            a, b = max(0, min(x0, x1)), max(0, min(y0, y1))
            x, y = min(image.width, max(x0, x1)), min(image.height, max(y0, y1))
            if x - a >= 24 and y - b >= 24:
                image = image.crop((a, b, x, y))
        return image
    finally:
        bitmap.close()


def _photo(path, seq, edge):
    from PIL import Image, ImageOps

    with Image.open(path) as image:
        image.seek(seq - 1)
        if math.prod(image.size) > MAX_PIXELS:
            raise ValueError("Image exceeds 60 megapixels. Resize a copy to index it.")
        image.thumbnail((edge, edge))
        return ImageOps.exif_transpose(image).convert("RGB")


def preview(path, seq, edge=1550):
    if path.suffix.lower() in IMAGES:
        return _photo(path, seq, edge)
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdf

        with pdf.PdfDocument(path) as doc:
            page = doc[seq - 1]
            try:
                return _render(page, edge)
            finally:
                page.close()
    return None


def _ocr(result, label, image, existing=""):
    try:
        transcript = recognize(image)
    except Exception:
        result.warnings.append(f"{label} · OCR unavailable. Retry or enter a transcript.")
        return existing
    if not transcript and not existing:
        result.warnings.append(f"{label} · No text recognized. Enter a transcript in Preview.")
    if existing:
        known = {"".join(s.casefold().split()) for s in existing.splitlines()}
        transcript = "\n".join(
            line
            for line in transcript.splitlines()
            if "".join(line.casefold().split()) not in known
        )
    return "\n".join(s for s in (existing, transcript) if s)


def _pdf(path, result, mode, progress):
    from itertools import islice

    import pypdfium2 as pdf

    with pdf.PdfDocument(path) as doc:
        result.properties = {k: v[:512] for k, v in doc.get_metadata_dict(skip_empty=True).items()}
        total = len(doc)
        if total > MAX_PARTS:
            raise ValueError("Split this PDF into smaller volumes.")
        for i in range(total):
            label = f"Page {i + 1}"
            progress(i + 1, total)
            page = doc[i]
            try:
                text_page = page.get_textpage()
                try:
                    text = text_page.get_text_bounded().replace("\r\n", "\n").strip()
                finally:
                    text_page.close()
                region = None
                scan = mode == "all" or (mode == "auto" and not text)
                if mode == "auto" and text:
                    images = list(islice(page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]), 2))
                    scan = bool(images)
                    if len(images) == 1 and images[0].level == 0:
                        region = images[0].get_bounds()
                if scan:
                    text = _ocr(result, label, _render(page, 2050, region), text)
                if not text and mode == "off":
                    result.warnings.append(f"{label} · Enable OCR to search scans.")
                result.add(label, text, scan)
            finally:
                page.close()


def extract(path, mode="auto", progress=lambda current, total: None):
    result = Extraction()
    ext = path.suffix.lower()
    if ext in NOTES:
        _text(path, result)
    elif ext in (".docx", ".pptx"):
        try:
            _office(path, result)
        except (KeyError, BadZipFile) as exc:
            raise ValueError("Invalid or password-protected Office document.") from exc
    elif ext == ".pdf":
        _pdf(path, result, mode, progress)
    elif ext in IMAGES:
        from PIL import Image

        with Image.open(path) as image:
            pages = image.n_frames if image.format == "TIFF" else 1
        for n in range(1, pages + 1):
            progress(n, pages)
            label = f"Page {n}" if pages > 1 else "Image"
            text = _ocr(result, label, _photo(path, n, 2050)) if mode != "off" else ""
            result.add(label, text, mode != "off")
        if mode == "off":
            result.warnings.append("Enable OCR to search this image.")
    else:
        raise ValueError("Unsupported format.")
    if not result.parts:
        result.add("Document", "")
        result.warnings.append("No readable text found.")
    return result


def render_indexed_page(key, seq, digest):
    """Run native file decoders outside the desktop process."""
    import sys
    from contextlib import closing

    from . import catalog

    with closing(catalog.connect(readonly=True)) as db:
        doc = catalog.document(db, key)
        if doc is None or not digest or doc["digest"] != digest or doc["state"] != "ready":
            return 1
        photo = preview(Path(doc["path"]) / doc["rel"], int(seq))
        if photo is None or not catalog.verified_path(doc):
            return 1
        photo.save(sys.stdout.buffer, format="PNG", compress_level=1)
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(render_indexed_page(*sys.argv[1:]))
