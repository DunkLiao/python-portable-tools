# -*- coding: utf-8 -*-
"""
PdfToExcel.py － PDF 轉 Excel 工具（ttk 介面）

功能：
  1. 選取一個或多個 PDF 檔，指定輸出 Excel 路徑
  2. 可指定頁碼範圍（例：1-3,5,8-）
  3. 三種輸出模式：
       - 每個表格一張工作頁
       - 每頁一張工作頁（同頁多表格上下排列）
       - 所有表格合併為一張工作頁（可選擇只保留第一個表頭）
  4. 頁面無表格時，可選擇改以「純文字逐行」輸出
  5. 數字字串自動轉數值（含千分位、負號括號、百分比）
  6. 另產生「轉換摘要」工作頁

安裝套件：
  pip install pdfplumber openpyxl

注意：
  僅支援「文字型 PDF」。掃描影像 PDF 需先 OCR，否則抓不到內容。
"""

import os
import re
import sys
import queue
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import pdfplumber
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

APP_NAME = "PdfToExcel"


def resource_path(*parts):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).joinpath(*parts)


def user_data_dir():
    path = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def record_error(details):
    try:
        with (user_data_dir() / "error.log").open("a", encoding="utf-8") as log_file:
            log_file.write(details + "\n")
    except OSError:
        pass


def run_selftest(outfile):
    failures = []
    try:
        import pdfplumber.pdf
        from pdfminer.high_level import extract_text
        from openpyxl import load_workbook
        from tempfile import TemporaryDirectory

        with TemporaryDirectory(dir=user_data_dir()) as temp_dir:
            path = Path(temp_dir) / "probe.xlsx"
            book = Workbook()
            book.active["A1"] = "PDF 轉 Excel"
            book.save(path)
            opened = load_workbook(path, read_only=True)
            try:
                if opened.active["A1"].value != "PDF 轉 Excel":
                    failures.append("openpyxl round trip failed")
            finally:
                opened.close()
        if tk.TkVersion < 8.6:
            failures.append("Tk version too old")
        if not resource_path("assets", "icon.ico").is_file():
            failures.append("icon.ico missing")
    except Exception:
        failures.append(traceback.format_exc())
    report = "SELFTEST OK" if not failures else "SELFTEST FAILED\n" + "\n".join(failures)
    output = Path(outfile)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report + "\n", encoding="utf-8")
    return 0 if not failures else 1


def install_error_handler():
    def handle(exc_type, exc, tb):
        record_error("".join(traceback.format_exception(exc_type, exc, tb)))
        try:
            messagebox.showerror("程式錯誤", f"發生錯誤，詳細資訊已存到 {user_data_dir() / 'error.log'}")
        except Exception:
            pass

    sys.excepthook = handle

# ---------------------------------------------------------------- 共用工具
INVALID_SHEET_CHARS = r'[\[\]\:\*\?\/\\]'
HEADER_FILL = PatternFill("solid", fgColor="DDEBF7")
HEADER_FONT = Font(bold=True)
THIN = Side(style="thin", color="999999")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
NUM_RE = re.compile(r"^(\(-?[\d,]*\.?\d+\)|-?[\d,]*\.?\d+)%?$")  # 括號需成對
MAX_CELL_LEN = 32767
MAX_DIGITS = 15  # Excel 數值精度上限，超過保留文字
SUMMARY_SHEET = "轉換摘要"


def parse_page_range(text, total):
    """'1-3,5,8-' -> [0,1,2,4,7,...]（0-based）；空白代表全部"""
    text = (text or "").strip()
    if not text:
        return list(range(total))
    pages = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a = int(a) if a.strip() else 1
            b = int(b) if b.strip() else total
            if a > b:
                a, b = b, a
            pages.update(range(a, b + 1))
        else:
            pages.add(int(part))
    return [p - 1 for p in sorted(pages) if 1 <= p <= total]


def clean_text(s):
    """去除 openpyxl 不接受的控制字元，並截斷超長字串"""
    s = ILLEGAL_CHARACTERS_RE.sub("", str(s).replace("\r", ""))
    return s[:MAX_CELL_LEN]


def to_value(cell, convert_num):
    """清理儲存格文字，並視需要轉成數值。回傳 (值, 數值格式或 None)"""
    if cell is None:
        return None, None
    s = clean_text(cell).strip()
    if s == "":
        return None, None
    if not convert_num:
        return s, None
    t = s.replace(" ", "")
    if not NUM_RE.match(t):
        return s, None
    neg = t.startswith("(") and t.endswith(")")
    pct = t.endswith("%")
    t2 = t.rstrip("%").strip("()").replace(",", "")
    # 前導 0 的代碼（如 00123）或超過 15 位數（如帳號）保留文字
    if re.match(r"^-?0\d", t2) or sum(ch.isdigit() for ch in t2) > MAX_DIGITS:
        return s, None
    try:
        v = float(t2)
    except ValueError:
        return s, None
    if neg:
        v = -v
    if pct:
        return v / 100, "0.00%"
    if "." not in t2:
        return int(v), "#,##0"
    return v, "#,##0.00"


def safe_sheet_name(name, used):
    name = re.sub(INVALID_SHEET_CHARS, "_", clean_text(name)).strip("'")[:31] or "Sheet"
    if name.lower() == "history":
        name = "History_"
    base, i = name, 1
    while name.lower() in used:
        suffix = f"_{i}"
        name = base[:31 - len(suffix)] + suffix
        i += 1
    used.add(name.lower())
    return name


def write_rows(ws, rows, start_row=1, header=True):
    """寫入二維資料（元素為 (值, 格式) 或純值），回傳下一個可用列"""
    r = start_row
    for idx, row in enumerate(rows):
        for c, item in enumerate(row, start=1):
            v, fmt = item if isinstance(item, tuple) else (item, None)
            cell = ws.cell(row=r, column=c, value=v)
            cell.border = BORDER
            if header and idx == 0:
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            else:
                if fmt:
                    cell.number_format = fmt
                if isinstance(v, str) and "\n" in v:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    return r


def autofit(ws, max_width=60):
    widths = {}
    for row in ws.iter_rows():
        for cell in row:
            if cell.value is None:
                continue
            for line in str(cell.value).split("\n"):
                # 中文字算 2 個寬度
                w = sum(2 if ord(ch) > 255 else 1 for ch in line)
                widths[cell.column] = max(widths.get(cell.column, 0), w)
    for col, w in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = min(max(8, w + 2), max_width)


# ---------------------------------------------------------------- 核心轉換
def extract_tables(page, strategy):
    if strategy == "lines":
        settings = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
    else:  # text：無框線表格
        settings = {"vertical_strategy": "text", "horizontal_strategy": "text",
                    "snap_tolerance": 3, "join_tolerance": 3}
    tables = page.extract_tables(table_settings=settings) or []
    # 去除全空列
    cleaned = []
    for t in tables:
        rows = [r for r in t if r and any(c not in (None, "") for c in r)]
        if rows:
            cleaned.append(rows)
    return cleaned


def convert(pdf_paths, out_path, page_range, mode, strategy,
            text_fallback, convert_num, keep_first_header, log):
    wb = Workbook()
    wb.remove(wb.active)
    used_names = {SUMMARY_SHEET.lower()}
    if not out_path.lower().endswith(".xlsx"):
        out_path += ".xlsx"
    summary = [["PDF 檔案", "頁碼", "表格數", "輸出方式", "工作頁"]]

    merged_ws, merged_row, merged_header_done = None, 1, False
    if mode == "merge":
        merged_ws = wb.create_sheet(safe_sheet_name("合併表格", used_names))

    for pdf_path in pdf_paths:
        fname = os.path.splitext(os.path.basename(pdf_path))[0]
        log(f"開啟：{pdf_path}")
        try:
            pdf = pdfplumber.open(pdf_path)
        except Exception as e:
            log(f"  ✖ 無法開啟（可能加密或損毀），略過：{e}")
            summary.append([fname, "", 0, "開啟失敗", ""])
            continue
        with pdf:
            pages = parse_page_range(page_range, len(pdf.pages))
            if not pages:
                log("  ⚠ 頁碼範圍無效，略過")
                continue
            for pi in pages:
                page = pdf.pages[pi]
                pno = pi + 1
                try:
                    tables = extract_tables(page, strategy)
                    text = (page.extract_text() or "") if (not tables and text_fallback) else ""
                except Exception as e:
                    log(f"  ✖ 第 {pno} 頁解析失敗，略過：{e}")
                    summary.append([fname, pno, 0, "解析失敗", ""])
                    continue
                finally:
                    page.close()  # 釋放快取，避免大檔吃光記憶體
                tables = [[[to_value(c, convert_num) for c in row] for row in t] for t in tables]
                log(f"  第 {pno} 頁：找到 {len(tables)} 個表格")

                # ---- 無表格：純文字輸出
                if not tables:
                    if text_fallback:
                        lines = [[clean_text(ln)] for ln in text.splitlines() if ln.strip()]
                        if lines:
                            name = safe_sheet_name(f"{fname}_P{pno}_文字", used_names)
                            ws = wb.create_sheet(name)
                            write_rows(ws, lines, header=False)
                            ws.column_dimensions["A"].width = 100
                            summary.append([fname, pno, 0, "純文字", name])
                            continue
                    summary.append([fname, pno, 0, "無內容", ""])
                    continue

                # ---- 每個表格一張工作頁
                if mode == "table":
                    for ti, t in enumerate(tables, start=1):
                        name = safe_sheet_name(f"{fname}_P{pno}_T{ti}", used_names)
                        ws = wb.create_sheet(name)
                        write_rows(ws, t)
                        ws.freeze_panes = "A2"
                        autofit(ws)
                        summary.append([fname, pno, 1, "表格", name])

                # ---- 每頁一張工作頁
                elif mode == "page":
                    name = safe_sheet_name(f"{fname}_P{pno}", used_names)
                    ws = wb.create_sheet(name)
                    r = 1
                    for ti, t in enumerate(tables, start=1):
                        ws.cell(row=r, column=1, value=f"表格 {ti}").font = Font(bold=True, color="C00000")
                        r = write_rows(ws, t, start_row=r + 1) + 1
                    autofit(ws)
                    summary.append([fname, pno, len(tables), "整頁", name])

                # ---- 全部合併
                else:
                    for t in tables:
                        rows = t
                        if keep_first_header:
                            if merged_header_done:
                                rows = t[1:]   # 略過後續表頭
                            is_header = not merged_header_done
                            merged_header_done = True
                        else:
                            is_header = True
                        # 加來源欄
                        src_rows = []
                        for i, row in enumerate(rows):
                            if is_header and i == 0:
                                src_rows.append(["來源檔案", "頁碼"] + list(row))
                            else:
                                src_rows.append([fname, pno] + list(row))
                        merged_row = write_rows(merged_ws, src_rows, start_row=merged_row, header=is_header)
                        if not keep_first_header:
                            merged_row += 1  # 表格間空一列
                    summary.append([fname, pno, len(tables), "合併", merged_ws.title])

    if merged_ws is not None:
        if keep_first_header:
            merged_ws.freeze_panes = "C2"
        autofit(merged_ws)

    # ---- 轉換摘要（放第一張）
    ws = wb.create_sheet(SUMMARY_SHEET, 0)
    write_rows(ws, summary)
    ws.freeze_panes = "A2"
    autofit(ws)

    wb.save(out_path)
    log(f"✔ 完成，已輸出：{out_path}")
    return out_path


# ---------------------------------------------------------------- ttk 介面
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF 轉 Excel 工具")
        self.geometry("760x560")
        self.iconbitmap(str(resource_path("assets", "icon.ico")))
        self.pdf_paths = []
        self.msg_q = queue.Queue()

        self.var_out = tk.StringVar()
        self.var_range = tk.StringVar()
        self.var_mode = tk.StringVar(value="table")
        self.var_strategy = tk.StringVar(value="lines")
        self.var_fallback = tk.BooleanVar(value=True)
        self.var_num = tk.BooleanVar(value=True)
        self.var_header = tk.BooleanVar(value=True)
        self._build()
        self.after(100, self._poll)

    def _build(self):
        pad = {"padx": 6, "pady": 4}

        # PDF 清單
        f1 = ttk.LabelFrame(self, text="1. PDF 檔案（可多選）")
        f1.pack(fill="x", **pad)
        self.lst = tk.Listbox(f1, height=5)
        self.lst.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        bf = ttk.Frame(f1)
        bf.pack(side="right", padx=4)
        ttk.Button(bf, text="加入 PDF…", command=self.add_pdf).pack(fill="x", pady=2)
        ttk.Button(bf, text="移除選取", command=self.remove_pdf).pack(fill="x", pady=2)
        ttk.Button(bf, text="清空", command=self.clear_pdf).pack(fill="x", pady=2)

        # 輸出
        f2 = ttk.LabelFrame(self, text="2. 輸出 Excel")
        f2.pack(fill="x", **pad)
        ttk.Entry(f2, textvariable=self.var_out).pack(side="left", fill="x", expand=True, padx=4, pady=4)
        ttk.Button(f2, text="另存為…", command=self.pick_out).pack(side="right", padx=4)

        # 選項
        f3 = ttk.LabelFrame(self, text="3. 轉換選項")
        f3.pack(fill="x", **pad)

        ttk.Label(f3, text="頁碼範圍：").grid(row=0, column=0, sticky="w", padx=4)
        ttk.Entry(f3, textvariable=self.var_range, width=20).grid(row=0, column=1, sticky="w")
        ttk.Label(f3, text="（空白=全部，例：1-3,5,8-）", foreground="gray").grid(row=0, column=2, columnspan=3, sticky="w")

        ttk.Label(f3, text="輸出模式：").grid(row=1, column=0, sticky="w", padx=4)
        for i, (t, v) in enumerate([("每個表格一頁", "table"), ("每頁一工作頁", "page"), ("全部合併一頁", "merge")]):
            ttk.Radiobutton(f3, text=t, value=v, variable=self.var_mode).grid(row=1, column=1 + i, sticky="w")

        ttk.Label(f3, text="表格偵測：").grid(row=2, column=0, sticky="w", padx=4)
        ttk.Radiobutton(f3, text="有框線（lines）", value="lines", variable=self.var_strategy).grid(row=2, column=1, sticky="w")
        ttk.Radiobutton(f3, text="無框線（text）", value="text", variable=self.var_strategy).grid(row=2, column=2, sticky="w")

        ttk.Checkbutton(f3, text="無表格頁改輸出純文字", variable=self.var_fallback).grid(row=3, column=1, sticky="w")
        ttk.Checkbutton(f3, text="數字自動轉數值", variable=self.var_num).grid(row=3, column=2, sticky="w")
        ttk.Checkbutton(f3, text="合併時只保留第一個表頭", variable=self.var_header).grid(row=3, column=3, sticky="w")

        # 執行
        f4 = ttk.Frame(self)
        f4.pack(fill="x", **pad)
        self.btn = ttk.Button(f4, text="開始轉換", command=self.run)
        self.btn.pack(side="left")
        self.pb = ttk.Progressbar(f4, mode="indeterminate")
        self.pb.pack(side="left", fill="x", expand=True, padx=8)

        # 訊息
        f5 = ttk.LabelFrame(self, text="執行訊息")
        f5.pack(fill="both", expand=True, **pad)
        self.txt = tk.Text(f5, height=10)
        sb = ttk.Scrollbar(f5, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    # --- 事件
    def add_pdf(self):
        files = filedialog.askopenfilenames(filetypes=[("PDF", "*.pdf")])
        for f in files:
            if f not in self.pdf_paths:
                self.pdf_paths.append(f)
                self.lst.insert("end", f)
        if files and not self.var_out.get():
            self.var_out.set(os.path.splitext(files[0])[0] + ".xlsx")

    def remove_pdf(self):
        for i in reversed(self.lst.curselection()):
            self.lst.delete(i)
            del self.pdf_paths[i]

    def clear_pdf(self):
        self.lst.delete(0, "end")
        self.pdf_paths.clear()

    def pick_out(self):
        f = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")])
        if f:
            self.var_out.set(f)

    def log(self, msg):
        # 背景執行緒只放進佇列，由主執行緒更新畫面（Tk 非執行緒安全）
        self.msg_q.put(("log", msg))

    def _poll(self):
        try:
            while True:
                kind, data = self.msg_q.get_nowait()
                if kind == "log":
                    self.txt.insert("end", data + "\n")
                    self.txt.see("end")
                elif kind == "info":
                    messagebox.showinfo("完成", data)
                elif kind == "error":
                    messagebox.showerror("錯誤", data)
                elif kind == "done":
                    self.pb.stop()
                    self.btn.config(state="normal")
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def run(self):
        if not self.pdf_paths:
            messagebox.showwarning("提示", "請先加入 PDF 檔案")
            return
        out = self.var_out.get().strip()
        if not out:
            messagebox.showwarning("提示", "請指定輸出 Excel 路徑")
            return
        try:
            if not parse_page_range(self.var_range.get(), 9999):
                raise ValueError
        except ValueError:
            messagebox.showerror("錯誤", "頁碼範圍格式不正確")
            return

        self.btn.config(state="disabled")
        self.pb.start(10)
        self.txt.delete("1.0", "end")

        # 在主執行緒先取出所有設定值，背景執行緒不可碰 Tk 物件
        args = (list(self.pdf_paths), out, self.var_range.get(), self.var_mode.get(),
                self.var_strategy.get(), self.var_fallback.get(), self.var_num.get(),
                self.var_header.get())

        def worker():
            try:
                saved = convert(*args, self.log)
                self.msg_q.put(("info", f"已輸出：\n{saved}"))
            except PermissionError:
                self.log("✖ 無法寫入，請確認 Excel 檔案未被開啟")
                self.msg_q.put(("error", "無法寫入，請先關閉該 Excel 檔"))
            except Exception as e:
                details = traceback.format_exc()
                record_error(details)
                self.log("✖ 發生錯誤：\n" + details)
                self.msg_q.put(("error", str(e)))
            finally:
                self.msg_q.put(("done", None))

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        try:
            index = sys.argv.index("--selftest")
            sys.exit(run_selftest(sys.argv[index + 1]))
        except Exception:
            record_error(traceback.format_exc())
            sys.exit(2)
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PdfToExcel.1")
    install_error_handler()
    App().mainloop()
