# -*- coding: utf-8 -*-
"""P2 smoke: docx/pdf script upload extract + /api/upload path (no live Comfy / no XGC)."""
from __future__ import print_function
import base64
import io
import os
import sys
import tempfile
import traceback

DESK = r"E:\ComfyUI-aki\ComfyUI-aki-v3.2\drama_desktop"
sys.path.insert(0, DESK)

PASS = 0
FAIL = 0


def check(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", msg)
    else:
        FAIL += 1
        print("FAIL", msg)


def main():
    import script_extract
    from script_extract import ScriptExtractError

    # --- deps ---
    try:
        import docx
        check(True, "python-docx importable")
    except ImportError:
        check(False, "python-docx missing (stdlib fallback still ok)")
    try:
        import pypdf
        check(True, "pypdf importable (%s)" % getattr(pypdf, "__version__", "?"))
    except ImportError:
        check(False, "pypdf missing")

    sample = "第一场\n沈知微推开木门。\n陆砚舟：你终于来了。\n"

    # --- txt/md unchanged ---
    t, k = script_extract.extract_script("a.txt", sample.encode("utf-8"))
    check(k == "text" and "沈知微" in t, "txt extract")
    t, k = script_extract.extract_script("a.md", ("# 标题\n\n" + sample).encode("utf-8"))
    check(k == "text" and "陆砚舟" in t, "md extract")
    t, k = script_extract.extract_script("a.txt", sample.encode("gb18030"))
    check("沈知微" in t, "gb18030 txt")

    # --- docx via python-docx ---
    import docx
    buf = io.BytesIO()
    d = docx.Document()
    for line in sample.strip().split("\n"):
        d.add_paragraph(line)
    d.save(buf)
    docx_bytes = buf.getvalue()
    t, k = script_extract.extract_script("剧本.docx", docx_bytes)
    check(k == "docx" and "沈知微" in t and "陆砚舟" in t, "docx extract via lib: %r" % t[:40])

    # stdlib path forced
    t2 = script_extract._extract_docx_stdlib(docx_bytes)
    check("沈知微" in t2, "docx stdlib fallback")

    # bad docx
    try:
        script_extract.extract_script("x.docx", b"not-a-zip")
        check(False, "bad docx should raise")
    except ScriptExtractError as e:
        check("docx" in str(e).lower() or "ZIP" in str(e) or "有效" in str(e),
              "bad docx error: %s" % e)

    # --- pdf via pypdf reportlab? may not have reportlab — build minimal PDF manually ---
    # Minimal PDF with one page and Chinese is hard without fonts; use ASCII + Chinese via pypdf writer if available
    pdf_bytes = None
    try:
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject, ArrayObject

        # Build a very simple PDF using pypdf PageObject blank + not helpful for text.
        # Prefer reportlab if present; else handcraft ASCII PDF then separately test Chinese via docx-only.
    except Exception:
        pass

    # Handcrafted simple ASCII PDF (Type1 Helvetica)
    # Chinese won't round-trip here; separate Chinese check uses docx + pypdf on a generated file if possible.
    ascii_script = "Shot 1\nShen opens the door.\nLu: You finally came.\n"
    # Build minimal PDF
    content = b"BT /F1 12 Tf 72 720 Td (" + ascii_script.replace("\n", "\\n").encode("latin-1") + b") Tj ET"
    # Better: multiple Tj lines
    lines = ascii_script.strip().split("\n")
    parts = [b"BT /F1 12 Tf 50 750 Td"]
    for i, line in enumerate(lines):
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if i == 0:
            parts.append(("(%s) Tj" % esc).encode("latin-1"))
        else:
            parts.append(("0 -16 Td (%s) Tj" % esc).encode("latin-1"))
    parts.append(b"ET")
    stream = b"\n".join(parts)
    objects = []
    objects.append(b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n")
    objects.append(b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n")
    objects.append(
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj\n"
    )
    objects.append(
        b"4 0 obj<< /Length %d >>stream\n%b\nendstream\nendobj\n" % (len(stream), stream)
    )
    objects.append(b"5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(("xref\n0 %d\n" % (len(objects) + 1)).encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(("%010d 00000 n \n" % off).encode("ascii"))
    pdf.extend(
        ("trailer<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
         % (len(objects) + 1, xref_pos)).encode("ascii")
    )
    pdf_bytes = bytes(pdf)
    t, k = script_extract.extract_script("s.pdf", pdf_bytes)
    check(k == "pdf" and "Shen opens" in t and "Lu:" in t, "pdf ascii extract: %r" % t[:60])

    # bad pdf
    try:
        script_extract.extract_script("x.pdf", b"%PDF-1.4\n% empty junk without text streams")
        check(False, "empty-ish pdf should raise or empty-error")
    except ScriptExtractError as e:
        check("pdf" in str(e).lower() or "文字" in str(e), "bad/empty pdf error: %s" % e)

    try:
        script_extract.extract_script("x.pdf", b"PK\x03\x04notpdf")
        check(False, "non-pdf as pdf should raise")
    except ScriptExtractError as e:
        check("%PDF" in str(e) or "PDF" in str(e), "non-pdf header error: %s" % e)

    # unsupported
    try:
        script_extract.extract_script("x.docx.doc", b"abc")
        # .doc not supported (ext is .doc) — wait, splitext of x.docx.doc is .doc
        check(False, "should reject .doc")
    except ScriptExtractError as e:
        check(".doc" in str(e) or "不支持" in str(e), "reject .doc: %s" % e)

    try:
        script_extract.extract_script("x.rtf", b"abc")
        check(False, "should reject .rtf")
    except ScriptExtractError as e:
        check("不支持" in str(e), "reject .rtf: %s" % e)

    # --- App.handle_upload integration (no server) ---
    # Importing app.py starts a lot; call the bound method carefully.
    # Prefer importing script path used by app after patch.
    import importlib.util
    # Just test via monkey: recreate _handle_upload logic lightly by importing app symbols
    os.environ.setdefault("DRAMA_DESKTOP_SMOKE", "1")
    # Avoid binding port: import modules used by extract only already done.
    # Load app as module without running main — app.py has `if __name__` guard hopefully.
    spec = importlib.util.spec_from_file_location("drama_app_smoke", os.path.join(DESK, "app.py"))
    # Importing app may be heavy; instead unit-test the patched function source presence + call extract as app does.
    with open(os.path.join(DESK, "app.py"), "r", encoding="utf-8") as f:
        src = f.read()
    check("import script_extract" in src, "app imports script_extract")
    check("script_extract.extract_script" in src, "app calls extract_script")
    check('raise WorkflowError(str(e))' in src, "app maps ScriptExtractError")

    # Simulate handle_upload body
    class Fake:
        pass

    # Import App helpers by execing just what we need — or import app module.
    # app.py on import may set up logging etc. Try.
    old_argv = sys.argv[:]
    sys.argv = [sys.argv[0], "--help"]  # may still parse at main only
    try:
        # Prevent accidental server: only import if guarded
        if 'if __name__ == "__main__"' in src or "if __name__ == '__main__'" in src:
            import importlib
            # Use runpy? simpler: call extract the same way handle_upload does
            raw = docx_bytes
            text, kind = script_extract.extract_script("剧本.docx", raw)
            b64 = base64.b64encode(raw).decode("ascii")
            check(len(b64) > 20 and kind == "docx", "upload body ready docx")
            raw_pdf = pdf_bytes
            text, kind = script_extract.extract_script("剧本.pdf", raw_pdf)
            check(kind == "pdf" and "Shen" in text, "upload body ready pdf")
        else:
            check(False, "app has no main guard")
    finally:
        sys.argv = old_argv

    # UI source checks
    page = r"E:\漫剧工作流\desktop-ui\src\pages\ScriptSetupPage.tsx"
    with open(page, "r", encoding="utf-8") as f:
        ui = f.read()
    check(".docx" in ui and ".pdf" in ui, "UI mentions docx/pdf")
    check("application/pdf" in ui, "UI accept includes application/pdf")
    check("只认 .txt / .md / .docx / .pdf" in ui, "UI error string updated")

    # py_compile
    import py_compile
    try:
        py_compile.compile(os.path.join(DESK, "script_extract.py"), doraise=True)
        py_compile.compile(os.path.join(DESK, "app.py"), doraise=True)
        check(True, "py_compile script_extract + app")
    except Exception as e:
        check(False, "py_compile: %s" % e)

    # Write sample files for manual UI try
    samples = os.path.join(r"E:\漫剧工作流\_reports", "_p2_upload_samples")
    os.makedirs(samples, exist_ok=True)
    with open(os.path.join(samples, "sample_script.txt"), "w", encoding="utf-8") as f:
        f.write(sample)
    with open(os.path.join(samples, "sample_script.docx"), "wb") as f:
        f.write(docx_bytes)
    with open(os.path.join(samples, "sample_script.pdf"), "wb") as f:
        f.write(pdf_bytes)
    check(os.path.isfile(os.path.join(samples, "sample_script.docx")), "wrote sample docx")
    check(os.path.isfile(os.path.join(samples, "sample_script.pdf")), "wrote sample pdf")

    print("====")
    print("PASS %d  FAIL %d" % (PASS, FAIL))
    if FAIL:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(2)