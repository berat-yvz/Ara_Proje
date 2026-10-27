"""veriseti altındaki Word/Excel dosyalarını işlenmeye hazır hâle getirir (Word/Excel COM ile).

- .doc / .docx / .htm (Resmî Gazete) -> .docx: Otomatik numaralandırma ("(1)", "a)", "1." ...) metne gömülür.
  python-docx bu numaraları okuyamadığı için yapılmazsa fıkra/bent işaretleri kaybolur.
- .xls -> .xlsx

Çıktılar build/office/ altına, veriseti'ndeki göreli yolu koruyarak yazılır.
Windows + Microsoft Office gerektirir.

Kullanım:
    python scripts/prepare_office.py [--force]
"""
import sys
from pathlib import Path

import win32com.client

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "veriseti"
OUT = ROOT / "build" / "office"

WD_FORMAT_DOCX = 16
XL_FORMAT_XLSX = 51


def target(f, ext):
    return (OUT / f.relative_to(SRC)).with_suffix(ext)


def main():
    force = "--force" in sys.argv
    docs = [f for ext in ("*.doc", "*.docx", "*.htm") for f in SRC.rglob(ext)
            if not f.name.startswith("~$") and (force or not target(f, ".docx").exists())]
    xlss = [f for f in SRC.rglob("*.xls") if force or not target(f, ".xlsx").exists()]

    if docs:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        try:
            for f in docs:
                out = target(f, ".docx")
                out.parent.mkdir(parents=True, exist_ok=True)
                d = word.Documents.Open(str(f), ReadOnly=True, ConfirmConversions=False, AddToRecentFiles=False)
                d.ConvertNumbersToText()
                d.SaveAs2(str(out), FileFormat=WD_FORMAT_DOCX)
                d.Close(False)
                print("  docx:", out.relative_to(ROOT))
        finally:
            word.Quit()

    if xlss:
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        try:
            for f in xlss:
                out = target(f, ".xlsx")
                out.parent.mkdir(parents=True, exist_ok=True)
                wb = excel.Workbooks.Open(str(f), ReadOnly=True)
                wb.SaveAs(str(out), FileFormat=XL_FORMAT_XLSX)
                wb.Close(False)
                print("  xlsx:", out.relative_to(ROOT))
        finally:
            excel.Quit()

    print(f"{len(docs)} word, {len(xlss)} excel dosyası hazırlandı -> {OUT}")


if __name__ == "__main__":
    main()
