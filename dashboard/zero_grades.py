"""
كشف الطلبة الحاصلين على درجة (صفر) في التقويم المستمر.

استيراد البيانات من ملف (Excel أو CSV أو PDF أو Word) مُصدَّر من قاعدة
البيانات: تُكتشف الأعمدة من عناوينها (رقم الجلوس، اسم الطالب، المادة،
الأسباب، المدرسة، الدرجة)، وإذا وُجد عمود للدرجة تُستورد الصفوف التي
درجتها صفر فقط.
"""

import csv
import io
import os
import re
import shutil
import tempfile
import zipfile
from xml.etree import ElementTree as ET

# كلمات التعرف على الأعمدة (تُقارن بعد التطبيع)
COLUMN_KEYWORDS = {
    "school": ("اسم المدرسة", "المدرسة", "مدرسة", "school"),
    "seat": ("رقم الجلوس", "الجلوس", "جلوس", "seat", "رقم الطالب", "student no", "student id"),
    "student": ("اسم الطالب", "الطالب", "الطالبة", "الاسم", "student name", "student", "name"),
    "subject": ("المادة", "مادة", "المقرر", "subject", "course"),
    "reason": ("الأسباب", "السبب", "سبب", "ملاحظات", "ملاحظة", "reason", "notes", "note", "remarks"),
    "grade": ("الدرجة", "درجة", "المجموع", "grade", "mark", "score", "total"),
}

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


class ImportFileError(Exception):
    """ملف لا يمكن قراءته."""


def normalize(text):
    text = str(text or "").strip().lower()
    text = text.translate(ARABIC_DIGITS)
    text = re.sub("[إأآا]", "ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه")
    text = re.sub(r"[ً-ْـ]", "", text)
    return re.sub(r"\s+", " ", text)


def cell_text(value):
    if value is None:
        return ""
    text = str(value).strip()
    # 12345.0 من Excel ← 12345
    if re.fullmatch(r"-?\d+\.0+", text):
        text = text.split(".")[0]
    return re.sub(r"\s+", " ", text)


# ------------------------------------------------------------------
# قراءة الملفات
# ------------------------------------------------------------------

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _column_index(ref):
    letters = re.match(r"[A-Z]+", ref).group(0)
    index = 0
    for char in letters:
        index = index * 26 + (ord(char) - 64)
    return index - 1


def read_xlsx(data):
    """قراءة الورقة الأولى من ملف Excel دون مكتبات إضافية."""
    try:
        book = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise ImportFileError("ملف Excel غير صالح.") from error

    shared = []
    if "xl/sharedStrings.xml" in book.namelist():
        root = ET.fromstring(book.read("xl/sharedStrings.xml"))
        for item in root.findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in item.iter(f"{{{_NS['m']}}}t")))

    sheet_path = "xl/worksheets/sheet1.xml"
    try:
        workbook = ET.fromstring(book.read("xl/workbook.xml"))
        first = workbook.find("m:sheets/m:sheet", _NS)
        rels = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        target = next(
            r.get("Target") for r in rels
            if r.get("Id") == first.get(_REL)
        )
        target = target.lstrip("/")
        sheet_path = target if target.startswith("xl/") else f"xl/{target}"
    except Exception:
        pass

    try:
        sheet = ET.fromstring(book.read(sheet_path))
    except KeyError as error:
        raise ImportFileError("لم أجد ورقة بيانات في ملف Excel.") from error

    rows = []
    for row in sheet.iter(f"{{{_NS['m']}}}row"):
        values = {}
        for cell in row.findall("m:c", _NS):
            kind = cell.get("t")
            if kind == "inlineStr":
                text = "".join(t.text or "" for t in cell.iter(f"{{{_NS['m']}}}t"))
            else:
                value = cell.find("m:v", _NS)
                text = value.text if value is not None else ""
                if kind == "s" and text:
                    text = shared[int(text)]
                elif kind == "b":
                    text = "TRUE" if text == "1" else "FALSE"
            values[_column_index(cell.get("r"))] = cell_text(text)
        if values:
            width = max(values) + 1
            rows.append([values.get(i, "") for i in range(width)])
    return rows


def read_csv(data):
    for encoding in ("utf-8-sig", "cp1256", "utf-16"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportFileError("تعذر قراءة ترميز ملف CSV.")

    sample = text[:2000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [[cell_text(c) for c in row] for row in csv.reader(io.StringIO(text), dialect)]


def read_docx_tables(path):
    from docx import Document

    rows = []
    for table in Document(path).tables:
        for row in table.rows:
            cells = []
            previous = None
            for cell in row.cells:
                # الخلايا المدمجة تتكرر في python-docx
                if cell._tc is previous:
                    continue
                previous = cell._tc
                cells.append(cell_text(cell.text))
            rows.append(cells)
    return rows


def pdf_to_docx(pdf_path, docx_path):
    """تحويل PDF إلى Word ببرنامج Microsoft Word لقراءة جداوله."""
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        pythoncom = None

    if pythoncom is not None:
        pythoncom.CoInitialize()
        word = None
        try:
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
            document = word.Documents.Open(
                pdf_path, ConfirmConversions=False, ReadOnly=True,
                AddToRecentFiles=False,
            )
            document.SaveAs2(docx_path, FileFormat=16)
            document.Close(False)
        finally:
            if word is not None:
                word.Quit()
            pythoncom.CoUninitialize()
        return

    import subprocess

    script = (
        "$w = New-Object -ComObject Word.Application; $w.Visible = $false; "
        "$w.DisplayAlerts = 0; "
        f"$d = $w.Documents.Open('{pdf_path}', $false, $true); "
        f"$d.SaveAs2('{docx_path}', 16); $d.Close($false); $w.Quit()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        check=True, timeout=180,
    )


def read_rows(uploaded):
    """صفوف الجدول الأول في الملف المرفوع."""
    name = (uploaded.name or "").lower()
    data = uploaded.read()

    if name.endswith((".xlsx", ".xlsm")):
        return read_xlsx(data)
    if name.endswith((".csv", ".txt")):
        return read_csv(data)
    if name.endswith(".xls"):
        raise ImportFileError(
            "صيغة xls القديمة غير مدعومة. احفظ الملف من Excel بصيغة xlsx ثم ارفعه."
        )

    if name.endswith((".pdf", ".docx")):
        folder = tempfile.mkdtemp(prefix="zero_import_")
        try:
            source = os.path.join(folder, "source" + os.path.splitext(name)[1])
            with open(source, "wb") as handle:
                handle.write(data)
            if name.endswith(".pdf"):
                target = os.path.join(folder, "converted.docx")
                try:
                    pdf_to_docx(source, target)
                except Exception as error:
                    raise ImportFileError(
                        "تعذر تحويل ملف PDF عبر برنامج Word. "
                        "جرّب رفع الملف بصيغة Excel."
                    ) from error
                source = target
            return read_docx_tables(source)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    raise ImportFileError("الصيغ المدعومة: Excel (xlsx) أو CSV أو PDF أو Word.")


# ------------------------------------------------------------------
# اكتشاف الأعمدة واستخراج الطلبة
# ------------------------------------------------------------------

def detect_columns(header):
    """مطابقة عناوين الأعمدة مع الحقول المعروفة."""
    columns = {}
    normalized = [normalize(h) for h in header]
    # الأكثر تحديدًا أولًا حتى لا يأخذ «الطالب» عمود «رقم الطالب»
    for field in ("school", "seat", "student", "subject", "reason", "grade"):
        for keyword in COLUMN_KEYWORDS[field]:
            key = normalize(keyword)
            for index, title in enumerate(normalized):
                if index in columns.values() or not title:
                    continue
                if title == key or key in title:
                    columns[field] = index
                    break
            if field in columns:
                break
    return columns


def is_zero(value):
    text = normalize(value)
    if text in ("0", "0.0", "صفر", "zero"):
        return True
    try:
        return float(text) == 0
    except ValueError:
        return False


def extract_students(rows):
    """
    يعيد (الطلبة، الإحصاءات). يبحث عن صف العناوين في أول 15 صفًا.
    """
    header_index, columns = None, {}
    for index, row in enumerate(rows[:15]):
        found = detect_columns(row)
        if "student" in found and len(found) >= 2:
            header_index, columns = index, found
            break

    if header_index is None:
        raise ImportFileError(
            "لم أتعرف على أعمدة الملف. يجب أن يحتوي صف العناوين على "
            "«اسم الطالب» وعمود آخر على الأقل مثل «رقم الجلوس» أو «المادة»."
        )

    students, skipped = [], 0
    for row in rows[header_index + 1:]:
        def value(field):
            index = columns.get(field)
            return row[index].strip() if index is not None and index < len(row) else ""

        name = value("student")
        if not name or normalize(name) == normalize(rows[header_index][columns["student"]]):
            continue
        if "grade" in columns and not is_zero(value("grade")):
            skipped += 1
            continue

        students.append({
            "school_name": value("school"),
            "seat_number": value("seat").translate(ARABIC_DIGITS),
            "student_name": name,
            "subject": value("subject"),
            "reason": value("reason"),
        })

    return students, {
        "columns": sorted(columns),
        "skipped": skipped,
        "filtered_by_grade": "grade" in columns,
    }
