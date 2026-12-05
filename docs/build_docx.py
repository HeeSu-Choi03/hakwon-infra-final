"""docs/REPORT.md → docs/REPORT.docx. 실행: python docs/build_docx.py
지원: 제목(#~###), 표, 글머리(들여쓰기 2단), 인용, 이미지 ![](path), **굵게**, `코드`."""
import json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from docx.enum.text import WD_BREAK
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

SRC = Path(__file__).parent / "REPORT.md"
DST = SRC.with_suffix(".docx")
# 제출용 표지(학번 포함)는 gitignore된 cover.local.json이 있을 때만 submit/에 만든다. 저장소용 PDF에는 학번을 넣지 않는다.
COVER_LOCAL = SRC.parent / "cover.local.json"
COVER = {"과목": "인프라설계및구축", "분반": "1분반", "과제": "최종과제",
         "학과": "소프트웨어학과", "이름": "최희수", "제출일자": "2026.12.05"}
FONT = "맑은 고딕"


def set_font(style, size=None, bold=None, color=None):
    style.font.name = FONT
    style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    if size:
        style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if color:
        style.font.color.rgb = RGBColor.from_string(color)


def inline(p, text):
    for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**"):
            p.add_run(part[2:-2]).bold = True
        elif part.startswith("`"):
            r = p.add_run(part[1:-1])
            r.font.name = "Consolas"
            r.font.size = Pt(9)
        else:
            p.add_run(re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", part))  # 링크는 글자만


def shade(cell, hex_):
    tc = cell._tc.get_or_add_tcPr()
    s = OxmlElement("w:shd")
    s.set(qn("w:val"), "clear")
    s.set(qn("w:fill"), hex_)
    tc.append(s)


def table(doc, rows):
    rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = rows[0], [r for r in rows[2:]]
    t = doc.add_table(rows=1 + len(body), cols=len(head))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    # 열 너비를 글자 수에 비례해 나눈다(긴 설명 열이 좁아져 행이 길어지는 것 방지). 최소 1.6cm.
    need = [max(len(r[j]) if j < len(r) else 0 for r in [head] + body) ** 0.8 + 3 for j in range(len(head))]
    widths = [max(Cm(1.6), int(Cm(17) * n / sum(need))) for n in need]
    for i, row in enumerate([head] + body):
        for j, txt in enumerate(row[: len(head)]):
            c = t.cell(i, j)
            c.width = widths[j]
            c.paragraphs[0].paragraph_format.space_after = Pt(0)
            c.paragraphs[0].paragraph_format.line_spacing = 1.0
            inline(c.paragraphs[0], txt)
            for r in c.paragraphs[0].runs:
                r.font.size = Pt(9)
                if i == 0:
                    r.bold = True
            if i == 0:
                shade(c, "EDEDED")
    doc.add_paragraph()


def cover(doc, info):
    for t in (f"{info['과목']} {info['분반']}", info["과제"]):
        p = doc.add_paragraph()
        p.alignment = 1
        r = p.add_run(t)
        r.font.size = Pt(36)
    for _ in range(12):
        doc.add_paragraph()
    for k in ("학과", "학번", "이름", "제출일자"):
        if info.get(k):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(9.5)
            r = p.add_run(f"{k}: {info[k]}")
            r.font.size = Pt(16)
    r.add_break(WD_BREAK.PAGE)


def toc(doc):
    p = doc.add_paragraph()
    r = p.add_run("목차")
    r.bold, r.font.size = True, Pt(20)
    p = doc.add_paragraph()
    run = p.add_run()
    for tag, text in (("begin", None), (None, 'TOC \\o "1-2" \\h \\z \\u'), ("separate", None), ("end", None)):
        if tag:
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), tag)
        else:
            e = OxmlElement("w:instrText")
            e.set(qn("xml:space"), "preserve")
            e.text = text
        run._r.append(e)


def as_jpeg(f):
    """PDF 변환 때 Word가 PNG만 200ppi로 줄인다. JPEG는 그대로 넣으므로 고품질 JPEG로 바꿔 넣는다."""
    if f.suffix.lower() != ".png":
        return str(f)
    from PIL import Image
    out = Path(tempfile.mkdtemp()) / (f.stem + ".jpg")
    Image.open(f).convert("RGB").save(out, quality=95, subsampling=0)
    return str(out)


def to_pdf(docx, pdf):
    """Word로 목차 갱신 후 PDF. 구글 드라이브 경로에서는 Word가 멈춰 로컬 임시 폴더에서 변환한다."""
    import win32com.client
    tmp = Path(tempfile.mkdtemp())
    src, out = tmp / "r.docx", tmp / "r.pdf"
    shutil.copy(docx, src)
    w = win32com.client.DispatchEx("Word.Application")
    w.Visible, w.DisplayAlerts = False, 0
    try:
        d = w.Documents.Open(str(src))
        for sid in (-20, -21):  # wdStyleTOC1, wdStyleTOC2: 목차가 한 쪽에 들어가게
            pf = d.Styles(sid).ParagraphFormat
            pf.SpaceBefore, pf.SpaceAfter, pf.LineSpacingRule = 0, 0, 0
            d.Styles(sid).Font.Size = 9
        for t in d.TablesOfContents:
            t.Update()
        d.Save()
        d.ExportAsFixedFormat(str(out), 17, False, 0)  # 0 = 인쇄 품질(그림을 덜 압축)
        n = d.ComputeStatistics(2)
        d.Close(0)
    finally:
        w.Quit()
    shutil.copy(src, docx)
    shutil.copy(out, pdf)
    shutil.rmtree(tmp, ignore_errors=True)
    return n


def main():
    info = dict(COVER)
    if "--submit" in sys.argv:
        info.update(json.loads(COVER_LOCAL.read_text(encoding="utf-8")))
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    for m in ("left_margin", "right_margin"):
        setattr(sec, m, Cm(2.0))
    sec.top_margin = sec.bottom_margin = Cm(2.0)
    set_font(doc.styles["Normal"], 10.5)
    for lvl, size in ((0, 20), (1, 15), (2, 12.5)):
        name = "Title" if lvl == 0 else f"Heading {lvl}"
        set_font(doc.styles[name], size, True, "000000")
        doc.styles[name].paragraph_format.keep_with_next = True

    cover(doc, info)
    toc(doc)
    lines = SRC.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if s.startswith("```"):  # 코드 블록
            j = i + 1
            while not lines[j].strip().startswith("```"):
                j += 1
            p = doc.add_paragraph()
            r = p.add_run("\n".join(lines[i + 1 : j]))
            r.font.name, r.font.size = "Consolas", Pt(8.5)
            i = j + 1
            continue
        if s.startswith("|"):
            j = i
            while j < len(lines) and lines[j].strip().startswith("|"):
                j += 1
            table(doc, lines[i:j])
            i = j
            continue
        m = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", s)
        if m:
            # 캡처는 글자가 읽히는 선에서 줄이고, 직접 그린 구성도는 전체 폭
            doc.add_picture(as_jpeg(SRC.parent / m.group(2)), width=Cm(15 if "screenshots" in m.group(2) else 17 if "architecture" in m.group(2) else 14))
            doc.paragraphs[-1].alignment = 1
            if m.group(1):
                cap = doc.add_paragraph()
                cap.alignment = 1
                r = cap.add_run(m.group(1))
                r.italic, r.font.size = True, Pt(9)
        elif s.startswith("#"):
            n = len(s) - len(s.lstrip("#"))
            if n == 1:  # 제목: Title 스타일은 파란 밑줄이 붙어 일반 단락으로
                r = doc.add_paragraph().add_run(s.lstrip("# "))
                r.bold, r.font.size = True, Pt(20)
                r._parent.paragraph_format.page_break_before = True  # 목차 쪽에 붙지 않게
            else:
                if n == 2:  # 새 장 직전의 빈 단락은 지운다(그것만 넘어가 빈 쪽이 생김)
                    body = doc.element.body
                    while True:
                        last = body[-2] if body[-1].tag.endswith("sectPr") else body[-1]
                        if not (last.tag.endswith("}p") and not "".join(last.itertext()).strip()):
                            break
                        body.remove(last)
                h = doc.add_heading(s.lstrip("# "), level=n - 1)
                if n == 2 and not s.lstrip("# ").startswith("1."):
                    h.paragraph_format.page_break_before = True  # 장이 바뀌면 새 쪽에서
                for r in h.runs:
                    r.font.color.rgb = RGBColor(0, 0, 0)
        elif s.startswith(">"):
            p = doc.add_paragraph()
            inline(p, s.lstrip("> "))
            for r in p.runs:
                r.italic = True
                r.font.color.rgb = RGBColor(0, 0, 0)
        elif re.match(r"^\s*(- |\d+\. )", ln):
            indent = (len(ln) - len(ln.lstrip())) // 2
            num = re.match(r"^\s*(\d+)\. ", ln)
            if num:  # 자동 번호는 문서 전체로 이어져 9부터 시작하는 문제가 있어 글자로 쓴다
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.6 + 0.6 * indent)
                p.paragraph_format.first_line_indent = Cm(-0.6)
                inline(p, f"{num.group(1)}. " + ln[num.end():])
            else:
                p = doc.add_paragraph(style="List Bullet" + (" 2" if indent else ""))
                inline(p, ln.lstrip()[2:])
        elif s:
            inline(doc.add_paragraph(), s)
        i += 1
    doc.settings.element.append(OxmlElement("w:doNotAutoCompressPictures"))  # Word가 그림을 220ppi로 줄이지 않게
    if "--submit" in sys.argv:
        out = SRC.parent.parent / "submit"
        out.mkdir(exist_ok=True)
        dst = out / "REPORT.docx"
        doc.save(dst)
        print("pages", to_pdf(dst, out / "REPORT.pdf"), out)
    else:
        doc.save(DST)
        print("pages", to_pdf(DST, DST.with_suffix(".pdf")), DST)


if __name__ == "__main__":
    main()
