# LOGO / ICON 設計規範

執行檔的圖示會在三個地方出現，而且尺寸差異極大：

| 位置 | 實際尺寸 | 重點 |
|---|---|---|
| 檔案總管小圖示 | 16×16 | 只看得出輪廓與主色 |
| 工作列 / 標題列 | 24–32 | 形狀可辨識 |
| 檔案內容 / 大圖示 | 256 | 可放細節，但不要靠細節 |

**設計目標：16px 時仍然認得出是誰。** 其他都是次要。

## 設計原則

1. **一個主體**。不要「報表 + 齒輪 + 地球 + 箭頭」；選一個隱喻。
2. **粗、實心、幾何**。線寬 ≥ 邊長的 8%；細線在 16px 會消失。
3. **2 色以內**（底 + 主體），最多加一個強調色。
4. **不要依賴文字**。字母可以（1–3 個），但整串標題在 16px 只會變灰塊。
5. **滿版但不貼邊**。背景形狀留 4–8% 邊距，Windows 11 圖示格線才不會擠。
6. **深淺底都要測**。透明背景的圖示在深色工作列上不能消失。
7. **不用陰影、光暈、擬真材質**。縮小後只會變髒。
8. 主色建議與產品 UI 同一個色系；避免微軟/Google/Adobe 商標色組合。

## 選項 A：用 `generate_image` 產圖

提示詞模板（英文比中文穩）：

```
Flat vector app icon, single bold geometric symbol of <主體>,
<主色> on <底色>, thick solid shapes, generous padding,
centered composition, no text, no letters, no gradient mesh,
no shadow, no 3D, no photorealism, crisp edges,
square 1:1, plain background, high contrast, minimal
```

負面詞（若工具支援）：`text, words, letters, watermark, photo, 3D render, bevel, drop shadow, busy details, multiple objects, thin lines`

產完後：

1. 檢查是否為正方形、無多餘文字。
2. 用 `make_icon.py` 轉 ICO，打開 16px 預覽。
3. 糊掉就**重產**（改「simpler / bolder / fewer details」），不要用銳化硬救。

AI 生圖常見缺陷：假文字、不對稱、邊緣毛邊、背景雜訊。一律在轉 ICO 前修掉或重產。

## 選項 B：用 `scripts/make_logo.py`（可重現）

```powershell
# 字母 mark（推薦，最不易失敗）
python scripts/make_logo.py --text BIS --shape rounded --from "#0F2E5C" --to "#1D6FE0" --out assets/logo.png

# 圓形
python scripts/make_logo.py --text 報 --shape circle --from "#7A1F1F" --to "#C0392B" --out assets/logo.png

# 只有字形、透明底（適合已有品牌底色的情況）
python scripts/make_logo.py --text BIS --shape none --out assets/logo-mark.png
```

參數：

| 參數 | 說明 |
|---|---|
| `--text` | 1–3 個字元，自動縮放至安全區 |
| `--shape` | `rounded` / `circle` / `hexagon` / `none` |
| `--from` / `--to` | 漸層上／下色 |
| `--glyph` | 字色，預設白 |
| `--radius` | 圓角比例（rounded 用），預設 0.22 |
| `--gloss` | 加一點上方高光（預設關） |
| `--size` | 母檔尺寸，預設 1024，不可小於 256 |

同一組參數永遠產出同一張圖，適合放進版控與 CI。

## 輸出規格

| 檔案 | 規格 | 用途 |
|---|---|---|
| `assets/logo.png` | 1024×1024 RGBA | 母檔、README、關於視窗 |
| `assets/icon.ico` | 16/24/32/48/64/128/256 | exe、視窗、工作列 |
| `assets/icons/*.png` | 各尺寸 | 文件、網站、安裝包 |

```powershell
python scripts/make_icon.py -i assets/logo.png -o assets/icon.ico --pngset assets/icons
```

規則：

- ICO **一定要有 256 層**，否則檔案總管大圖示會模糊。
- 不要只給一張 1024 PNG 讓 PyInstaller 自己轉；不同版本行為不一致。
- 透明背景可以保留；Windows 圖示支援 alpha。
- 若圖示要放在深色標題列，主體不要用深灰。

## 16px 檢查（交付前必做）

把 `assets/icons/logo-16.png` 打開，或用 `make_icon.py --pngset` 產出後：

- [ ] 看得出主要形狀（不是一顆模糊的點）。
- [ ] 字母仍可辨識（若設計含字母）。
- [ ] 與其他常見 App 圖示並排時，不會融入背景。
- [ ] 在白色與深色背景上都可見。
- [ ] 沒有出現壓縮造成的雜點或光暈。

不合格的處理順序：加大主體 → 減少元素 → 加粗線條 → 換單色 → 重做。不要用「加邊框」掩蓋。

## 常見錯誤

| 錯誤 | 後果 | 修正 |
|---|---|---|
| 用產品截圖當圖示 | 16px 一團糊 | 改成抽象幾何 mark |
| 用細字型寫入全名 | 小尺寸變灰線 | 只留 1–3 字母或改圖形 |
| 漸層太多層 | 縮小後出現色帶 | 2 色漸層或平塗 |
| 主體貼邊 | 工作列被裁切 | 留 4–8% 安全邊 |
| 只用 32px 來源 | 256 圖示放大模糊 | 母檔至少 1024 |
| 白底白圖 | 深色模式消失 | 加深色底或加描邊 |
