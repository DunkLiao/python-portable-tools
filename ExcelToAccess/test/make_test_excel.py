# -*- coding: utf-8 -*-
"""
make_test_excel.py
==================
產生 ExcelToAccess.py 的測試用 Excel 檔（可重複執行，內容固定）。

用法
    python test/make_test_excel.py            # 產生全部
    python test/make_test_excel.py --out D:\\tmp

產出
    sample_basic.xlsx   一般商業資料（3 個工作頁）
    sample_edge.xlsx    邊界 / 異常案例（型態判定、名稱清洗、空表）
    sample_bulk.xlsx    1,200 筆，驗證 BATCH_SIZE=500 的分批寫入
"""

import argparse
import datetime as dt
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATE_FMT = "yyyy-mm-dd"
DATETIME_FMT = "yyyy-mm-dd hh:mm:ss"


def write_book(path, sheets):
    with pd.ExcelWriter(
        path,
        engine="openpyxl",
        date_format=DATE_FMT,
        datetime_format=DATETIME_FMT,
    ) as writer:
        for name, df in sheets:
            df.to_excel(writer, sheet_name=name, index=False)
    print(f"  寫入 {path.name}：{len(sheets)} 個工作頁")


# ──────────────────────────────────────────────────────────────
# ① sample_basic.xlsx ─ 一般商業資料
# ──────────────────────────────────────────────────────────────
def basic_sheets():
    客戶 = pd.DataFrame({
        "客戶編號": [f"C{i:03d}" for i in range(1, 16)],
        "姓名": ["王小明", "陳美玲", "林志豪", "張雅婷", "李俊傑",
                 "吳淑芬", "劉建成", "黃怡君", "蔡文彬", "楊雅涵",
                 "許志偉", "鄭秀英", "周建宏", "何佳蓉", "高志明"],
        "性別": ["男", "女", "男", "女", "男", "女", "男", "女", "男", "女", "男", "女", "男", "女", "男"],
        "生日": [dt.date(1980 + i, (i % 12) + 1, (i % 27) + 1) for i in range(15)],
        "手機": [f"09{i + 10:02d}-{300 + i:03d}-{400 + i:03d}" for i in range(15)],
        "電子郵件": [f"customer{i + 1:02d}@example.com" for i in range(15)],
        "加入日期": [dt.date(2023, (i % 12) + 1, (i % 27) + 1) for i in range(15)],
        "是否VIP": [i % 4 == 0 for i in range(15)],
        "累積消費": [round(1250.5 * (i + 1), 2) for i in range(15)],
        "備註": [None if i % 3 else "長期合作客戶" for i in range(15)],
    })

    商品 = pd.DataFrame({
        "商品編號": [f"P-{i:03d}" for i in range(1, 13)],
        "品名": ["A4 影印紙", "黑色簽字筆", "無線滑鼠", "機械鍵盤", "27 吋螢幕",
                 "USB 隨身碟", "藍牙耳機", "行動電源", "桌上型檯燈", "折疊收納箱",
                 "保溫瓶", "環保提袋"],
        "分類": ["辦公用品", "辦公用品", "3C周邊", "3C周邊", "3C周邊",
                 "3C周邊", "3C周邊", "3C周邊", "家電", "居家", "居家", "居家"],
        "成本": [round(35.5 + i * 42.75, 2) for i in range(12)],
        "售價": [round(59.0 + i * 68.4, 2) for i in range(12)],
        "庫存": [120, 480, 65, 33, 18, 240, 52, 96, 41, 210, 88, 320],
        "上架日": [dt.date(2024, (i % 12) + 1, 5) for i in range(12)],
        "已停售": [i in (4, 10) for i in range(12)],
        "商品說明": (
            ["標準辦公用紙，500 張／包。"] * 11
            + ["限量聯名款，採加厚帆布製成，可承重 15 公斤；"
               "袋身附立體剪裁側袋與隱藏式拉鍊，並以水性油墨印刷，"
               "符合環保標章規範，適合日常採買、通勤與短期旅行使用，"
               "清洗後可重複使用，降低一次性塑膠袋消耗，為企業贈品與門市零售之常備品項，"
               "包裝採可回收紙材，出貨前均經人工品檢，若於運送過程中有任何破損，"
               "可於到貨七日內憑發票辦理換貨。"
               "本商品通過 CNS 15527 檢驗，洗滌建議以中性清潔劑手洗、陰乾，"
               "避免長時間曝曬與烘乾，以延長使用年限；如需大量採購或客製印刷，"
               "請洽業務窗口索取報價單與打樣時程，最低訂購量為 300 件，"
               "交期約 14 至 21 個工作日，离島與偏遠地區另計運費。"]
        ),
    })

    n = 40
    訂單明細 = pd.DataFrame({
        "訂單編號": [f"SO-2024-{i + 1:04d}" for i in range(n)],
        "訂單日期": [dt.datetime(2024, (i % 12) + 1, (i % 27) + 1, 9 + (i % 9), (i * 7) % 60, 0) for i in range(n)],
        "客戶編號": [f"C{(i % 15) + 1:03d}" for i in range(n)],
        "商品編號": [f"P-{(i % 12) + 1:03d}" for i in range(n)],
        "數量": [(i % 9) + 1 for i in range(n)],
        "單價": [round(59.0 + (i % 12) * 68.4, 2) for i in range(n)],
        "折扣": [0.0 if i % 3 else 0.05 for i in range(n)],
        "付款方式": [["信用卡", "ATM 轉帳", "貨到付款"][i % 3] for i in range(n)],
        "備註": [None if i % 5 else "客戶指定週末配送" for i in range(n)],
    })
    訂單明細["金額"] = [
        round(qty * price * (1 - disc), 2)
        for qty, price, disc in zip(訂單明細["數量"], 訂單明細["單價"], 訂單明細["折扣"])
    ]

    return [
        ("客戶資料", 客戶),
        ("訂單明細", 訂單明細),
        ("商品資料", 商品),
    ]


# ──────────────────────────────────────────────────────────────
# ② sample_edge.xlsx ─ 邊界與異常案例
# ──────────────────────────────────────────────────────────────
def edge_sheets():
    n = 10

    型態總覽 = pd.DataFrame({
        # 整數 → LONG
        "整數欄": list(range(1, n + 1)),
        # 含小數 → DOUBLE
        "小數欄": [1.5, 2.25, 3.125, 4.5, 5.75, 6.5, 7.25, 8.0, 9.5, 10.25],
        # 金額（預設 DOUBLE，可手動改 CURRENCY）
        "金額欄": [1234.5, 999.99, 0.5, 12500.0, 78.25, 300.0, 88.88, 1.05, 4200.0, 65.5],
        # 日期 → DATETIME
        "日期欄": [dt.date(2024, (i % 12) + 1, (i % 27) + 1) for i in range(n)],
        # 含時間 → DATETIME
        "日期時間欄": [dt.datetime(2024, (i % 12) + 1, (i % 27) + 1, i % 24, i * 6 % 60, 0) for i in range(n)],
        # 布林 → YESNO
        "是否欄": [i % 2 == 0 for i in range(n)],
        # 純文字 → TEXT(255)
        "文字欄": ["台北", "台中", "台南", "高雄", "花蓮", "台東", "新竹", "苗栗", "彰化", "屏東"],
        # 單格 300 字 → LONGTEXT
        "長文字欄": ["長" * 300] + [f"短句 {i}" for i in range(1, n)],
        # 前導零 → TEXT（不可變數字，避免掉 0）
        "產品代碼": ["001234", "000045", "009900", "000001", "012345", "000000", "007777", "001000", "000500", "009999"],
        # 超過 LONG 上限 → DOUBLE
        "大數值欄": [3000000000 + i * 1000000 for i in range(n)],
        # 數字與文字混雜 → TEXT
        "混合欄": [1, "N/A", 3.5, None, "待確認", 7, 8, None, 10, "?"],
        # 全空欄 → 仍建 TEXT(255)，並記為空值
        "空欄位": [None] * n,
        # 剛好 255 字 → TEXT(255) 可寫入
        "文字255": ["A" * 255] * n,
        # 256 字 → LONGTEXT
        "文字256": ["B" * 256] * n,
        # Y/N 等字串 → TEXT（可手動改 YESNO 驗證轉換）
        "文字是否": ["Y", "N", "是", "否", "TRUE", "FALSE", "1", "0", "V", "X"],
        # 日期字串 → TEXT（可手動改 DATETIME 驗證轉換）
        "日期字串": [f"2024-01-{i + 5:02d}" for i in range(n)],
        # Excel 序號（45296 = 2024-01-05）→ LONG（可手動改 DATETIME）
        "Excel序號": [45296 + i for i in range(n)],
    })

    # 工作表名稱含 . 與 !；兩張清洗後會撞名，驗證 make_unique
    名稱衝突A = pd.DataFrame({"代號": ["A1", "A2"], "說明": ["小數點工作表", "第二列"]})
    名稱衝突B = pd.DataFrame({"代號": ["B1", "B2"], "說明": ["驚嘆號工作表", "第二列"]})
    前後空白 = pd.DataFrame({"項目": ["甲", "乙"], "值": [1, 2]})

    # 欄位名稱：重複、含非法字元、空白、以及名為 Unnamed: 0 的欄位
    重複欄位 = pd.DataFrame(
        [
            ["第一列", "第一列", "第一列", "A", "E001", 100, "正常說明"],
            ["第二列", "第二列", "第二列", "B", "E002", 200, "含.點與[括號]的標題"],
            ["第三列", "第三列", "第三列", "C", "E003", 300, None],
        ],
        columns=["名稱", "名稱", "名稱", "Unnamed: 0", "員工.編號[1]", "   ", "說明"],
    )

    只有表頭 = pd.DataFrame({c: [] for c in ("編號", "名稱", "金額", "日期")}).astype(
        {"編號": "object", "名稱": "object", "金額": "float64", "日期": "object"}
    )

    空白頁 = pd.DataFrame()

    return [
        ("型態總覽", 型態總覽),
        ("訂單.明細", 名稱衝突A),
        ("訂單!明細", 名稱衝突B),
        (" 前後空白 ", 前後空白),
        ("重複欄位", 重複欄位),
        ("只有表頭", 只有表頭),
        ("空白頁(勿勾選)", 空白頁),
    ]


# ──────────────────────────────────────────────────────────────
# ③ sample_bulk.xlsx ─ 分批寫入
# ──────────────────────────────────────────────────────────────
def bulk_sheets(rows=1200):
    交易 = pd.DataFrame({
        "流水號": list(range(1, rows + 1)),
        "客戶編號": [f"C{(i % 200) + 1:03d}" for i in range(rows)],
        "交易日期": [dt.date(2024, (i % 12) + 1, (i % 27) + 1) for i in range(rows)],
        "金額": [round(50 + (i * 13.7) % 9000, 2) for i in range(rows)],
        "備註": [None if i % 4 else "自動產生測試資料" for i in range(rows)],
    })
    return [("交易明細", 交易)]


def main():
    ap = argparse.ArgumentParser(description="產生 ExcelToAccess 測試用 Excel")
    ap.add_argument("--out", default=str(BASE_DIR), help="輸出資料夾（預設：本腳本所在資料夾）")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    print("產生測試檔案：")
    write_book(out / "sample_basic.xlsx", basic_sheets())
    write_book(out / "sample_edge.xlsx", edge_sheets())
    write_book(out / "sample_bulk.xlsx", bulk_sheets())
    print("完成。")


if __name__ == "__main__":
    main()
