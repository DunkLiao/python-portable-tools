# -*- coding: utf-8 -*-
"""
ExcelToAccess.py
================
Excel → Access 匯入工具（Python + pyodbc + ttk）

功能
 1. 指定 Excel 檔與 Access 檔（.accdb / .mdb）；Access 不存在時自動建立
 2. 可勾選一或多個工作頁作為來源；工作頁名稱 = 資料表名稱（可修改）
 3. 第一列 = 欄位名稱；欄位型態自動判定，可於畫面調整「欄位名稱 / 型態 / 長度」
 4. 每張表可個別設定寫入模式：
      新增 (Add)          ：建立新資料表並寫入；資料表已存在時不覆蓋（略過並提示）
      附加 (Append)       ：保留原資料，附加本次資料（資料表不存在則自動建立）
      重新匯入 (Replace)  ：清空整張表資料後重新寫入（資料表不存在則自動建立）
 5. 寫入前先完成全部資料轉換檢核；每張表獨立交易（Commit / Rollback），寫入後核對筆數

環境需求
 pip install pandas openpyxl pyodbc
 (選用) pip install pywin32     → 以 ADOX 建立 Access 檔（未安裝時改用 ODBC 方式建立）
 (選用) pip install xlrd        → 讀取舊版 .xls
 需安裝 Microsoft Access Database Engine（ACE），且位元數需與 Python 相同
"""

import os
import sys
import re
import queue
import threading
import tempfile
import traceback
import datetime as dt
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import pandas as pd
import pyodbc

# ──────────────────────────────────────────────────────────────
# 常數
# ──────────────────────────────────────────────────────────────
APP_TITLE = "Excel → Access 匯入工具"
APP_NAME = "ExcelToAccess"


def resource_path(*parts):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).joinpath(*parts)


def user_data_dir():
    path = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_error(exc):
    log = user_data_dir() / "error.log"
    with log.open("a", encoding="utf-8") as stream:
        stream.write(f"\n{dt.datetime.now().isoformat()}\n")
        traceback.print_exception(type(exc), exc, exc.__traceback__, file=stream)
    return log


def run_selftest(outfile):
    checks = []
    failures = []
    for name, check in (
        ("pandas Excel engine", lambda: __import__("openpyxl")),
        ("legacy Excel engine", lambda: __import__("xlrd")),
        ("ODBC module", lambda: pyodbc.drivers()),
        ("window icon", lambda: resource_path("assets", "icon.ico").stat()),
    ):
        try:
            check()
            checks.append(f"{name}: OK")
        except Exception as exc:
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
    try:
        probe = user_data_dir() / ".selftest"
        probe.write_text("OK", encoding="utf-8")
        probe.unlink()
        checks.append("data directory: OK")
    except Exception as exc:
        failures.append(f"data directory: {type(exc).__name__}: {exc}")
    if has_access_driver():
        try:
            with tempfile.TemporaryDirectory() as tmp:
                db = Path(tmp) / "selftest.accdb"
                method = create_access_db(str(db))
                conn = connect_access(str(db))
                conn.close()
                checks.append(f"Access database creation: OK ({method})")
        except Exception as exc:
            failures.append(f"Access database creation: {type(exc).__name__}: {exc}")
    else:
        checks.append("Access database creation: skipped (driver not installed)")
    lines = ["SELFTEST FAILED" if failures else "SELFTEST OK",
             f"frozen={getattr(sys, 'frozen', False)}", f"python={sys.version.split()[0]}",
             *checks, *failures]
    Path(outfile).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failures else 0
ACCESS_DRIVER = "Microsoft Access Driver (*.mdb, *.accdb)"
BATCH_SIZE = 500
MAX_FIELDS = 255
LONG_MIN, LONG_MAX = -2147483648, 2147483647

TYPE_OPTIONS = ["TEXT", "LONGTEXT", "LONG", "DOUBLE", "CURRENCY", "DATETIME", "YESNO"]
TYPE_HINT = (
    "TEXT=簡短文字(1~255)　LONGTEXT=長文字(備忘)　LONG=長整數　DOUBLE=雙精度數值　"
    "CURRENCY=貨幣　DATETIME=日期時間　YESNO=是/否"
)
MODE_LABELS = {"ADD": "新增 (Add)", "APPEND": "附加 (Append)", "REPLACE": "重新匯入 (Replace)"}
LABEL_TO_MODE = {v: k for k, v in MODE_LABELS.items()}

TRUE_SET = {"1", "Y", "YES", "T", "TRUE", "是", "V", "○", "-1"}
FALSE_SET = {"0", "N", "NO", "F", "FALSE", "否", "X", ""}


class UserError(Exception):
    """可預期的業務錯誤（訊息直接顯示給使用者）"""


# ──────────────────────────────────────────────────────────────
# 設定物件
# ──────────────────────────────────────────────────────────────
class FieldConfig:
    def __init__(self, excel_col, name, ftype, length, null_cnt, sample):
        self.excel_col = excel_col      # DataFrame 欄位（原始標題）
        self.name = name                # Access 欄位名稱
        self.ftype = ftype              # TYPE_OPTIONS 之一
        self.length = length            # TEXT 才有長度
        self.null_cnt = null_cnt
        self.sample = sample


class SheetConfig:
    def __init__(self, sheet_name, iid):
        self.sheet_name = sheet_name
        self.iid = iid
        self.table_name = sanitize_name(sheet_name, "Sheet")
        self.mode = "ADD"
        self.selected = False
        self.df = None
        self.fields = []
        self.status = ""

    @property
    def loaded(self):
        return self.df is not None


# ──────────────────────────────────────────────────────────────
# 名稱處理
# ──────────────────────────────────────────────────────────────
def sanitize_name(name, default):
    """Access 物件名稱不可含 . ! ` [ ] 及控制字元，不可空白開頭，最長 64 字"""
    s = "" if name is None else str(name)
    s = re.sub(r"[\x00-\x1f]", "", s)
    s = re.sub(r"[.!`\[\]\"]", "_", s)
    s = s.strip()
    return (s or default)[:64]


def make_unique(names):
    seen, out = set(), []
    for n in names:
        base, k, cand = n, 1, n
        while cand.lower() in seen:
            k += 1
            cand = f"{base[:60]}_{k}"
        seen.add(cand.lower())
        out.append(cand)
    return out


def q(name):
    return f"[{name}]"


# ──────────────────────────────────────────────────────────────
# Excel 讀取與型態判定
# ──────────────────────────────────────────────────────────────
def read_sheet(xls, sheet_name):
    df = xls.parse(sheet_name, header=0, dtype=object)   # 第一列 = 欄位名稱；dtype=object 保留原始值（避免 "001" 被轉成 1）
    df = df.dropna(how="all")                      # 去除整列空白（保留原 index 以回報 Excel 列號）
    keep = [c for c in df.columns
            if not (str(c).startswith("Unnamed:") and df[c].isna().all())]
    return df[keep]


def _all_whole(arr):
    try:
        a = np.asarray(arr, dtype=float)
        return bool(np.all(np.mod(a, 1) == 0))
    except Exception:
        return False


def infer_type(series):
    s = series.dropna()
    if s.empty:
        return "TEXT", 255
    if pd.api.types.is_bool_dtype(s):
        return "YESNO", ""
    if pd.api.types.is_datetime64_any_dtype(s):
        return "DATETIME", ""
    if pd.api.types.is_numeric_dtype(s):
        if _all_whole(s) and s.min() >= LONG_MIN and s.max() <= LONG_MAX:
            return "LONG", ""
        return "DOUBLE", ""

    vals = s.tolist()
    if all(isinstance(v, (bool, np.bool_)) for v in vals):
        return "YESNO", ""
    if all(isinstance(v, (dt.datetime, dt.date, pd.Timestamp)) for v in vals):
        return "DATETIME", ""
    if all(isinstance(v, (int, float, np.integer, np.floating))
           and not isinstance(v, (bool, np.bool_)) for v in vals):
        if _all_whole(vals) and min(vals) >= LONG_MIN and max(vals) <= LONG_MAX:
            return "LONG", ""
        return "DOUBLE", ""
    # 其餘（含混合型、文字型數字如 "001234"）一律文字，避免前導 0 遺失
    maxlen = max(len(str(v)) for v in vals)
    return ("LONGTEXT", "") if maxlen > 255 else ("TEXT", 255)


def build_fields(df):
    names = []
    for i, c in enumerate(df.columns, start=1):
        raw = f"F{i}" if str(c).startswith("Unnamed:") else str(c)
        names.append(sanitize_name(raw, f"F{i}"))
    names = make_unique(names)

    fields = []
    for c, n in zip(df.columns, names):
        ftype, length = infer_type(df[c])
        s = df[c].dropna()
        sample = "" if s.empty else str(s.iloc[0])[:40]
        fields.append(FieldConfig(c, n, ftype, length, int(df[c].isna().sum()), sample))
    return fields


# ──────────────────────────────────────────────────────────────
# 值轉換
# ──────────────────────────────────────────────────────────────
def _is_null(v):
    if v is None:
        return True
    if isinstance(v, str):
        return False
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _to_number(v):
    if isinstance(v, (bool, np.bool_)):
        return int(v)
    if isinstance(v, (int, float, np.integer, np.floating)):
        return float(v)
    if isinstance(v, str):
        return float(v.strip().replace(",", ""))
    raise ValueError("無法轉為數值")


def _to_datetime(v):
    if isinstance(v, pd.Timestamp):
        d = v.to_pydatetime()
    elif isinstance(v, dt.datetime):
        d = v
    elif isinstance(v, dt.date):
        d = dt.datetime.combine(v, dt.time())
    elif isinstance(v, (int, float, np.integer, np.floating)):   # Excel 序號日期
        d = dt.datetime(1899, 12, 30) + dt.timedelta(days=float(v))
    elif isinstance(v, str):
        d = pd.to_datetime(v.strip()).to_pydatetime()
    else:
        raise ValueError("無法轉為日期")
    return d.replace(microsecond=0, tzinfo=None)   # Access 不接受毫秒


def to_db_value(v, f):
    t = f.ftype
    if _is_null(v) or (isinstance(v, str) and not v.strip() and t not in ("TEXT", "LONGTEXT")):
        return False if t == "YESNO" else None

    if t in ("TEXT", "LONGTEXT"):
        if isinstance(v, (float, np.floating)) and float(v).is_integer():
            s = str(int(v))
        elif isinstance(v, (pd.Timestamp, dt.datetime)):
            s = v.strftime("%Y-%m-%d %H:%M:%S" if (v.hour or v.minute or v.second) else "%Y-%m-%d")
        elif isinstance(v, (bool, np.bool_)):
            s = "TRUE" if v else "FALSE"
        else:
            s = str(v)
        if t == "TEXT":
            limit = int(f.length or 255)
            if len(s) > limit:
                raise ValueError(f"文字長度 {len(s)} 超過欄位長度 {limit}（可加大長度或改 LONGTEXT）")
        return s

    if t == "LONG":
        x = _to_number(v)
        if not float(x).is_integer():
            raise ValueError("非整數（可改 DOUBLE）")
        x = int(x)
        if not LONG_MIN <= x <= LONG_MAX:
            raise ValueError("超出長整數範圍（可改 DOUBLE 或 TEXT）")
        return x
    if t == "DOUBLE":
        return float(_to_number(v))
    if t == "CURRENCY":
        return round(float(_to_number(v)), 4)
    if t == "DATETIME":
        return _to_datetime(v)
    if t == "YESNO":
        if isinstance(v, (bool, np.bool_)):
            return bool(v)
        if isinstance(v, (int, float, np.integer, np.floating)):
            return float(v) != 0
        s = str(v).strip().upper()
        if s in TRUE_SET:
            return True
        if s in FALSE_SET:
            return False
        raise ValueError("無法轉為 是/否")
    raise ValueError(f"未知型態 {t}")


def build_rows(sc, max_errors=20):
    df, fields = sc.df, sc.fields
    cols = [df[f.excel_col].tolist() for f in fields]
    idx = df.index.tolist()
    rows, errors = [], []
    for r in range(len(df)):
        row = []
        for j, f in enumerate(fields):
            v = cols[j][r]
            try:
                row.append(to_db_value(v, f))
            except Exception as e:
                errors.append(f"Excel 第 {idx[r] + 2} 列，欄位 [{f.name}]，值「{v}」：{e}")
                row.append(None)
        rows.append(tuple(row))
        if len(errors) >= max_errors:
            break
    return rows, errors


# ──────────────────────────────────────────────────────────────
# Access 操作
# ──────────────────────────────────────────────────────────────
def has_access_driver():
    return ACCESS_DRIVER in pyodbc.drivers()


def connect_access(path):
    return pyodbc.connect(f"DRIVER={{{ACCESS_DRIVER}}};DBQ={path};", autocommit=False)


def list_tables(conn):
    cur = conn.cursor()
    try:
        return [r.table_name for r in cur.tables(tableType="TABLE")]
    finally:
        cur.close()


def list_columns(conn, table):
    cur = conn.cursor()
    try:
        return [r.column_name for r in cur.columns(table=table)]
    finally:
        cur.close()


def create_access_db(path):
    """建立空白 Access 檔：優先 ADOX（pywin32），失敗則改用 ODBC SQLConfigDataSource"""
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    ext = os.path.splitext(path)[1].lower()
    errs = []

    try:
        import win32com.client
        cat = win32com.client.Dispatch("ADOX.Catalog")
        cs = f"Provider=Microsoft.ACE.OLEDB.12.0;Data Source={path};"
        if ext == ".mdb":
            cs += "Jet OLEDB:Engine Type=5;"
        cat.Create(cs)
        try:
            cat.ActiveConnection.Close()
        except Exception:
            pass
        del cat
        if os.path.exists(path):
            return "ADOX"
    except Exception as e:
        errs.append(f"ADOX：{e}")

    try:
        import ctypes
        key = "CREATE_DBV12" if ext == ".accdb" else "CREATE_DB"
        attrs = f'{key}="{path}" General\0\0'
        # SQLConfigDataSourceW expects a double-NUL-terminated character buffer.
        # Passing a Python str with embedded NULs makes ctypes reject it.
        config = ctypes.windll.ODBCCP32.SQLConfigDataSourceW
        config.argtypes = (ctypes.c_void_p, ctypes.c_ushort,
                           ctypes.c_wchar_p, ctypes.c_wchar_p)
        config.restype = ctypes.c_int
        ok = config(None, 1, ACCESS_DRIVER, ctypes.create_unicode_buffer(attrs))
        if ok and os.path.exists(path):
            return "ODBC"
        errs.append("ODBC：SQLConfigDataSource 回傳失敗")
    except Exception as e:
        errs.append(f"ODBC：{e}")

    raise RuntimeError("無法建立 Access 檔：\n" + "\n".join(errs))


def field_ddl(f):
    if f.ftype == "TEXT":
        return f"TEXT({int(f.length or 255)})"
    if f.ftype == "LONGTEXT":
        return "MEMO"
    if f.ftype == "YESNO":
        return "BIT"
    return f.ftype


def create_table_sql(sc):
    cols = ",\n  ".join(f"{q(f.name)} {field_ddl(f)}" for f in sc.fields)
    return f"CREATE TABLE {q(sc.table_name)} (\n  {cols}\n)"


def insert_sql(sc, table_name=None):
    cols = ", ".join(q(f.name) for f in sc.fields)
    ph = ", ".join(["?"] * len(sc.fields))
    return f"INSERT INTO {q(table_name or sc.table_name)} ({cols}) VALUES ({ph})"


# ──────────────────────────────────────────────────────────────
# 背景匯入執行緒
# ──────────────────────────────────────────────────────────────
class ImportWorker(threading.Thread):
    def __init__(self, access_path, sheets, msg_q, single_tx=True):
        super().__init__(daemon=True)
        self.access_path = access_path
        self.sheets = sheets
        self.q = msg_q
        self.single_tx = single_tx
        self.results = []

    def log(self, text):
        self.q.put(("log", text))

    def status(self, sc, text):
        self.q.put(("status", sc.iid, text))

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.log(f"✖ 發生未預期錯誤：{e}\n{traceback.format_exc()}")
            self.results.append(("(全部)", "失敗", str(e)))
        finally:
            self.q.put(("done", self.results))

    def _run(self):
        total = sum(len(s.df) for s in self.sheets)
        self.q.put(("max", max(total, 1)))
        done = 0
        conn = connect_access(self.access_path)
        try:
            for sc in self.sheets:
                start_done = done
                ok, msg = self._import_one(conn, sc, lambda n: self._progress(start_done + n))
                done = start_done + len(sc.df)
                self.q.put(("progress", done))
                self.results.append((sc.table_name, "成功" if ok else "失敗", msg))
                self.status(sc, ("✔ " if ok else "✖ ") + msg)
        finally:
            conn.close()

    def _progress(self, n):
        self.q.put(("progress", n))

    def _import_one(self, conn, sc, progress_cb):
        self.log(f"▶ 工作頁 [{sc.sheet_name}] → 資料表 [{sc.table_name}]，模式：{MODE_LABELS[sc.mode]}")
        self.status(sc, "處理中…")

        # 1) 先完成所有資料轉換檢核，未通過不異動資料庫
        rows, errs = build_rows(sc)
        if errs:
            for e in errs:
                self.log(f"   ✖ {e}")
            if len(errs) >= 20:
                self.log("   …錯誤過多，僅列前 20 筆")
            self.log("   ✖ 資料轉換檢核未通過，本表未寫入")
            return False, f"資料檢核失敗 {len(errs)} 筆以上"

        existing = {t.lower(): t for t in list_tables(conn)}
        real_name = existing.get(sc.table_name.lower())
        exists = real_name is not None
        table = real_name or sc.table_name
        created = False
        cur = conn.cursor()
        try:
            # 2) 依模式處理資料表
            if sc.mode == "ADD" and exists:
                raise UserError("資料表已存在；新增模式不覆蓋，請改用「附加」或「重新匯入」")

            if not exists:
                ddl = create_table_sql(sc)
                cur.execute(ddl)
                conn.commit()          # DDL 先提交；後續失敗時會 DROP 回復
                created = True
                self.log(f"   建立資料表：\n{ddl}")
            else:
                db_cols = {c.lower() for c in list_columns(conn, table)}
                missing = [f.name for f in sc.fields if f.name.lower() not in db_cols]
                if missing:
                    raise UserError("Access 資料表缺少欄位：" + "、".join(missing))

            before = 0
            if exists and sc.mode == "APPEND":
                before = cur.execute(f"SELECT COUNT(*) FROM {q(table)}").fetchone()[0]
            if exists and sc.mode == "REPLACE":
                cur.execute(f"DELETE FROM {q(table)}")
                self.log(f"   已清空原資料 {cur.rowcount if cur.rowcount >= 0 else ''} 筆")

            # 3) 批次寫入
            sql = insert_sql(sc, table)
            for i in range(0, len(rows), BATCH_SIZE):
                chunk = rows[i:i + BATCH_SIZE]
                cur.executemany(sql, chunk)
                if not self.single_tx:
                    conn.commit()
                progress_cb(i + len(chunk))
            conn.commit()

            # 4) 筆數核對
            after = cur.execute(f"SELECT COUNT(*) FROM {q(table)}").fetchone()[0]
            expected = before + len(rows)
            if after != expected:
                self.log(f"   ⚠ 筆數核對不符：預期 {expected}，實際 {after}")
                return False, f"筆數不符（預期 {expected}／實際 {after}）"
            self.log(f"   ✔ 寫入 {len(rows)} 筆，資料表目前共 {after} 筆")
            return True, f"寫入 {len(rows)} 筆（表內共 {after} 筆）"

        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            if created:
                try:
                    cur.execute(f"DROP TABLE {q(table)}")
                    conn.commit()
                    self.log("   已移除本次建立的資料表")
                except Exception:
                    pass
            msg = str(e) if isinstance(e, UserError) else f"{type(e).__name__}: {e}"
            if "lock count exceeded" in msg.lower() or "共用鎖定" in msg:
                msg += "（資料量過大：請取消勾選「單一交易」後重試）"
            self.log(f"   ✖ 失敗並已回復：{msg}")
            return False, msg
        finally:
            cur.close()


# ──────────────────────────────────────────────────────────────
# 主畫面
# ──────────────────────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.iconbitmap(str(resource_path("assets", "icon.ico")))
        self.geometry("1320x820")
        self.minsize(1050, 680)

        self.xls = None
        self.sheets = {}            # iid -> SheetConfig
        self.current = None
        self.existing_tables = set()
        self.msg_q = queue.Queue()
        self.worker = None
        self._editor = None

        self.var_excel = tk.StringVar()
        self.var_access = tk.StringVar()
        self.var_bulk_mode = tk.StringVar(value=MODE_LABELS["ADD"])
        self.var_single_tx = tk.BooleanVar(value=True)
        self.var_status = tk.StringVar(value="就緒")

        self._build_style()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._poll_queue)

        if not has_access_driver():
            self.log("⚠ 找不到 ODBC 驅動程式「Microsoft Access Driver (*.mdb, *.accdb)」，"
                     "請安裝 Access Database Engine，且位元數需與 Python 相同。")
            self.log(f"   目前可用驅動：{', '.join(pyodbc.drivers()) or '(無)'}")

    def report_callback_exception(self, exc_type, exc, tb):
        exc.__traceback__ = tb
        log = write_error(exc)
        messagebox.showerror(APP_TITLE, f"程式發生錯誤，詳細記錄位於：\n{log}")

    # ---------- 版面 ----------
    def _build_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        font = ("Microsoft JhengHei UI", 10)
        st.configure(".", font=font)
        st.configure("Treeview", rowheight=24, font=font)
        st.configure("Treeview.Heading", font=("Microsoft JhengHei UI", 10, "bold"))
        st.configure("Accent.TButton", font=("Microsoft JhengHei UI", 11, "bold"), padding=(14, 6))

    def _build_ui(self):
        # ① 檔案設定
        top = ttk.LabelFrame(self, text="① 檔案設定", padding=8)
        top.pack(fill="x", padx=8, pady=(8, 4))
        ttk.Label(top, text="Excel 檔案：").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.var_excel).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(top, text="瀏覽…", command=self.browse_excel).grid(row=0, column=2, padx=2)
        ttk.Button(top, text="載入工作頁", command=self.load_workbook).grid(row=0, column=3, padx=2)
        ttk.Label(top, text="Access 檔案：").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(top, textvariable=self.var_access).grid(row=1, column=1, sticky="ew", padx=4, pady=(6, 0))
        ttk.Button(top, text="選擇 / 新建…", command=self.browse_access).grid(row=1, column=2, padx=2, pady=(6, 0))
        ttk.Button(top, text="檢查既有資料表", command=lambda: self.refresh_table_status(False)
                   ).grid(row=1, column=3, padx=2, pady=(6, 0))
        top.columnconfigure(1, weight=1)

        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=8, pady=4)

        # ② 工作頁
        left = ttk.LabelFrame(paned, text="② 工作頁 / 資料表（點 ☐ 勾選；雙擊「資料表名稱」「寫入模式」可修改）", padding=6)
        paned.add(left, weight=5)
        cols = ("sel", "sheet", "table", "mode", "rows", "status")
        self.tree_sheet = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        for c, t, w, a in [("sel", "選取", 50, "center"), ("sheet", "工作頁", 130, "w"),
                           ("table", "資料表名稱", 130, "w"), ("mode", "寫入模式", 140, "w"),
                           ("rows", "資料筆數", 80, "e"), ("status", "狀態", 220, "w")]:
            self.tree_sheet.heading(c, text=t)
            self.tree_sheet.column(c, width=w, anchor=a, stretch=(c == "status"))
        ys = ttk.Scrollbar(left, orient="vertical", command=self.tree_sheet.yview)
        self.tree_sheet.configure(yscrollcommand=ys.set)
        self.tree_sheet.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        bar = ttk.Frame(left)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(bar, text="全選", command=lambda: self.select_all(True)).pack(side="left")
        ttk.Button(bar, text="全不選", command=lambda: self.select_all(False)).pack(side="left", padx=4)
        ttk.Label(bar, text="　批次模式：").pack(side="left")
        ttk.Combobox(bar, textvariable=self.var_bulk_mode, values=list(MODE_LABELS.values()),
                     state="readonly", width=18).pack(side="left")
        ttk.Button(bar, text="套用至勾選", command=self.apply_bulk_mode).pack(side="left", padx=4)
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree_sheet.bind("<Button-1>", self.on_sheet_click)
        self.tree_sheet.bind("<Double-1>", self.on_sheet_double)
        self.tree_sheet.bind("<<TreeviewSelect>>", self.on_sheet_select)
        self.tree_sheet.bind("<MouseWheel>", lambda e: self._end_edit())

        # ③ 欄位
        right = ttk.LabelFrame(paned, text="③ 欄位設定（雙擊「Access 欄位名稱」「型態」「長度」可修改）", padding=6)
        paned.add(right, weight=6)
        self.lbl_field_title = ttk.Label(right, text="請於左側點選工作頁", foreground="#7a1f2b")
        self.lbl_field_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        fcols = ("no", "excel", "field", "type", "length", "nulls", "sample")
        self.tree_field = ttk.Treeview(right, columns=fcols, show="headings", selectmode="browse")
        for c, t, w, a in [("no", "#", 40, "e"), ("excel", "Excel 標題", 130, "w"),
                           ("field", "Access 欄位名稱", 140, "w"), ("type", "型態", 100, "w"),
                           ("length", "長度", 60, "e"), ("nulls", "空值數", 65, "e"),
                           ("sample", "樣本值", 180, "w")]:
            self.tree_field.heading(c, text=t)
            self.tree_field.column(c, width=w, anchor=a, stretch=(c == "sample"))
        fys = ttk.Scrollbar(right, orient="vertical", command=self.tree_field.yview)
        self.tree_field.configure(yscrollcommand=fys.set)
        self.tree_field.grid(row=1, column=0, sticky="nsew")
        fys.grid(row=1, column=1, sticky="ns")
        fbar = ttk.Frame(right)
        fbar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(fbar, text="重新判定型態", command=self.reinfer_types).pack(side="left")
        ttk.Button(fbar, text="預覽 CREATE TABLE", command=self.preview_ddl).pack(side="left", padx=4)
        ttk.Label(right, text=TYPE_HINT, foreground="#666", wraplength=620).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        self.tree_field.bind("<Button-1>", lambda e: self._end_edit())
        self.tree_field.bind("<Double-1>", self.on_field_double)
        self.tree_field.bind("<MouseWheel>", lambda e: self._end_edit())

        # ④ 執行
        bottom = ttk.LabelFrame(self, text="④ 執行", padding=8)
        bottom.pack(fill="both", padx=8, pady=(4, 8))
        run_bar = ttk.Frame(bottom)
        run_bar.pack(fill="x")
        self.btn_run = ttk.Button(run_bar, text="開始寫入 Access", style="Accent.TButton",
                                  command=self.start_import)
        self.btn_run.pack(side="left")
        ttk.Checkbutton(run_bar, text="單一交易（失敗時整表回復；超大資料量可取消勾選）",
                        variable=self.var_single_tx).pack(side="left", padx=10)
        self.progress = ttk.Progressbar(run_bar, mode="determinate", length=320)
        self.progress.pack(side="left", padx=10)
        ttk.Label(run_bar, textvariable=self.var_status).pack(side="left")
        log_frame = ttk.Frame(bottom)
        log_frame.pack(fill="both", expand=True, pady=(6, 0))
        self.txt_log = tk.Text(log_frame, height=10, wrap="word", font=("Consolas", 10))
        lys = ttk.Scrollbar(log_frame, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=lys.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        lys.pack(side="right", fill="y")

    # ---------- 共用 ----------
    def log(self, text):
        ts = dt.datetime.now().strftime("%H:%M:%S")
        self.txt_log.insert("end", f"[{ts}] {text}\n")
        self.txt_log.see("end")

    @property
    def running(self):
        return self.worker is not None and self.worker.is_alive()

    def _start_edit(self, tree, iid, col, current, values=None, on_commit=None):
        self._end_edit()
        bbox = tree.bbox(iid, col)
        if not bbox:
            return
        x, y, w, h = bbox
        is_combo = values is not None
        if is_combo:
            wid = ttk.Combobox(tree, values=values, state="readonly")
            wid.set(current)
        else:
            wid = ttk.Entry(tree)
            wid.insert(0, current)
            wid.select_range(0, "end")
        wid.place(x=x, y=y, width=max(w, 150) if is_combo else w, height=h)
        state = {"done": False}

        def finish(ok):
            if state["done"]:
                return
            state["done"] = True
            val = wid.get()
            wid.destroy()
            self._editor = None
            if ok and on_commit:
                on_commit(val)

        wid.bind("<Return>", lambda e: finish(True))
        wid.bind("<Escape>", lambda e: finish(False))
        if is_combo:
            wid.bind("<<ComboboxSelected>>", lambda e: finish(True))
        else:
            wid.bind("<FocusOut>", lambda e: finish(True))
        wid.focus_set()
        self._editor = (finish, is_combo)

    def _end_edit(self):
        if self._editor:
            finish, is_combo = self._editor
            finish(not is_combo)

    # ---------- 檔案 ----------
    def browse_excel(self):
        p = filedialog.askopenfilename(
            title="選擇 Excel 檔案",
            filetypes=[("Excel 檔案", "*.xlsx *.xlsm *.xls"), ("所有檔案", "*.*")])
        if not p:
            return
        self.var_excel.set(os.path.normpath(p))
        if not self.var_access.get().strip():
            self.var_access.set(os.path.splitext(os.path.normpath(p))[0] + ".accdb")
        self.load_workbook()

    def browse_access(self):
        cur = self.var_access.get().strip()
        p = filedialog.asksaveasfilename(
            title="選擇或新建 Access 檔案（不存在將自動建立）",
            defaultextension=".accdb", confirmoverwrite=False,
            initialdir=os.path.dirname(cur) if cur else None,
            initialfile=os.path.basename(cur) if cur else "",
            filetypes=[("Access 資料庫", "*.accdb"), ("Access 2003", "*.mdb")])
        if p:
            self.var_access.set(os.path.normpath(p))
            self.refresh_table_status(True)

    def load_workbook(self):
        if self.running:
            return
        path = self.var_excel.get().strip()
        if not os.path.isfile(path):
            messagebox.showwarning(APP_TITLE, "請先選擇存在的 Excel 檔案。")
            return
        try:
            if self.xls is not None:
                self.xls.close()
            self.xls = pd.ExcelFile(path)
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"開啟 Excel 失敗：\n{e}")
            return

        self.tree_sheet.delete(*self.tree_sheet.get_children())
        self.tree_field.delete(*self.tree_field.get_children())
        self.sheets.clear()
        self.current = None
        self.lbl_field_title.config(text="請於左側點選工作頁")

        names = self.xls.sheet_names
        for i, n in enumerate(names):
            sc = SheetConfig(n, f"s{i}")
            self.sheets[sc.iid] = sc
        uniq = make_unique([sc.table_name for sc in self.sheets.values()])
        for sc, t in zip(self.sheets.values(), uniq):
            sc.table_name = t
            self.tree_sheet.insert("", "end", iid=sc.iid, values=self._sheet_values(sc))
        self.log(f"已載入 Excel：{os.path.basename(path)}，共 {len(names)} 個工作頁")
        self.refresh_table_status(True)

    def refresh_table_status(self, silent=True):
        self.existing_tables = set()
        path = self.var_access.get().strip()
        if path and os.path.isfile(path) and has_access_driver():
            try:
                conn = connect_access(path)
                try:
                    self.existing_tables = {t.lower() for t in list_tables(conn)}
                finally:
                    conn.close()
                if not silent:
                    self.log(f"Access 既有資料表 {len(self.existing_tables)} 張")
            except Exception as e:
                if not silent:
                    messagebox.showerror(APP_TITLE, f"讀取 Access 失敗：\n{e}")
        elif not silent and path and not os.path.isfile(path):
            self.log("Access 檔案尚不存在，執行時將自動建立。")
        for sc in self.sheets.values():
            sc.status = ""
            self._refresh_sheet_row(sc)

    # ---------- 工作頁清單 ----------
    def _table_state(self, sc):
        return "Access 已有此表" if sc.table_name.lower() in self.existing_tables else "新資料表"

    def _sheet_values(self, sc):
        return ("☑" if sc.selected else "☐", sc.sheet_name, sc.table_name, MODE_LABELS[sc.mode],
                f"{len(sc.df):,}" if sc.loaded else "未載入",
                sc.status or self._table_state(sc))

    def _refresh_sheet_row(self, sc):
        if self.tree_sheet.exists(sc.iid):
            self.tree_sheet.item(sc.iid, values=self._sheet_values(sc))

    def ensure_loaded(self, sc):
        if sc.loaded:
            return True
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            sc.df = read_sheet(self.xls, sc.sheet_name)
            sc.fields = build_fields(sc.df)
            self.log(f"讀取工作頁 [{sc.sheet_name}]：{len(sc.df):,} 列、{len(sc.fields)} 欄")
            return True
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"讀取工作頁 [{sc.sheet_name}] 失敗：\n{e}")
            return False
        finally:
            self.config(cursor="")
            self._refresh_sheet_row(sc)

    def on_sheet_click(self, event):
        self._end_edit()
        if self.running or self.tree_sheet.identify_region(event.x, event.y) != "cell":
            return
        iid = self.tree_sheet.identify_row(event.y)
        if iid and self.tree_sheet.identify_column(event.x) == "#1":
            sc = self.sheets[iid]
            sc.selected = not sc.selected
            if sc.selected and not self.ensure_loaded(sc):
                sc.selected = False
            self._refresh_sheet_row(sc)

    def on_sheet_select(self, _event=None):
        sel = self.tree_sheet.selection()
        if not sel:
            return
        sc = self.sheets[sel[0]]
        if not self.ensure_loaded(sc):
            return
        self.current = sc
        self.fill_fields()

    def on_sheet_double(self, event):
        if self.running:
            return
        iid = self.tree_sheet.identify_row(event.y)
        col = self.tree_sheet.identify_column(event.x)
        if not iid:
            return
        sc = self.sheets[iid]
        if col == "#3":
            self._start_edit(self.tree_sheet, iid, col, sc.table_name,
                             on_commit=lambda v: self._set_table_name(sc, v))
        elif col == "#4":
            self._start_edit(self.tree_sheet, iid, col, MODE_LABELS[sc.mode],
                             values=list(MODE_LABELS.values()),
                             on_commit=lambda v: self._set_mode(sc, v))

    def _set_table_name(self, sc, value):
        name = sanitize_name(value, sc.table_name)
        dup = [o for o in self.sheets.values() if o is not sc and o.table_name.lower() == name.lower()]
        if dup:
            messagebox.showwarning(APP_TITLE, f"資料表名稱「{name}」已被工作頁 [{dup[0].sheet_name}] 使用。")
            return
        sc.table_name = name
        sc.status = ""
        self._refresh_sheet_row(sc)
        if sc is self.current:
            self.fill_fields()

    def _set_mode(self, sc, label):
        sc.mode = LABEL_TO_MODE.get(label, sc.mode)
        self._refresh_sheet_row(sc)

    def select_all(self, flag):
        if self.running:
            return
        for sc in self.sheets.values():
            if flag and not self.ensure_loaded(sc):
                continue
            sc.selected = flag
            self._refresh_sheet_row(sc)

    def apply_bulk_mode(self):
        mode = LABEL_TO_MODE[self.var_bulk_mode.get()]
        n = 0
        for sc in self.sheets.values():
            if sc.selected:
                sc.mode = mode
                self._refresh_sheet_row(sc)
                n += 1
        self.log(f"已將 {n} 個勾選工作頁設為「{MODE_LABELS[mode]}」")

    # ---------- 欄位 ----------
    def fill_fields(self):
        self.tree_field.delete(*self.tree_field.get_children())
        sc = self.current
        if not sc:
            return
        self.lbl_field_title.config(
            text=f"工作頁：{sc.sheet_name}　→　資料表：{sc.table_name}　（{len(sc.fields)} 欄，{len(sc.df):,} 列）")
        for i, f in enumerate(sc.fields):
            self.tree_field.insert("", "end", iid=f"f{i}", values=self._field_values(i, f))

    @staticmethod
    def _field_values(i, f):
        return (i + 1, str(f.excel_col), f.name, f.ftype,
                f.length if f.ftype == "TEXT" else "", f.null_cnt, f.sample)

    def _refresh_field_row(self, i):
        self.tree_field.item(f"f{i}", values=self._field_values(i, self.current.fields[i]))

    def on_field_double(self, event):
        if self.running or not self.current:
            return
        iid = self.tree_field.identify_row(event.y)
        col = self.tree_field.identify_column(event.x)
        if not iid:
            return
        i = int(iid[1:])
        f = self.current.fields[i]
        if col == "#3":
            self._start_edit(self.tree_field, iid, col, f.name,
                             on_commit=lambda v: self._set_field_name(i, v))
        elif col == "#4":
            self._start_edit(self.tree_field, iid, col, f.ftype, values=TYPE_OPTIONS,
                             on_commit=lambda v: self._set_field_type(i, v))
        elif col == "#5":
            if f.ftype != "TEXT":
                self.log("僅 TEXT 型態可設定長度。")
                return
            self._start_edit(self.tree_field, iid, col, str(f.length),
                             on_commit=lambda v: self._set_field_length(i, v))

    def _set_field_name(self, i, value):
        fields = self.current.fields
        name = sanitize_name(value, fields[i].name)
        if any(j != i and f.name.lower() == name.lower() for j, f in enumerate(fields)):
            messagebox.showwarning(APP_TITLE, f"欄位名稱「{name}」重複。")
            return
        fields[i].name = name
        self._refresh_field_row(i)

    def _set_field_type(self, i, value):
        f = self.current.fields[i]
        f.ftype = value
        f.length = (f.length or 255) if value == "TEXT" else ""
        self._refresh_field_row(i)

    def _set_field_length(self, i, value):
        try:
            n = int(value)
            if not 1 <= n <= 255:
                raise ValueError
        except ValueError:
            messagebox.showwarning(APP_TITLE, "TEXT 長度須為 1～255 的整數；超過請改用 LONGTEXT。")
            return
        self.current.fields[i].length = n
        self._refresh_field_row(i)

    def reinfer_types(self):
        if not self.current or self.running:
            return
        if messagebox.askyesno(APP_TITLE, "重新判定將覆蓋此工作頁目前的欄位名稱與型態設定，是否繼續？"):
            self.current.fields = build_fields(self.current.df)
            self.fill_fields()

    def preview_ddl(self):
        if self.current:
            self.log(f"[{self.current.sheet_name}] 預覽 SQL：\n{create_table_sql(self.current)}")

    # ---------- 執行 ----------
    def _validate(self):
        targets = [sc for sc in self.sheets.values() if sc.selected]
        if not targets:
            raise UserError("請至少勾選一個工作頁。")
        path = self.var_access.get().strip()
        if not path:
            raise UserError("請指定 Access 檔案路徑。")
        if os.path.splitext(path)[1].lower() not in (".accdb", ".mdb"):
            raise UserError("Access 檔案副檔名須為 .accdb 或 .mdb。")
        if not has_access_driver():
            raise UserError("找不到 Access ODBC 驅動程式，請安裝 Access Database Engine（位元數需與 Python 相同）。")
        names = {}
        for sc in targets:
            if not self.ensure_loaded(sc):
                raise UserError(f"工作頁 [{sc.sheet_name}] 讀取失敗。")
            key = sc.table_name.lower()
            if key in names:
                raise UserError(f"資料表名稱重複：[{sc.table_name}]（工作頁 {names[key]} / {sc.sheet_name}）")
            names[key] = sc.sheet_name
            if not sc.fields:
                raise UserError(f"工作頁 [{sc.sheet_name}] 沒有任何欄位。")
            if len(sc.fields) > MAX_FIELDS:
                raise UserError(f"工作頁 [{sc.sheet_name}] 欄位數 {len(sc.fields)} 超過 Access 上限 255。")
            fn = [f.name.lower() for f in sc.fields]
            if len(fn) != len(set(fn)):
                raise UserError(f"工作頁 [{sc.sheet_name}] 有重複的 Access 欄位名稱。")
        return targets, os.path.abspath(path)

    def start_import(self):
        self._end_edit()
        if self.running:
            return
        try:
            targets, path = self._validate()
        except UserError as e:
            messagebox.showwarning(APP_TITLE, str(e))
            return

        self.refresh_table_status(True)
        to_clear = [sc.table_name for sc in targets
                    if sc.mode == "REPLACE" and sc.table_name.lower() in self.existing_tables]
        summary = "\n".join(f"・{sc.sheet_name} → {sc.table_name}　{MODE_LABELS[sc.mode]}　{len(sc.df):,} 筆"
                            for sc in targets)
        msg = f"即將寫入 Access：\n{path}\n\n{summary}"
        if to_clear:
            msg += "\n\n⚠ 以下資料表的既有資料將全部清空：\n" + "、".join(to_clear)
        if not messagebox.askyesno(APP_TITLE, msg + "\n\n是否確定執行？"):
            return

        if not os.path.isfile(path):
            try:
                how = create_access_db(path)
                self.log(f"已建立新的 Access 檔（{how}）：{path}")
            except Exception as e:
                messagebox.showerror(APP_TITLE, str(e))
                return

        for sc in targets:
            sc.status = "等待中"
            self._refresh_sheet_row(sc)
        self.progress.configure(value=0, maximum=1)
        self.var_status.set("寫入中…")
        self.btn_run.state(["disabled"])
        self.log("=" * 60)
        self.log(f"開始匯入，共 {len(targets)} 張資料表")
        self.worker = ImportWorker(path, targets, self.msg_q, self.var_single_tx.get())
        self.worker.start()

    def _poll_queue(self):
        try:
            while True:
                msg = self.msg_q.get_nowait()
                kind = msg[0]
                if kind == "log":
                    self.log(msg[1])
                elif kind == "max":
                    self.progress.configure(maximum=msg[1])
                elif kind == "progress":
                    self.progress.configure(value=msg[1])
                    mx = float(self.progress.cget("maximum")) or 1
                    self.var_status.set(f"寫入中… {msg[1] / mx:.0%}")
                elif kind == "status":
                    sc = self.sheets.get(msg[1])
                    if sc:
                        sc.status = msg[2]
                        self._refresh_sheet_row(sc)
                elif kind == "done":
                    self._on_done(msg[1])
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _on_done(self, results):
        self.btn_run.state(["!disabled"])
        ok = sum(1 for r in results if r[1] == "成功")
        ng = len(results) - ok
        self.var_status.set(f"完成：成功 {ok}、失敗 {ng}")
        self.log(f"匯入結束：成功 {ok} 張、失敗 {ng} 張")
        statuses = {sc.iid: sc.status for sc in self.sheets.values()}
        self.refresh_table_status(True)
        for sc in self.sheets.values():          # 保留本次執行結果訊息
            sc.status = statuses.get(sc.iid, "")
            self._refresh_sheet_row(sc)
        detail = "\n".join(f"{'✔' if r[1] == '成功' else '✖'} {r[0]}：{r[2]}" for r in results)
        (messagebox.showinfo if ng == 0 else messagebox.showwarning)(APP_TITLE, f"匯入完成\n\n{detail}")

    def on_close(self):
        if self.running and not messagebox.askyesno(APP_TITLE, "匯入仍在進行中，確定要關閉？"):
            return
        try:
            if self.xls is not None:
                self.xls.close()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest":
        sys.exit(run_selftest(sys.argv[2]))
    try:
        App().mainloop()
    except Exception as exc:
        log = write_error(exc)
        messagebox.showerror(APP_TITLE, f"程式無法啟動，詳細記錄位於：\n{log}")
        sys.exit(1)
