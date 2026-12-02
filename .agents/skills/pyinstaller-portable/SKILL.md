---
name: pyinstaller-portable
description: Use when packaging a Python project as a portable Windows executable with PyInstaller, creating its icon, diagnosing a packaged executable, or preparing a clean-machine release. 使用者要求打包 exe、免安裝／綠色版、PyInstaller 建置、程式圖示，或排查 exe 閃退、缺模組、版本資訊亂碼時使用。
---

# Python 免安裝執行檔（LOGO → PyInstaller → 驗收）

把「一個資料夾的 Python 程式」變成「別人拿到就能用的執行檔」。重點不是跑得起來，而是**在沒有 Python、沒有專案檔、路徑有中文與空白的機器上，雙擊仍然正常**。

## 使用時機

- 使用者要將 Python 桌面工具（tkinter／PyQt／CLI）打包成 `.exe` 給他人使用。
- 要「免安裝」「綠色版」「單一檔案」「不用裝 Python」。
- 需要程式圖示（LOGO）、檔案內容版本資訊、工作列圖示。
- 已經有 `.spec` 或建置流程，要修正體積、啟動速度、防毒誤判、找不到模組等問題。
- 建置成功但使用者端一開就閃退、缺模組，或版本資訊中文變亂碼。
- 既有執行檔要改版重建。

**不適用**：需要安裝服務、寫註冊表、驅動程式 → 用安裝包（Inno Setup／MSIX）；需要跨平台同一顆執行檔 → PyInstaller 不支援交叉編譯，各平台各自建置；Web 服務 → 用 Docker。

## 交付定義（Definition of Done）

- [ ] `dist/` 下有可直接執行的 `.exe`（單檔）或 `Name/Name.exe`（資料夾版）。
- [ ] **建置流程內的自我檢查通過**（`build.ps1 -SelfTest`）：exe 自己回報 `OK` 且 exit code 0。這是唯一能擋住「客戶端一開就缺模組」的關卡。
- [ ] 執行檔有自訂圖示：檔案總管、視窗左上角、工作列三處都正確。
- [ ] 右鍵 → 內容 → 詳細資料，有產品名稱與版本，且**中文沒有亂碼**。
- [ ] 在**沒有 Python** 的機器（或 Windows Sandbox）雙擊可執行。
- [ ] 專案路徑含中文、空白、磁碟機不同時仍可執行。
- [ ] 程式產出的檔案寫到可寫位置，不會因為安裝在唯讀路徑而失敗。
- [ ] 沒有黑色 console 視窗閃現（GUI 程式）。
- [ ] 崩潰時留下日誌或看得懂的錯誤，不是靜默消失。
- [ ] `Name.spec`、`assets/logo.png`、`assets/icon.ico` 已留在專案中，**換機器／換資料夾不用重跑就能建置**（spec 內路徑相對 spec 自身）。
- [ ] 建置命令可由 `build.args.json` 重現（中文產品名不經命令列）。
- [ ] 交付 `dist/Name.exe` + `SHA256.txt` + 一頁使用說明（怎麼開、資料放哪、怎麼移除）。

## 硬規則

1. **一定要在乾淨 venv 建置**，不要用 Anaconda base 或系統 Python。Anaconda 會把整套 conda DLL 包進去，體積暴增且容易缺檔。
2. **用 `.spec` 建置，但不手打 CLI 長參數**。`build.ps1` 產生 spec（路徑用 `SPECPATH` 解析，可跨機器重用），指令參數放 `build.args.json`。
3. **不要開 UPX**（`upx=False`）。壓縮後更容易被防毒誤判，也可能弄壞 DLL。
4. **不要寫入 `sys._MEIPASS` 或 exe 旁邊**。單檔版的 `_MEIPASS` 是暫存資料夾，關閉即刪；exe 可能放在唯讀位置。設定與輸出檔一律寫 `%LOCALAPPDATA%\Name`。
5. **GUI 程式用 `console=False`**，但必須自己接住例外（windowed 模式看不到 traceback）。
6. **`multiprocessing` 專案在 `__main__` 第一行呼叫 `freeze_support()`**，否則會無限開分身。
7. **圖示一律用多尺寸 `.ico`**（至少 16/32/48/256），不要只丟一張 PNG 給 PyInstaller。
8. **建置完一定要在乾淨環境測**，不要只在開發機「看起來可以」。
9. 交付檔名用 ASCII（`BisReportTool.exe`），中文名放在版本資訊的產品名稱裡。
10. 不要為了解決一個 `ModuleNotFoundError` 就 `--collect-all` 全部套件；先確認是哪個動態匯入。
11. **程式要有 `--selftest <outfile>`，建置要跑 `-SelfTest`**。GUI 程式尤其重要：驗證延遲匯入、資源檔、必要設定，失敗回非 0。做法見 `references/smoke-test.md`。
12. **中文或長參數不要放命令列**（PowerShell 5.1 會亂碼），寫進 `build.args.json` 用 `-ArgsFile` 讀。
13. **不要手改 `build.ps1` 產生的 `.spec`**。要改行為就改參數；腳本發現 spec 被改動會停下來，而不是默默覆蓋。

## 工作流程

### 0. 先盤點（最多 5 個問題）

1. 入口檔是哪一個？GUI 還是 CLI？
2. 目標機器：Windows 10/11？x64？有沒有網路？
3. 有沒有需要一起帶的資料（圖片、範本、driver、憑證）？
4. 要「單一 exe」還是「一個資料夾」？（見下方決策表）
5. LOGO 有現成的嗎？沒有的話偏好什麼風格／主色？

同時檢查：`requirements.txt` 是否存在、Python 版本、有沒有寫死絕對路徑、有沒有讀取專案相對路徑的檔案、有沒有用延遲匯入的套件（Selenium／pydantic 這類 → 需要 `--selftest`）。

入口檔若沒有 `.py` 副檔名（例如用記事本存成 `xxx.txt`），先另存或改名為 `.py`；PyInstaller 以副檔名判斷是否為 Python 腳本。

### 1. 建 LOGO（1024×1024 PNG）

依序選一種：

1. **環境有 `generate_image`** → 用它產 1024×1024 PNG（提示詞見 `references/icon-design.md`）。
2. **需要可重現／離線** → 用內建產生器：

```powershell
python scripts/make_logo.py --text BIS --shape rounded --from "#0F2E5C" --to "#1D6FE0" --out assets/logo.png
```

3. 使用者已有 LOGO → 直接進下一步，但仍要檢查 16px 可辨識度。

LOGO 驗收：縮到 16px 還看得出形狀、去掉顏色只剩黑白仍是同一個輪廓、沒有細線與小字、四周留白一致。不合就重做，不要硬轉。

### 2. PNG → 多尺寸 ICO

```powershell
python scripts/make_icon.py -i assets/logo.png -o assets/icon.ico
```

預設輸出 16/24/32/48/64/128/256 七層並自動置中留邊。腳本會重新開啟 ICO 驗證尺寸，失敗會直接報錯。

### 3. 程式碼最小改裝（打包前）

只改必要的地方，不要趁機重構：

- 資源路徑：用 `resource_path()` 處理 `_MEIPASS`。
- 可寫路徑：設定／日誌／輸出 → `%LOCALAPPDATA%\<Name>`。
- GUI 起手式：DPI aware、工作列 AppUserModelID、視窗 icon、全域例外 hook。
- `if __name__ == "__main__":` 內第一行 `freeze_support()`（有用到 multiprocessing 才需要）。
- 移除對「目前工作目錄」的依賴，改用 exe 所在位置或資源路徑。
- **加 `--selftest <outfile>` 模式**：不開視窗，檢查延遲匯入的模組、資源檔、關鍵設定，寫出結果並用 exit code 表示成敗。這是建置流程唯一能自動驗證 exe 的地方。

完整片段見 `references/pyinstaller-cookbook.md` 的「程式碼最小改裝」，自我檢查的寫法見 `references/smoke-test.md`。

### 4. 建置

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build.ps1 -ArgsFile build.args.json
```

`build.args.json`（UTF-8，建議進版控）放中文與長參數，避免 PowerShell 5.1 把中文參數變成亂碼：

```json
{
  "Entry": "main.py",
  "Name": "BisReportTool",
  "Icon": "assets/logo.png",
  "Version": "1.0.0",
  "Company": "Your Company",
  "ProductName": "BIS 報表下載工具",
  "AddData": ["assets;assets"],
  "HiddenImport": ["pkg.dynamic_module"],
  "SelfTest": true
}
```

也可以全部放命令列（同一份參數，適合 CI）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build.ps1 `
  -Entry main.py -Name BisReportTool -Icon assets/logo.png `
  -Version 1.0.0 -ProductName "BisReportTool" `
  -AddData "assets;assets" `
  -HiddenImport "pkg.a,pkg.b" `
  -SelfTest
```

腳本會：挑 Python → 檢查 PyInstaller → PNG 轉 ICO（缺 Pillow 會自動裝）→ 產生 `Name.spec` 與版本資訊 → `--clean` 建置（log 存到 `build\pyinstaller.log`）→ 掃描缺模組警告 → 選擇性簽章 → 跑 `-SelfTest` → 檢查輸出 → 寫 `SHA256.txt`、`BUILD_INFO.txt`、`BUILD_HISTORY.tsv`。

常用開關：

| 參數 | 用途 |
|---|---|
| `-ArgsFile build.args.json` | 從 UTF-8 JSON 讀參數（中文／長參數必用） |
| `-SelfTest` | 建置後跑 exe 的 `--selftest`，失敗就讓建置失敗 |
| `-SelfTestArg "--selftest {out}"` | 自訂自我檢查參數，`{out}` 會被換成輸出路徑 |
| `-OneDir` | 資料夾版（`dist\Name\`），啟動快、防毒誤判少 |
| `-Console` | 保留 console（CLI 工具、除錯用） |
| `-AddData "assets;assets,drivers;drivers"` | 帶入資料檔（逗號分隔多組） |
| `-HiddenImport "a,b"` | 補動態匯入的模組，逗號分隔 |
| `-Exclude "pytest,pandas"` | 排除用不到的肥套件，逗號分隔 |
| `-StrictWarnings` | 有缺模組警告就讓建置失敗（CI 建議開） |
| `-DpiManifest` | 用 manifest 宣告 per-monitor DPI（比程式內設定可靠） |
| `-UacAdmin` | 需要系統管理員權限的程式 |
| `-SignThumbprint <sha1>` | 建置後用 signtool 簽章（有 Windows SDK 才有） |
| `-ForceSpec` | 覆寫既有且內容不同的 spec（舊檔存到 `build\Name.spec.old`） |
| `-NoBuild` | 只產生 spec／manifest／版本資訊，不建置（先看會產生什麼） |
| `-BootstrapVenv` | 沒有 venv 時自動建立並安裝 requirements |
| `-Python .venv\Scripts\python.exe` | 指定解譯器 |

`-HiddenImport`、`-Exclude` 用逗號分隔；**不要寫成 `-HiddenImport a -HiddenImport b`**，PowerShell 會報 `ParameterAlreadyBound`。

### 5. 驗收（不能跳過）

照 `references/qa.md` 跑最小矩陣，至少完成：

0. **建置時的自動檢查通過**：`build.ps1 -SelfTest` 回報 `selftest: OK`，且 `build\pyinstaller.log` 沒有未解釋的缺模組警告。這一項沒過就不要往下測。
1. 開發機執行 → 功能正常。
2. **Windows Sandbox / 另一台沒 Python 的機器** → 雙擊可開。
3. 放到 `C:\測試 資料夾\` → 中文＋空白路徑可開。
4. 圖示三處正確、內容版本正確（中文沒亂碼）。
5. 產出檔案落在預期位置，重開程式仍讀得到。
6. 第一次啟動時間可接受（單檔大程式 2–5 秒屬正常，>10 秒要處理）。

### 6. 交付

回報固定四段：

1. 檔案路徑、檔案大小、SHA256，以及建置時 selftest／警告數（`BUILD_INFO.txt` 有）。
2. 怎麼執行（雙擊即可／需要同資料夾的哪些檔案）。
3. 資料與設定放在哪、怎麼完整移除（刪資料夾即可）。
4. 已知限制（例如需要本機已安裝 Chrome、需要網路、SmartScreen 提示）。

## 單檔 vs 資料夾版

| 條件 | 建議 |
|---|---|
| 小工具、依賴少（tkinter、requests、openpyxl） | **單檔 `--onefile`**，最好發 |
| 含 pandas / numpy / PyQt / 大型模型 | **資料夾版 `--onedir`**，啟動快、體積可控 |
| 常被防毒攔截 | 資料夾版 + 程式簽章 |
| 需要背景更新、外掛模組 | 資料夾版 |
| 使用者只會「下載一個檔案」 | 單檔，但先在乾淨機器測啟動時間 |

單檔每次啟動都會解壓到 `%TEMP%\_MEIxxxxx`，大程式會慢且會被防毒重掃。資料夾版打包成 zip 一樣是免安裝。

## 常見錯誤 → 解法

| 症狀 | 原因 | 解法 |
|---|---|---|
| `ModuleNotFoundError` 只有 exe 會發生 | 動態匯入／plugin 掃描 | 加 `hiddenimports`，或 `collect_submodules('pkg')` |
| 缺的模組是「屬性」才載入的（`webdriver.ChromeOptions`、`pkg.sub.api`） | 套件用延遲匯入，靜態分析看不到 | 先寫 `--selftest` 主動觸發它，再補 `-HiddenImport`（見 `references/smoke-test.md`） |
| 找不到圖片／範本／憑證 | 用相對路徑讀檔 | `resource_path()` + `datas` |
| 單檔執行後設定消失 | 寫進 `_MEIPASS` | 改寫 `%LOCALAPPDATA%` |
| 雙擊閃退、無訊息 | GUI 模式吞掉 traceback | 全域 `excepthook` 寫 log + messagebox |
| 程式一直開分身 | 沒 `freeze_support()` | `__main__` 第一行呼叫 |
| 防毒說木馬 | PyInstaller bootloader + UPX + 未簽章 | 關 UPX、用最新版、簽章、送 Microsoft 誤判回報 |
| exe 超大（>200MB） | 用 Anaconda 建置／沒排除套件 | 建乾淨 venv、`excludes`、`--strip` 不建議在 Windows |
| 啟動要 15 秒 | 單檔 + 大依賴 + 防毒掃描 | 改資料夾版 |
| 工作列圖示是 Python 預設 | 沒設 AppUserModelID／視窗 icon | 見 cookbook 的 GUI 起手式 |
| 高 DPI 畫面模糊 | 沒宣告 DPI aware | `-DpiManifest`，或 `SetProcessDpiAwareness(1)` |
| 中文路徑下失敗 | 程式內用 `os.getcwd()` 或 locale 解碼 | 全部改用 `pathlib` + 絕對路徑 |
| 版本資訊的產品名稱是亂碼 | PowerShell 5.1 命令列非 ASCII 參數 | 改放 `build.args.json` + `-ArgsFile` |
| `ParameterAlreadyBound` | `-HiddenImport a -HiddenImport b`（PowerShell 不支援重複） | 改成 `-HiddenImport "a,b"` |
| 換電腦建置時 spec 找不到檔案 | 產生的 spec 內含本機絕對路徑 | 用本技能新版 `build.ps1`（`SPECPATH` 相對路徑）重新產生 |
| `ERROR: Hidden import 'a,b' not found` | 逗號清單被當成一個模組名 | 用 `-HiddenImport "a,b"` 交給腳本切分（新版已處理） |

## 反模式

- 直接在 Anaconda base 按 `pyinstaller main.py`，然後驚訝 exe 有 800MB。
- **建置成功就交付，沒有 `--selftest`**：缺一個延遲匯入的模組，使用者第一次雙擊就閃退。
- 只在開發機測試，交付後使用者第一台就缺 DLL。
- 把 `logo.png` 硬塞給 `--icon` 卻沒測 16px，工作列變成模糊方塊。
- 為了一個缺模組就 `--collect-all`，結果把測試套件、Jupyter 全包進去。
- 手改 `build.ps1` 產生的 `.spec`，下次重建被覆蓋或整份失效。
- 在命令列直接貼中文 `-ProductName`，交付後版本資訊是一串問號。
- 把使用者資料存在 exe 旁，換一台電腦或放到 `Program Files` 就權限錯誤。
- 交付只給 exe，不說資料在哪、怎麼移除。

## 參考檔

| 檔案 | 內容 |
|---|---|
| `scripts/make_logo.py` | 離線產生平面風格 LOGO（漸層底 + 字母），可重現 |
| `scripts/make_icon.py` | PNG/JPG → 多尺寸 ICO，自動裁切、置中、留邊、驗證 |
| `scripts/build.ps1` | 一鍵建置：args 檔、venv、spec（可攜）、建置、警告掃描、簽章、selftest、雜湊 |
| `references/smoke-test.md` | `--selftest` 寫法、延遲匯入陷阱、CI 用法 |
| `references/icon-design.md` | LOGO 設計原則、AI 生圖提示詞、16px 檢查、輸出規格 |
| `references/pyinstaller-cookbook.md` | spec 範本、資源路徑、GUI 起手式、Selenium、體積與防毒 |
| `references/version_info.txt` | Windows 檔案版本資訊範本 |
| `references/qa.md` | 建置後驗收矩陣、乾淨機器測試、交付檢查表 |

先跑 `scripts/build.ps1`，不要手打 PyInstaller 參數；要調參數就改 `build.args.json`，不要改產生的 `.spec`。
