# -*- coding: utf-8 -*-
"""剧本文件 → 纯文本（srt/txt/md/docx/pdf）。

供 /api/upload 使用。优先本地已装依赖：
  - docx: python-docx；否则 stdlib zipfile + xml
  - pdf : pypdf；否则极简 content-stream 抽取（中文/嵌入字体常失败）
"""
from __future__ import annotations

import io
import os
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET

SCRIPT_TEXT_EXTS = (".txt", ".md", ".text", ".markdown", ".srt")
SCRIPT_DOCX_EXTS = (".docx",)
SCRIPT_PDF_EXTS = (".pdf",)
SCRIPT_EXTS = SCRIPT_TEXT_EXTS + SCRIPT_DOCX_EXTS + SCRIPT_PDF_EXTS

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class ScriptExtractError(ValueError):
    """可直接展示给用户的抽取失败。"""


def _normalize(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{4,}", "\n\n\n", text).strip()
    return text


def _ext_of(name: str) -> str:
    base = os.path.basename(name or "")
    _, ext = os.path.splitext(base)
    return ext.lower()


def extract_docx(raw: bytes) -> str:
    if not raw:
        raise ScriptExtractError("docx 文件是空的")
    # 优先 python-docx
    try:
        import docx  # type: ignore
        doc = docx.Document(io.BytesIO(raw))
        parts = []
        for p in doc.paragraphs:
            parts.append(p.text or "")
        # 表格里的台词也别丢
        for table in doc.tables:
            for row in table.rows:
                cells = [(c.text or "").strip() for c in row.cells]
                cells = [c for c in cells if c]
                if cells:
                    parts.append("\t".join(cells))
        text = "\n".join(parts)
        if text.strip():
            return text
    except ImportError:
        pass
    except Exception as e:
        # 坏文件：再试 stdlib；仍失败再抛
        stdlib_err = e
        try:
            return _extract_docx_stdlib(raw)
        except Exception:
            raise ScriptExtractError("无法读取 docx：%s" % stdlib_err) from e
    # python-docx 得到空串，或未装包 → stdlib
    try:
        return _extract_docx_stdlib(raw)
    except ScriptExtractError:
        raise
    except Exception as e:
        raise ScriptExtractError("无法读取 docx：%s" % e) from e


def _extract_docx_stdlib(raw: bytes) -> str:
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as e:
        raise ScriptExtractError("不是有效的 docx（ZIP 损坏或扩展名不对）") from e
    try:
        with zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                raise ScriptExtractError("不是有效的 docx（缺少 word/document.xml）")
            xml_bytes = zf.read("word/document.xml")
    except ScriptExtractError:
        raise
    except Exception as e:
        raise ScriptExtractError("读取 docx 失败：%s" % e) from e
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise ScriptExtractError("docx 内部 XML 损坏：%s" % e) from e
    p_tag = "{%s}p" % _W_NS
    t_tag = "{%s}t" % _W_NS
    paras = []
    for p in root.iter(p_tag):
        texts = [(t.text or "") for t in p.iter(t_tag)]
        paras.append("".join(texts))
    text = "\n".join(paras)
    if not text.strip():
        raise ScriptExtractError("docx 里没有可提取的文字（可能是空文档或纯图片）")
    return text


def extract_pdf(raw: bytes) -> str:
    if not raw:
        raise ScriptExtractError("pdf 文件是空的")
    if not raw.startswith(b"%PDF"):
        raise ScriptExtractError("不是有效的 PDF（文件头不是 %PDF）")
    # 优先 pypdf
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(io.BytesIO(raw), strict=False)
        parts = []
        for page in reader.pages:
            try:
                parts.append(page.extract_text() or "")
            except Exception:
                parts.append("")
        text = "\n".join(parts)
        if text.strip():
            return text
        # pypdf 空结果 → 再试极简；仍空则明确报错
        try:
            fb = _extract_pdf_stdlib(raw)
            if fb.strip():
                return fb
        except Exception:
            pass
        raise ScriptExtractError(
            "pdf 未能抽出文字（可能是扫描件/图片型 PDF，或字体未嵌入 ToUnicode）。"
            "请另存为可复制文字的 PDF，或导出为 .txt/.docx 再上传。"
        )
    except ImportError:
        pass
    except ScriptExtractError:
        raise
    except Exception as e:
        # pypdf 解析失败，试 fallback
        try:
            return _extract_pdf_stdlib(raw)
        except ScriptExtractError:
            raise
        except Exception:
            raise ScriptExtractError("无法读取 pdf：%s" % e) from e
    return _extract_pdf_stdlib(raw)


_PDF_Tj = re.compile(rb"\((?:\\.|[^\\)])*\)\s*Tj")
_PDF_TJ = re.compile(rb"\[(.*?)\]\s*TJ", re.DOTALL)
_PDF_STR = re.compile(rb"\((?:\\.|[^\\)])*\)")
_PDF_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)


def _pdf_unescape(s: bytes) -> str:
    # PDF literal string escapes
    out = bytearray()
    i = 0
    while i < len(s):
        c = s[i]
        if c == 0x5C and i + 1 < len(s):  # \
            n = s[i + 1]
            if n in b"nrtbf()\\":
                mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9,
                           ord("b"): 8, ord("f"): 12, ord("("): 40,
                           ord(")"): 41, ord("\\"): 92}
                out.append(mapping.get(n, n))
                i += 2
                continue
            if 0x30 <= n <= 0x37:  # octal
                j = i + 1
                octal = b""
                while j < len(s) and len(octal) < 3 and 0x30 <= s[j] <= 0x37:
                    octal += bytes([s[j]])
                    j += 1
                out.append(int(octal, 8) & 0xFF)
                i = j
                continue
            out.append(n)
            i += 2
            continue
        out.append(c)
        i += 1
    for enc in ("utf-8", "latin-1", "gb18030"):
        try:
            return out.decode(enc)
        except UnicodeDecodeError:
            continue
    return out.decode("utf-8", "replace")


def _pdf_strings_from_content(content: bytes) -> list:
    chunks = []
    for m in _PDF_Tj.finditer(content):
        lit = m.group(0)
        sm = _PDF_STR.search(lit)
        if sm:
            chunks.append(_pdf_unescape(sm.group(0)[1:-1]))
    for m in _PDF_TJ.finditer(content):
        inner = m.group(1)
        for sm in _PDF_STR.finditer(inner):
            chunks.append(_pdf_unescape(sm.group(0)[1:-1]))
    return chunks


def _extract_pdf_stdlib(raw: bytes) -> str:
    parts = []
    for m in _PDF_STREAM.finditer(raw):
        data = m.group(1)
        # 常见 FlateDecode
        candidates = [data]
        try:
            candidates.insert(0, zlib.decompress(data))
        except Exception:
            pass
        # 有的 PDF 在 filter 声明前带换行差异，再试跳过 zlib header 变体
        if data.startswith(b"\r\n"):
            try:
                candidates.insert(0, zlib.decompress(data[2:]))
            except Exception:
                pass
        for cand in candidates:
            chunks = _pdf_strings_from_content(cand)
            if chunks:
                parts.append("".join(chunks))
                break
    # 也扫未压缩的页面内容（少数简单 PDF）
    if not parts:
        parts.extend(_pdf_strings_from_content(raw))
    text = "\n".join(parts)
    if not text.strip():
        raise ScriptExtractError(
            "pdf 未能抽出文字（无 pypdf 时仅支持简单文字型 PDF；"
            "扫描件请先 OCR，或另存 .txt/.docx）。"
        )
    return text



def strip_srt_cues(text: str) -> str:
    """SRT → 纯台词（与前端 parseSrtToText 对齐）。"""
    out = []
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        t = line.strip()
        if not t:
            continue
        if re.match(r"^\d+$", t):
            continue
        if re.match(r"^\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s*-->\s*\d{1,2}:\d{2}:\d{2}", t):
            continue
        out.append(re.sub(r"<[^>]+>", "", t))
    return "\n".join(out).strip()

def extract_script(name: str, raw: bytes, decode_text_fn=None) -> tuple:
    """根据扩展名抽取纯文本。

    返回 (text, kind) kind ∈ {"text","srt","docx","pdf"}。
    不支持的扩展名 / 坏文件抛 ScriptExtractError。
    """
    ext = _ext_of(name)
    if not ext:
        raise ScriptExtractError("文件没有扩展名（请用 .srt / .txt / .md / .docx / .pdf）")
    if ext in SCRIPT_TEXT_EXTS:
        if decode_text_fn is None:
            # 本地兜底：utf-8 → gb18030
            def decode_text_fn(b):  # noqa: N806 — 与 app.decode_text 同形
                for enc in ("utf-8-sig", "utf-8", "gb18030", "big5"):
                    try:
                        return b.decode(enc)
                    except (UnicodeDecodeError, LookupError):
                        continue
                return b.decode("utf-8", "replace")
        text = decode_text_fn(raw or b"")
        text = _normalize(text)
        if ext == ".srt":
            text = strip_srt_cues(text)
            return text, "srt"
        return text, "text"
    if ext in SCRIPT_DOCX_EXTS:
        return _normalize(extract_docx(raw or b"")), "docx"
    if ext in SCRIPT_PDF_EXTS:
        return _normalize(extract_pdf(raw or b"")), "pdf"
    raise ScriptExtractError(
        "不支持的文件类型：%s（只认 .srt / .txt / .md / .docx / .pdf）" % (ext or "无扩展名")
    )
