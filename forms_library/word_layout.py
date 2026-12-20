"""
توسيع عمود «رقم الجلوس / Seat No.» في جدول حالات تعديل الدرجات ليتسع للرقم كاملًا،
على حساب عرض جدول «الملاحظات الفنية» المجاور، مع الإبقاء على المسافة بين الجدولين كما هي.

- الاستمارات العربية: جدول الدرجات يمين الصفحة (جدول عائم)، فيتمدد نحو اليسار،
  ويضيق مربع الملاحظات الفنية (يسار الصفحة) من جهته اليمنى بالمقدار نفسه.
- الاستمارات الإنجليزية: جدول الدرجات يسار الصفحة داخل مربع نص، فيتمدد نحو اليمين،
  ويضيق مربع الملاحظات (يمين الصفحة) من جهته اليسرى بالمقدار نفسه.
"""

from docx.oxml.ns import qn

SEAT_TARGET = 1500  # عرض عمود رقم الجلوس بوحدة twips (≈ 2.65 سم) يتسع لرقم من 9–10 خانات
EMU_PER_TWIP = 635
TABLE_GAP = 160  # مسافة إضافية (≈ 3 مم) بين جدول الدرجات وجدول الملاحظات

_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _text(el):
    import re
    return re.sub(r"[ـً-ْ]", "", "".join(t.text or "" for t in el.iter(qn("w:t"))))


def _kind(tbl):
    s = _text(tbl)
    if ("رقم" in s and "الجلوس" in s) or "Seat No" in s:
        return "seat"
    if ((("الملاحظ" in s or "الملحوظ" in s) and "الفني" in s and "أداة التقويم" in s)
            or "Comments on Teacher" in s):
        return "notes"
    return None


def _anchor(tbl):
    for a in tbl.iterancestors():
        if a.tag == _WP + "anchor" or a.tag == _WP + "inline":
            return a
        if a.tag == qn("w:pict"):
            return "vml"
    return None


def _grid(tbl):
    return tbl.find(qn("w:tblGrid")).findall(qn("w:gridCol"))


def _resize_column(tbl, col, delta):
    """تغيير عرض عمود في الجدول (الشبكة وعرض الجدول وعرض كل خلية تغطي العمود)."""
    cols = _grid(tbl)
    if col >= len(cols):
        return False
    w = int(cols[col].get(qn("w:w")))
    if w + delta < 300:
        return False
    cols[col].set(qn("w:w"), str(w + delta))
    tblw = tbl.find(qn("w:tblPr")).find(qn("w:tblW"))
    if tblw is not None and tblw.get(qn("w:type")) == "dxa" and int(tblw.get(qn("w:w")) or 0) > 0:
        tblw.set(qn("w:w"), str(int(tblw.get(qn("w:w"))) + delta))
    for tr in tbl.findall(qn("w:tr")):
        idx = 0
        trpr = tr.find(qn("w:trPr"))
        if trpr is not None and trpr.find(qn("w:gridBefore")) is not None:
            idx = int(trpr.find(qn("w:gridBefore")).get(qn("w:val")))
        for tc in tr.findall(qn("w:tc")):
            tcpr = tc.find(qn("w:tcPr"))
            span = 1
            if tcpr is not None and tcpr.find(qn("w:gridSpan")) is not None:
                span = int(tcpr.find(qn("w:gridSpan")).get(qn("w:val")))
            if idx <= col < idx + span and tcpr is not None:
                tcw = tcpr.find(qn("w:tcW"))
                if tcw is not None and tcw.get(qn("w:type")) == "dxa":
                    tcw.set(qn("w:w"), str(int(tcw.get(qn("w:w"))) + delta))
            idx += span
    return True


def _resize_anchor(anchor, delta_twips, shift_twips=0):
    """تغيير عرض مربع النص (وإزاحته أفقيًا عند الحاجة)."""
    d = delta_twips * EMU_PER_TWIP
    ext = anchor.find(_WP + "extent")
    if ext is not None:
        ext.set("cx", str(int(ext.get("cx")) + d))
    for x in anchor.iter(_A + "ext"):
        if x.get("cx") is not None and x.getparent().tag == _A + "xfrm":
            x.set("cx", str(int(x.get("cx")) + d))
    if shift_twips and anchor.tag == _WP + "anchor":
        off = anchor.find(_WP + "positionH")
        off = off.find(_WP + "posOffset") if off is not None else None
        if off is not None:
            off.text = str(int(off.text) + shift_twips * EMU_PER_TWIP)


def widen_seat_column(document, target=SEAT_TARGET):
    body = document.element.body
    seats, notes = [], []
    for tbl in body.iter(qn("w:tbl")):
        k = _kind(tbl)
        if k == "seat":
            seats.append(tbl)
        elif k == "notes":
            notes.append(tbl)
    if not seats or not notes:
        return document

    main_seat = next((t for t in seats if _anchor(t) != "vml"), seats[0])
    current = int(_grid(main_seat)[0].get(qn("w:w")))
    delta = max(target - current, 0)
    # مسافة فاصلة إضافية بين جدول الدرجات وجدول الملاحظات حتى لا يتلامسا
    shrink = delta + TABLE_GAP

    # الجدول الرئيسي للملاحظات (خارج نسخة VML الاحتياطية) وأعرض أعمدته
    main_notes = [t for t in notes if _anchor(t) not in (None, "vml")] or [t for t in notes if _anchor(t) != "vml"]
    if not main_notes:
        return document
    ncols = [int(c.get(qn("w:w"))) for c in _grid(main_notes[0])]
    ncol = ncols.index(max(ncols))
    if ncols[ncol] - shrink < 2500:
        return document

    rtl = main_seat.find(qn("w:tblPr")).find(qn("w:bidiVisual")) is not None

    # 1) عمود رقم الجلوس (في كل نسخ الجدول)
    for t in seats:
        if delta:
            _resize_column(t, 0, delta)
    # 2) عمود الملاحظات (في كل نسخ الجدول)
    for t in notes:
        cols = _grid(t)
        if len(cols) == len(ncols):
            _resize_column(t, ncol, -shrink)

    # 3) الحاويات
    seat_anchor = _anchor(main_seat)
    if seat_anchor is None:
        # جدول عائم في متن المستند
        pos = main_seat.find(qn("w:tblPr")).find(qn("w:tblpPr"))
        if pos is not None and rtl and pos.get(qn("w:tblpX")) is not None:
            pos.set(qn("w:tblpX"), str(int(pos.get(qn("w:tblpX"))) - delta))
    elif seat_anchor != "vml":
        _resize_anchor(seat_anchor, delta, shift_twips=-delta if rtl else 0)

    for t in main_notes:
        a = _anchor(t)
        if a in (None, "vml"):
            continue
        # العربية: الملاحظات يسار ← تضيق من اليمين (الحافة اليسرى ثابتة)
        # الإنجليزية: الملاحظات يمين ← تضيق من اليسار (الحافة اليمنى ثابتة)
        _resize_anchor(a, -shrink, shift_twips=0 if rtl else shrink)
        break
    return document


# ------------------------------------------------------------------
# جدول بيانات المعلم: خانة «تخصص المعلم» تتسع للنص
# ------------------------------------------------------------------
LABEL_MIN = 1350    # أقل عرض لعمود العناوين (الاسم، رقم الملف، تخصص المعلم، المحافظة)
VALUE_TARGET = 1800  # العرض المطلوب لعمود القيم (رقم الملف، التخصص، المحافظة)


def _cell_text(tc):
    return "".join(t.text or "" for t in tc.iter(qn("w:t")))


def _shrink_cell_font(tc, half_points):
    for r in tc.iter(qn("w:r")):
        rpr = r.find(qn("w:rPr"))
        if rpr is None:
            rpr = r.makeelement(qn("w:rPr"), {})
            r.insert(0, rpr)
        for tag in ("w:sz", "w:szCs"):
            el = rpr.find(qn(tag))
            if el is None:
                el = rpr.makeelement(qn(tag), {})
                rpr.append(el)
            cur = int(el.get(qn("w:val")) or 0)
            if not cur or cur > half_points:
                el.set(qn("w:val"), str(half_points))


def fit_teacher_table(document):
    for tbl in document.element.body.iter(qn("w:tbl")):
        txt = _text(tbl)
        if "بيانات" not in txt or "تخصص" not in txt or _anchor(tbl) == "vml":
            continue
        cols = _grid(tbl)
        if len(cols) != 4:
            continue
        w0, w1 = int(cols[0].get(qn("w:w"))), int(cols[1].get(qn("w:w")))
        give = min(max(VALUE_TARGET - w1, 0), max(w0 - LABEL_MIN, 0))
        if give > 0:
            _resize_column(tbl, 0, -give)
            _resize_column(tbl, 1, give)
            tblw = tbl.find(qn("w:tblPr")).find(qn("w:tblW"))
            if tblw is not None and tblw.get(qn("w:type")) == "dxa" and int(tblw.get(qn("w:w")) or 0) > 0:
                tblw.set(qn("w:w"), str(int(tblw.get(qn("w:w")))))  # المجموع لم يتغير
        # التخصص الطويل: تصغير الخط قليلًا ليبقى في سطر واحد
        width = int(_grid(tbl)[1].get(qn("w:w")))
        for tr in tbl.findall(qn("w:tr")):
            tcs = tr.findall(qn("w:tc"))
            for i, tc in enumerate(tcs[:-1]):
                if "تخصص" in _text(tc):
                    val = tcs[i + 1]
                    n = len(_cell_text(val).strip())
                    capacity = width / 110  # حروف تقريبًا بخط 11
                    if n > capacity * 1.25:
                        _shrink_cell_font(val, 16)   # 8pt
                    elif n > capacity:
                        _shrink_cell_font(val, 18)   # 9pt
    return document


# ------------------------------------------------------------------
# جدول «برامج الإنماء المهني»: يبدأ من يمين الصفحة بمحاذاة جدول الدرجات
# ------------------------------------------------------------------
def _set_pos_page(anchor, twips):
    ph = anchor.find(_WP + "positionH")
    if ph is None:
        return
    for ch in list(ph):
        ph.remove(ch)
    ph.set("relativeFrom", "page")
    off = ph.makeelement(_WP + "posOffset", {})
    off.text = str(int(twips) * EMU_PER_TWIP)
    ph.append(off)


def align_development_table(document):
    body = document.element.body
    seat_right = None
    for tbl in body.iter(qn("w:tbl")):
        if _kind(tbl) == "seat" and _anchor(tbl) is None:
            pos = tbl.find(qn("w:tblPr")).find(qn("w:tblpPr"))
            if pos is not None and pos.get(qn("w:horzAnchor")) == "page" and pos.get(qn("w:tblpX")):
                seat_right = int(pos.get(qn("w:tblpX"))) + sum(int(c.get(qn("w:w"))) for c in _grid(tbl))
            break
    if seat_right is None:
        return document  # الاستمارات الإنجليزية: لا تغيير
    dev_left = None
    for tbl in body.iter(qn("w:tbl")):
        a = _anchor(tbl)
        if a in (None, "vml") or "برامج الإنماء" not in _text(tbl):
            continue
        width = sum(int(c.get(qn("w:w"))) for c in _grid(tbl))
        dev_left = seat_right - width - 144
        _set_pos_page(a, dev_left)
        break
    if dev_left is None:
        return document
    # مربع «مدير المدرسة / الختم» يبقى ملاصقًا لجدول الإنماء من اليسار
    for a in body.iter(_WP + "anchor"):
        t = _text(a)
        if "مدير المدرسة" in t and "برامج الإنماء" not in t:
            _set_pos_page(a, dev_left - 1275)
            break
    return document


# ------------------------------------------------------------------
# تذييل الصفحة: «المديرية العامة للتقويم التربوي» دون تحديد الفصل أو العام
# ------------------------------------------------------------------
FOOTER_TEXT = "المديرية العامة للتقويم التربوي"


def clean_footer(document):
    import re

    parts = []
    for section in document.sections:
        for hf in (section.footer, section.first_page_footer, section.even_page_footer):
            try:
                if not hf.is_linked_to_previous:
                    parts.append(hf._element)
            except Exception:
                pass
    seen = set()
    for root in parts:
        if id(root) in seen:
            continue
        seen.add(id(root))
        cleaned = False
        for p in root.iter(qn("w:p")):
            if p.find(".//" + qn("w:p")) is not None:
                continue
            ts = list(p.iter(qn("w:t")))
            full = "".join(t.text or "" for t in ts)
            if "نسخة" not in full:
                continue
            new = re.sub(r"\s*\(?\s*نسخة[^)]*\)*\s*$", "", full).strip() or FOOTER_TEXT
            ts[0].text = new
            for t in ts[1:]:
                t.text = ""
            cleaned = True
        if cleaned:
            # بقايا أقواس منفصلة من عبارة النسخة
            for p in root.iter(qn("w:p")):
                ts = list(p.iter(qn("w:t")))
                if ts and "".join(t.text or "" for t in ts).strip() in (")", "))", "(", "()"):
                    for t in ts:
                        t.text = ""
    return document


SEAT_MIN = 1300   # عرض عمود رقم الجلوس داخل الجدول (≈ 2.3 سم) يتسع لرقم من 7–9 خانات
NAME_MIN = 1400   # أقل عرض يبقى لعمود اسم الطالب


def widen_seat_in_table(document):
    """
    قوالب 2026/2027م: توسيع عمود «رقم الجلوس» على حساب عمود «اسم الطالب»
    داخل الجدول نفسه، فلا يتغير عرض الجدول ولا موضعه ولا الجداول المجاورة.
    """
    for tbl in document.element.body.iter(qn("w:tbl")):
        if _kind(tbl) != "seat":
            continue
        rows = tbl.findall(qn("w:tr"))
        if not rows:
            continue
        seat = name = None
        idx = 0
        for tc in rows[0].findall(qn("w:tc")):
            t = _text(tc).replace(" ", "")
            span = tc.find(qn("w:tcPr"))
            n = 1
            if span is not None and span.find(qn("w:gridSpan")) is not None:
                n = int(span.find(qn("w:gridSpan")).get(qn("w:val")))
            if seat is None and ("الجلوس" in t or "SeatNo" in t):
                seat = idx
            elif name is None and ("اسمالطالب" in t or "NameofStudent" in t):
                name = idx
            idx += n
        if seat is None or name is None:
            continue
        cols = _grid(tbl)
        ws, wn = int(cols[seat].get(qn("w:w"))), int(cols[name].get(qn("w:w")))
        delta = min(max(SEAT_MIN - ws, 0), max(wn - NAME_MIN, 0))
        if delta > 0:
            _resize_column(tbl, seat, delta)
            _resize_column(tbl, name, -delta)
    return document


SCHOOL_DONOR_MIN = 1700  # أقل عرض يبقى لعمود (رقم الملف / التخصص / المحافظة)


def widen_school_value(document):
    """
    قوالب 2026/2027م العربية: اسم المدرسة أطول القيم، فيُوسَّع عمود قيمته
    على حساب عمود قيم (رقم الملف / التخصص / المحافظة) داخل الجدول نفسه،
    فلا يتغير عرض الجدول ولا مربع النص.
    """
    for tbl in document.element.body.iter(qn("w:tbl")):
        t = _text(tbl)
        if "بيانات" not in t or "تخصص" not in t:
            continue
        cols = _grid(tbl)
        if len(cols) != 4:
            continue
        school_col = donor_col = None
        for tr in tbl.findall(qn("w:tr")):
            tcs = tr.findall(qn("w:tc"))
            if len(tcs) != 4:
                continue
            labels = [_text(tc).replace(" ", "") for tc in tcs]
            if "المدرسة" in labels[2] and "تخصص" in labels[0]:
                school_col, donor_col = 3, 1
                break
        if school_col is None:
            continue
        wd = int(cols[donor_col].get(qn("w:w")))
        give = max(wd - SCHOOL_DONOR_MIN, 0)
        if give:
            _resize_column(tbl, donor_col, -give)
            _resize_column(tbl, school_col, give)
    return document


def fix_form_layout(document):
    widen_seat_in_table(document)
    widen_school_value(document)
    fit_teacher_table(document)
    align_development_table(document)
    clean_footer(document)
    return document


# ------------------------------------------------------------------
# تثبيت المقاسات: كل قيمة تُكتب في الاستمارة تبقى داخل خانتها
# فلا يزيد ارتفاع الصف ولا تتمدد الجداول (داخل مربعات النص) فتتداخل.
# ------------------------------------------------------------------
import re as _re

FIT_MIN_SIZE = 7.0      # أصغر خط مسموح (نقطة)
FIT_ROW_SLACK = 5.0     # زيادة مسموحة في ارتفاع الصف (نقطة)
DEFAULT_CELL_MARGIN = 108
_ARABIC_FONTS = ("sakkal", "majalla", "adobe arabic", "traditional", "arabic typesetting", "simplified arabic", "ge ss")


def _char_em(ch):
    if ch == " ":
        return 0.25
    if "\u0600" <= ch <= "\u06ff" or "\ufb50" <= ch <= "\ufeff":
        return 0.0 if "\u064b" <= ch <= "\u0652" or ch == "\u0640" else 0.40
    if ch.isdigit():
        return 0.52
    if ch.isupper():
        return 0.66
    if ch.isalpha():
        return 0.50
    return 0.33


def _text_em(text):
    return sum(_char_em(c) for c in text)


def _lines_needed(text, width_pt, size):
    capacity = width_pt / size  # بوحدة em
    total = 0
    for part in text.split("\n"):
        words = part.split(" ")
        lines, cur = 1, 0.0
        for w in words:
            we = _text_em(w)
            add = we if cur == 0 else 0.25 + we
            if cur and cur + add > capacity:
                lines += 1
                cur = we
                # كلمة أطول من السطر تنكسر على عدة أسطر
                while cur > capacity:
                    lines += 1
                    cur -= capacity
            else:
                cur += add
                while cur > capacity:
                    lines += 1
                    cur -= capacity
        total += lines
    return total


def _twips(el, attr="w:w"):
    try:
        return int(el.get(qn(attr)))
    except (TypeError, ValueError):
        return None


def _cell_width(tc):
    tr = tc.getparent()
    tbl = tr.getparent()
    cols = [int(c.get(qn("w:w")) or 0) for c in _grid(tbl)] if tbl.find(qn("w:tblGrid")) is not None else []
    idx = 0
    trpr = tr.find(qn("w:trPr"))
    if trpr is not None and trpr.find(qn("w:gridBefore")) is not None:
        idx = int(trpr.find(qn("w:gridBefore")).get(qn("w:val")) or 0)
    for cell in tr.findall(qn("w:tc")):
        span = 1
        tcpr = cell.find(qn("w:tcPr"))
        if tcpr is not None and tcpr.find(qn("w:gridSpan")) is not None:
            span = int(tcpr.find(qn("w:gridSpan")).get(qn("w:val")) or 1)
        if cell is tc:
            if cols and idx + span <= len(cols):
                return sum(cols[idx: idx + span]), idx, span
            break
        idx += span
    return None, idx, 1


def _cell_width_safe(tc):
    """أقل العرضين (الشبكة وعرض الخلية) حتى لا نبالغ في تقدير المساحة."""
    width, col, span = _cell_width(tc)
    pr = tc.find(qn("w:tcPr"))
    tcw = pr.find(qn("w:tcW")) if pr is not None else None
    if tcw is not None and tcw.get(qn("w:type")) in (None, "dxa") and _twips(tcw):
        width = min(width, _twips(tcw)) if width else _twips(tcw)
    return width, col, span


def _cell_margins(tc):
    left = right = DEFAULT_CELL_MARGIN
    tbl = tc.getparent().getparent()
    for holder in (tbl.find(qn("w:tblPr")), tc.find(qn("w:tcPr"))):
        if holder is None:
            continue
        mar = holder.find(qn("w:tblCellMar")) if holder.tag == qn("w:tblPr") else holder.find(qn("w:tcMar"))
        if mar is None:
            continue
        for side in ("left", "start"):
            el = mar.find(qn("w:" + side))
            if el is not None and _twips(el) is not None:
                left = _twips(el)
        for side in ("right", "end"):
            el = mar.find(qn("w:" + side))
            if el is not None and _twips(el) is not None:
                right = _twips(el)
    return left + right


def _row_height(tr):
    trpr = tr.find(qn("w:trPr"))
    h = trpr.find(qn("w:trHeight")) if trpr is not None else None
    if h is None:
        return None, False
    return _twips(h, "w:val"), h.get(qn("w:hRule")) == "exact"


def _cell_height(tc, col):
    """ارتفاع الخلية مع الصفوف المدمجة عموديًا تحتها."""
    tr = tc.getparent()
    h, exact = _row_height(tr)
    if h is None:
        # صف بلا ارتفاع محدد: ارتفاع أقرب صف سابق مماثل في الجدول
        prev = tr.getprevious()
        while prev is not None and h is None:
            if prev.tag == qn("w:tr") and len(prev.findall(qn("w:tc"))) == len(tr.findall(qn("w:tc"))):
                h, exact = _row_height(prev)
            prev = prev.getprevious()
    if h is None:
        return None, False
    tcpr = tc.find(qn("w:tcPr"))
    vm = tcpr.find(qn("w:vMerge")) if tcpr is not None else None
    if vm is not None and vm.get(qn("w:val")) == "restart":
        nxt = tr.getnext()
        while nxt is not None and nxt.tag == qn("w:tr"):
            found = False
            idx = 0
            for cell in nxt.findall(qn("w:tc")):
                pr = cell.find(qn("w:tcPr"))
                span = 1
                if pr is not None and pr.find(qn("w:gridSpan")) is not None:
                    span = int(pr.find(qn("w:gridSpan")).get(qn("w:val")) or 1)
                if idx == col:
                    v = pr.find(qn("w:vMerge")) if pr is not None else None
                    found = v is not None and v.get(qn("w:val")) in (None, "continue")
                    break
                idx += span
            if not found:
                break
            nh, _ = _row_height(nxt)
            h += nh or 0
            nxt = nxt.getnext()
    return h, exact


def _cell_size(tc):
    for r in tc.iter(qn("w:r")):
        rpr = r.find(qn("w:rPr"))
        if rpr is not None:
            for tag in ("w:szCs", "w:sz"):
                el = rpr.find(qn(tag))
                if el is not None and el.get(qn("w:val")):
                    return int(el.get(qn("w:val"))) / 2
    return 12.0


def _line_factor(tc):
    """ارتفاع السطر نسبة لحجم الخط حسب خط الخلية (مقاس من الاستمارات المطبوعة)."""
    names = " ".join(
        (f.get(qn("w:cs")) or "") + " " + (f.get(qn("w:ascii")) or "")
        for f in tc.iter(qn("w:rFonts"))
    ).lower()
    if "adobe arabic" in names:
        return 1.42
    if "sakkal" in names or "majalla" in names:
        return 1.18
    return LINE_FACTOR


def _cell_font_factor(tc):
    names = " ".join(
        (f.get(qn("w:cs")) or "") + " " + (f.get(qn("w:ascii")) or "")
        for f in tc.iter(qn("w:rFonts"))
    ).lower()
    text = _cell_text(tc)
    arabic = bool(_re.search(r"[\u0600-\u06ff]", text))
    if arabic or any(n in names for n in _ARABIC_FONTS):
        return 1.5
    return 1.22


def _para_spacing(tc):
    extra = 0
    for p in tc.findall(qn("w:p")):
        ppr = p.find(qn("w:pPr"))
        sp = ppr.find(qn("w:spacing")) if ppr is not None else None
        if sp is not None:
            extra += (_twips(sp, "w:before") or 0) + (_twips(sp, "w:after") or 0)
    return extra / 20


def _set_size(tc, size):
    half = str(int(round(size * 2)))
    for r in tc.iter(qn("w:r")):
        if r.find(qn("w:t")) is None:
            continue
        rpr = r.find(qn("w:rPr"))
        if rpr is None:
            rpr = r.makeelement(qn("w:rPr"), {})
            r.insert(0, rpr)
        for tag in ("w:sz", "w:szCs"):
            el = rpr.find(qn(tag))
            if el is None:
                el = rpr.makeelement(qn(tag), {})
                # ترتيب عناصر rPr: sz/szCs قبل highlight/u/effect... (يكفي قبل rtl/lang)
                anchor = None
                for later in ("w:highlight", "w:u", "w:effect", "w:bdr", "w:shd", "w:fitText",
                              "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang", "w:eastAsianLayout",
                              "w:specVanish", "w:oMath"):
                    anchor = rpr.find(qn(later))
                    if anchor is not None:
                        break
                if anchor is not None:
                    anchor.addprevious(el)
                else:
                    rpr.append(el)
            el.set(qn("w:val"), half)


def fit_cell(tc):
    text = _cell_text(tc).strip()
    if not text:
        return None
    width, col, _ = _cell_width_safe(tc)
    if not width:
        return None
    width_pt = (width - _cell_margins(tc)) / 20 - 1.5
    height, exact = _cell_height(tc, col)
    size = _cell_size(tc)
    factor = _line_factor(tc)
    spacing = _para_spacing(tc)
    if height:
        room = height / 20 - spacing + (0 if exact else FIT_ROW_SLACK)
    else:
        room = size * factor + FIT_ROW_SLACK
    # لا نقيّد بأقل من سطر واحد بخط القالب
    if not exact:
        room = max(room, min(size, 11) * factor)
    best = size
    while best > FIT_MIN_SIZE and _lines_needed(text, width_pt, best) * best * factor > room:
        best -= 0.5
    if best < size:
        _set_size(tc, best)
        return best
    return None


def fit_filled_cells(cells):
    done = set()
    for tc in cells:
        if id(tc) in done:
            continue
        done.add(id(tc))
        try:
            fit_cell(tc)
        except Exception:  # noqa: BLE001 — الملاءمة تحسين، لا تُفشل التصدير
            pass


# ------------------------------------------------------------------
# جداول مربعات النص: ارتفاع كل صف ثابت (exact) ومجموعها لا يتجاوز
# ارتفاع المربع، فيظهر الجدول كاملًا بحدوده مهما طالت القيم.
# ------------------------------------------------------------------
_WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
_WPG = "{http://schemas.microsoft.com/office/word/2010/wordprocessingGroup}"
LINE_FACTOR = 1.22
BOX_SAFETY = 40  # twips: سماكة الحدود


def _box_inner_height(wsp):
    """الارتفاع الداخلي لمربع النص بوحدة twips (مع مراعاة المجموعات)."""
    xfrm_ext = None
    sppr = wsp.find(_WPS + "spPr")
    if sppr is not None:
        xf = sppr.find(_A + "xfrm")
        if xf is not None and xf.find(_A + "ext") is not None:
            xfrm_ext = int(xf.find(_A + "ext").get("cy"))
    cy = None
    parent = wsp.getparent()
    if parent is not None and parent.tag == _WPG + "wgp":
        # داخل مجموعة: تحويل إحداثيات المجموعة إلى مقاسها الفعلي
        gsp = parent.find(_WPG + "grpSpPr")
        gx = gsp.find(_A + "xfrm") if gsp is not None else None
        anchor = next((a for a in wsp.iterancestors() if a.tag in (_WP + "anchor", _WP + "inline")), None)
        if gx is not None and anchor is not None and xfrm_ext:
            ch = gx.find(_A + "chExt")
            ext = anchor.find(_WP + "extent")
            if ch is not None and ext is not None and int(ch.get("cy") or 0):
                cy = xfrm_ext * int(ext.get("cy")) / int(ch.get("cy"))
    else:
        anchor = next((a for a in wsp.iterancestors() if a.tag in (_WP + "anchor", _WP + "inline")), None)
        if anchor is not None and anchor.find(_WP + "extent") is not None:
            cy = int(anchor.find(_WP + "extent").get("cy"))
        elif xfrm_ext:
            cy = xfrm_ext
    if not cy:
        return None
    body = wsp.find(_WPS + "bodyPr")
    tins = bins = 45720
    if body is not None:
        tins = int(body.get("tIns") or 45720)
        bins = int(body.get("bIns") or 45720)
    return (cy - tins - bins) / EMU_PER_TWIP - BOX_SAFETY


COMFORT_SIZE = 9.0  # الخط الذي نحاول أن تُقرأ به القيم الطويلة


def _one_line(tc):
    """ارتفاع سطر واحد بخط الخلية (twips)."""
    if not _cell_text(tc).strip():
        return 0
    return (_cell_size(tc) * _line_factor(tc) + _para_spacing(tc) + 2) * 20


def _value_need(tc):
    """الارتفاع اللازم لقيمة معبأة بخط مريح (≤ 9) بوحدة twips."""
    text = _cell_text(tc).strip()
    width, _, _ = _cell_width_safe(tc)
    if not text or not width:
        return 0
    width_pt = (width - _cell_margins(tc)) / 20 - 1.5
    size = min(_cell_size(tc), COMFORT_SIZE)
    lines = _lines_needed(text, max(width_pt, 10), size)
    return (lines * size * _line_factor(tc) + _para_spacing(tc) + 2) * 20


def _merge_label_runs(tc):
    """
    دمج المقاطع المتجاورة ذات التنسيق نفسه في العنوان. في القالب تأتي الحركات (مثل ضمة «تخصُص»)
    في مقاطع مستقلة، فيرسمها Word منفصلة بعرض إضافي فيلتف العنوان ويُقص.
    """
    from lxml import etree

    def key(r):
        rpr = r.find(qn("w:rPr"))
        if rpr is None:
            return ""
        x = etree.tostring(rpr)
        return x

    for p in tc.findall(qn("w:p")):
        runs = [r for r in p if r.tag == qn("w:r")]
        prev = None
        for r in runs:
            kids = [k for k in r if k.tag not in (qn("w:rPr"),)]
            simple = len(kids) == 1 and kids[0].tag == qn("w:t")
            if prev is not None and simple and r.getprevious() is prev and key(r) == key(prev):
                pt = prev.find(qn("w:t"))
                pt.text = (pt.text or "") + (kids[0].text or "")
                pt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                p.remove(r)
                continue
            prev = r if simple else None


_DECOR = set("\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0640")


def _fit_decorated_label(tc):
    """
    عنوان من كلمتين فيه حركات أو تطويل (مثل «تخصُص الـمُعلم»): يُصغَّر قليلًا عند الحاجة
    ليبقى في سطر واحد (التطويل يُحسب بعرضه). العناوين الأخرى لا تُمس.
    """
    text = " ".join(_cell_text(tc).split())
    if " " not in text or not (_DECOR & set(text)):
        return None
    width, _, _ = _cell_width_safe(tc)
    if not width:
        return None
    width_pt = (width - _cell_margins(tc)) / 20 - 1.5
    need = _text_em(text) + text.count("\u0640") * 0.30
    size = best = _cell_size(tc)
    while best > 10 and need * best > width_pt:
        best -= 0.5
    if best < size:
        _set_size(tc, best)
        return best
    return None


def lock_textbox_rows(document, filled=()):
    """
    كل جدول داخل مربع نص: صفوفه بارتفاع ثابت ومجموعها لا يتجاوز المربع.
    الصف الذي فيه قيمة طويلة (كاسم المدرسة) يأخذ ارتفاعًا إضافيًا من المساحة
    الفارغة في المربع ثم من الصفوف الأخرى (بحيث يبقى لكل صف سطر واحد على الأقل).
    """
    filled_ids = {id(c) for c in filled}
    for txbx in document.element.body.iter(_WPS + "txbx"):
        wsp = txbx.getparent()
        content = txbx.find(qn("w:txbxContent"))
        if content is None:
            continue
        tables = content.findall(qn("w:tbl"))
        if len(tables) != 1:
            continue
        # جدول بيانات المعلم وجدول التوقيعات/الإنماء المهني فقط
        t = _text(tables[0])
        if not (("بيانات" in t and "تخصص" in t) or "Teacher Information" in t
                or "الإنماء" in t or "Professional Development" in t):
            continue
        avail = _box_inner_height(wsp)
        if not avail:
            continue
        rows = tables[0].findall(qn("w:tr"))
        # العناوين الثابتة (مثل «تخصُص الـمُعلم»): دمج مقاطعها حتى تُرسم الحركات متصلة
        # فلا يلتف العنوان في الصف ذي الارتفاع الثابت فيُقص من الأعلى
        for tr in rows:
            for tc in tr.findall(qn("w:tc")):
                if id(tc) in filled_ids:
                    continue
                try:
                    _merge_label_runs(tc)
                    _fit_decorated_label(tc)
                except Exception:  # noqa: BLE001
                    pass
        heights, mins, needs = [], [], []
        last = None
        for tr in rows:
            h, _ = _row_height(tr)
            if h is None:
                h = last or 400
            last = h
            tcs = tr.findall(qn("w:tc"))
            m = max([_one_line(tc) for tc in tcs] + [200])
            v = max([_value_need(tc) for tc in tcs if id(tc) in filled_ids] + [0])
            h = max(h, m)
            heights.append(h)
            mins.append(m)
            needs.append(max(h, v))
        grow = sum(n - h for n, h in zip(needs, heights))
        free = avail - sum(heights)
        if grow > 0 and free < grow:
            # أخذ مساحة من الصفوف التي لا تحتاج زيادة (حتى سطر واحد)
            donors = [i for i in range(len(rows)) if needs[i] == heights[i]]
            spare = sum(heights[i] - mins[i] for i in donors)
            take = min(grow - free, spare)
            if spare > 0 and take > 0:
                for i in donors:
                    heights[i] -= take * (heights[i] - mins[i]) / spare
                free += take
        if grow > 0 and free > 0:
            give = min(grow, free)
            for i in range(len(rows)):
                extra = needs[i] - heights[i]
                if extra > 0:
                    heights[i] += give * extra / grow
        total = sum(heights)
        if total > avail > 0:
            heights = [h * avail / total for h in heights]
        for tr, h in zip(rows, heights):
            trpr = tr.find(qn("w:trPr"))
            if trpr is None:
                trpr = tr.makeelement(qn("w:trPr"), {})
                ex = tr.find(qn("w:tblPrEx"))
                if ex is not None:
                    ex.addnext(trpr)
                else:
                    tr.insert(0, trpr)
            th = trpr.find(qn("w:trHeight"))
            if th is None:
                th = trpr.makeelement(qn("w:trHeight"), {})
                trpr.append(th)
            th.set(qn("w:val"), str(int(h)))
            th.set(qn("w:hRule"), "exact")
    return document
