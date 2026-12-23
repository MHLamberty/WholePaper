"""Find text blocks, figures, tables and equations with Docling's layout model.

The model supplies boxes and types only. It never supplies text.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from .checks import Block

CROP = {"picture", "chart", "table", "formula", "document_index"}
FURNITURE = {"page_header", "page_footer"}
WRAPPER = {"form", "key_value_region"}
LOW = {"section_header", "title", "code", "form", "key_value_region", "document_index"}


def name_of(label):
    return str(label).lower().replace("-", "_").replace(" ", "_").replace("(", "").replace(")", "")


class Engine:
    def __init__(self, folder, threads=4):
        import onnxruntime as ort      # slow to load, so only when needed
        folder = Path(folder)
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"])
        config = json.loads((folder / "config.json").read_text(encoding="utf8"))
        self.labels = {int(k): name_of(v) for k, v in config["id2label"].items()}
        pre = json.loads((folder / "preprocessor_config.json").read_text(encoding="utf8"))
        self.size = (pre["size"]["width"], pre["size"]["height"])

    def detect(self, page):
        """Boxes in PDF points, as (name, score, box)."""
        width, height = page.get_size()
        img = page.render(scale=2).to_pil().convert("RGB")
        a = np.asarray(img.resize(self.size, Image.BILINEAR), np.uint8)
        feed = {"images": a.transpose(2, 0, 1)[None],
                "orig_target_sizes": np.array([[img.width, img.height]], np.int64)}
        labels, boxes, scores = self.session.run(None, feed)[:3]
        out = []
        kx, ky = width / img.width, height / img.height
        for k, (x0, y0, x1, y1), s in zip(labels[0], boxes[0], scores[0]):
            name = self.labels[int(k)]
            if s >= (0.45 if name in LOW else 0.5) and name not in WRAPPER:
                out.append((name, float(s), (float(x0) * kx, height - float(y1) * ky, float(x1) * kx, height - float(y0) * ky)))
        return out


def area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def shared(a, b):
    return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def kind(name):
    return "crop" if name in CROP else "furniture" if name in FURNITURE else "text"


def single(found):
    """Drop boxes that repeat another box, and text boxes inside a picture or table."""
    keep = []
    for n, s, b in sorted(found, key=lambda f: (kind(f[0]) != "crop", -area(f[2]))):
        if not any(shared(b, k.box) > 0.8 * area(b) for k in keep):
            keep.append(Block(n, kind(n), b))
    return keep


