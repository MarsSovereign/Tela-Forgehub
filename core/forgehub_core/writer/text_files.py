"""The words in a script file: plain text in whatever encoding it was saved, or a Word document."""
from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LIMIT = 30_000_000


def _docx(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.getinfo("word/document.xml").file_size > LIMIT:
            raise ValueError("too large")
        doc = z.read("word/document.xml")
    if b"<!DOCTYPE" in doc[:2000]:
        raise ValueError("not a Word document")
    rows = []
    for p in ElementTree.fromstring(doc).iter(W + "p"):
        rows.append("".join(x.text or "" if x.tag == W + "t" else "\t" if x.tag == W + "tab" else "\n" if x.tag in (W + "br", W + "cr") else "" for x in p.iter()))
    return "\n".join(rows)


def words_in(name: str, raw: bytes) -> str:
    if len(raw) > LIMIT:
        raise ValueError("too large")
    if name.lower().endswith(".docx"):
        try:
            text = _docx(raw)
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
            raise ValueError("not a Word document") from e
    elif raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", "replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gb18030", "replace")
    if "\0" in text:
        raise ValueError("not a text")
    return re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
