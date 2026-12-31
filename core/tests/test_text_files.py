import io
import zipfile

import pytest

from forgehub_core.writer.text_files import words_in


def docx(body: str) -> bytes:
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return f.getvalue()


@pytest.mark.parametrize("code", ["utf-8", "utf-8-sig", "utf-16", "gb18030"])
def test_text_in_any_encoding(code):
    assert words_in("剧本.txt", "第一场\r\n夜，雪。\r\n\r\n\r\n\r\n老周：来了？".encode(code)) == "第一场\n夜，雪。\n\n老周：来了？"


def test_a_word_document():
    raw = docx("<w:p><w:r><w:t>第一</w:t></w:r><w:r><w:t>场</w:t></w:r></w:p><w:p><w:r><w:t>老周：</w:t><w:br/><w:t>来了？</w:t></w:r></w:p>")
    assert words_in("a.DOCX", raw) == "第一场\n老周：\n来了？"
    for bad in (b"PK nothing", b""):
        with pytest.raises(ValueError):
            words_in("a.docx", bad)
    with pytest.raises(ValueError):
        words_in("a.txt", b"\x00\x01\x02")
