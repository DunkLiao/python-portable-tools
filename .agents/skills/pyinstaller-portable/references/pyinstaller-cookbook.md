# PyInstaller 實戰手冊（Windows）

## 1. 建置環境

```powershell
# 從專案根目錄；用與開發相同的 Python 版本
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install "pyinstaller>=6.10"
```

- **不要用 Anaconda base 建置**：會把 conda 的 DLL 與整個 site-packages 帶進去，常見 300MB+ 或 `api-ms-win-*` 缺失。
- 若 venv 是用 conda 的 Python 建的，PyInstaller 仍會標示 `Python: 3.x.x (conda)`，並在 log 出現 `conda-meta folder ... does not exist` 警告。多數情況可正常執行（建置後看體積與 selftest 結果），但若遇到缺 DLL 或體積異常，改用 python.org 的安裝檔建立 venv。
- 入口必須是 `.py`；記事本存成的 `.txt` 要先改名，PyInstaller 以副檔名判斷腳本。
- 建置機的 OS 版本要 ≤ 目標機（在 Windows 11 建置的 exe 不保證能在 Windows 10 跑）。
- 建議 Python 3.11／3.12；太新的版本有些套件還沒有 wheel，PyInstaller hook 也較少。

建置指令用 `build.ps1 -ArgsFile build.args.json`，不要把中文參數放在命令列：Windows PowerShell 5.1 會用非 UTF-8 的系統代碼頁解讀命令列引數，`-ProductName "報表工具"` 進到版本資訊就變成亂碼，而 `build.args.json` 以 UTF-8 讀取沒有這個問題。

## 2. 單檔 vs 資料夾

| | `--onefile` | `--onedir` |
|---|---|---|
| 交付 | 一個 exe | 一個資料夾（可 zip） |
| 啟動 | 每次解壓到 `%TEMP%\_MEIxxxx`，慢 1–5 秒 | 直接載入，快 |
| 防毒 | 較容易被誤判 | 較低 |
| 更新 | 換一個檔 | 換整個資料夾 |
| 適合 | 小工具、依賴少 | 大依賴、常啟動、內部部署 |

兩者都是「免安裝」。單檔不是唯一答案。

## 3. `.spec` 結構

`build.ps1` 會自動產生，正常不用手寫。要看懂這幾段：

```python
import os

# SPECPATH = the folder containing this .spec file (PyInstaller injects it).
# Using it keeps the spec valid after moving/cloning the project.
_spec_home = os.path.abspath(SPECPATH)
ROOT = _spec_home if os.path.isdir(_spec_home) else os.path.dirname(_spec_home)

a = Analysis(
    [os.path.join(ROOT, 'main.py')],            # 入口（可多個，第一個是主程式）
    pathex=[ROOT],                              # 額外 import 搜尋路徑
    datas=[(os.path.join(ROOT, 'assets'), 'assets')],  # (來源, exe 內的相對路徑)
    hiddenimports=['pkg.plugin'],               # 動態匯入、執行期才 import 的模組
    excludes=['pytest', 'tkinter'],
    ...
)
pyz = PYZ(a.pure)

exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name='App', console=False, icon=os.path.join(ROOT, 'assets\icon.ico'),
          upx=False, version=os.path.join(ROOT, 'build\version_info.txt'))

# onedir 才有：
coll = COLLECT(exe, a.binaries, a.datas, name='App', contents_directory='_internal')
```

重點：

- 路徑一律用 `os.path.join(ROOT, ...)`，**不要寫死 `D:\...`**；寫死就等於換機器要重產 spec，也就失去「spec 進版控」的意義。
- `datas` 用 tuple，不要用命令列的 `;`，spec 才跨平台。
- `upx=False` 固定關閉。
- `console=False` = GUI；CLI 工具保持 `True`。
- `icon` 指向 `.ico` 的絕對路徑最保險（用 ROOT 組出來的路徑就是絕對路徑）。
- `version` 指向版本資源檔。
- `manifest=` 可以放自訂 manifest 路徑；`uac_admin=True` 讓它要求提權。這兩者交給 `build.ps1 -Manifest / -DpiManifest / -UacAdmin` 就好。

## 4. 資源路徑與可寫路徑（最重要）

```python
import os
import sys
from pathlib import Path

APP_NAME = "BisReportTool"          # 只用 ASCII，當資料夾名

def is_frozen() -> bool:
    return getattr(sys, "frozen", False)

def app_dir() -> Path:
    """exe 所在資料夾；開發時是專案根目錄。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

def resource_path(*parts: str) -> Path:
    """唯讀資源：圖片、範本、driver。單檔版在 _MEIPASS。"""
    base = Path(getattr(sys, "_MEIPASS", app_dir()))
    return base.joinpath(*parts)

def user_data_dir() -> Path:
    """可寫資料：設定、日誌、輸出。"""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

CONFIG_FILE = user_data_dir() / "config.json"
LOG_FILE = user_data_dir() / "app.log"
```

規則：

- **讀**專案內建的檔案 → `resource_path()`。
- **寫**任何東西 → `user_data_dir()`。
- 不要 `os.getcwd()`；使用者從捷徑啟動時工作目錄可能是 `C:\Windows\System32`。
- 不要寫 exe 旁邊：可能被放在 `Program Files` 或唯讀網路磁碟。
- 不要寫 `_MEIPASS`：進程結束就刪除。

若一定要「可攜式」（資料跟著 exe 走），做成明確選項：偵測 exe 旁是否有 `portable.flag`，有才寫旁邊，失敗則退回 `LOCALAPPDATA`。

## 5. GUI 起手式（tkinter 範例）

```python
import ctypes
import os
import sys
import traceback
import tkinter as tk
from datetime import datetime

from paths import resource_path, user_data_dir   # 上一節的 helper


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)   # 1 = system aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def set_taskbar_identity() -> None:
    # 沒有這行，工作列會顯示 Python 圖示並與其他 Python 程式合併
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "yourcompany.bisreporttool.1"
        )
    except Exception:
        pass


def install_excepthook(log_path) -> None:
    def hook(exc_type, exc, tb):
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}]\n")
                f.write("".join(traceback.format_exception(exc_type, exc, tb)))
        except Exception:
            pass
        try:
            from tkinter import messagebox
            messagebox.showerror("程式錯誤", f"發生未預期的錯誤，記錄檔：\n{log_path}")
        except Exception:
            pass

    sys.excepthook = hook


if getattr(sys, "frozen", False):
    # windowed 模式沒有 stdout/stderr，print() 會炸
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()          # 有用 multiprocessing 才需要，但無害

    enable_dpi_awareness()
    set_taskbar_identity()
    install_excepthook(user_data_dir() / "error.log")

    root = tk.Tk()
    root.title("BIS 報表下載工具")
    root.iconbitmap(str(resource_path("assets", "icon.ico")))
    # 若只有 PNG：root.iconphoto(True, tk.PhotoImage(file=str(resource_path("assets", "logo.png"))))
    root.mainloop()
```

補充：

- exe 圖示（檔案總管）來自 `icon=`；**視窗左上角圖示**要自己 `iconbitmap`；**工作列**要 AppUserModelID。三件事不同。
- `mainloop()` 內發生在 callback 的例外不會進 `sys.excepthook`（tkinter 自己吃掉）。要額外覆寫 `root.report_callback_exception`：

```python
def report_callback_exception(exc_type, exc, tb):
    install_excepthook(user_data_dir() / "error.log")
    sys.excepthook(exc_type, exc, tb)

root.report_callback_exception = report_callback_exception
```

- PyQt/PySide：在 `QApplication` 建立前做 DPI 設定，並用 `sys.excepthook` 或 `qInstallMessageHandler` 記 log。

## 6. 資料檔、driver、憑證

```powershell
-AddData "assets;assets,drivers;drivers,templates;templates"
```

（`-AddData` 用逗號分隔多組，`;` 分隔來源與目的；資料夾名稱含逗號時改用 `-ArgsFile` 的陣列。）

程式內：

```python
driver_path = resource_path("drivers", "chromedriver.exe")
```

注意：

- `_MEIPASS` 內的檔案是**唯讀**；要修改就先複製到 `user_data_dir()`。
- 憑證／金鑰不要放進 exe（任何人都能解包）。敏感資料留在伺服器或使用者的憑證管理器。
- 資料檔很大（>50MB）時，單檔每次啟動都要解壓，改資料夾版。

## 7. Selenium / 瀏覽器自動化

| 情境 | 做法 |
|---|---|
| 目標機可上網 | 交給 Selenium Manager 自動抓 driver；首次啟動需網路 |
| 目標機離線 | 打包對應版本的 `chromedriver.exe`，用 `Service(executable_path=...)` |
| 目標機沒 Chrome | 無法執行；文件要寫明，或改用打包好的瀏覽器（體積很大） |

```python
from selenium import webdriver
from selenium.webdriver.chrome.service import Service

options = webdriver.ChromeOptions()
options.add_experimental_option("detach", True)

service = Service(executable_path=str(resource_path("drivers", "chromedriver.exe")))
browser = webdriver.Chrome(service=service, options=options)
```

風險：Chrome 自動更新後 driver 版本不符 → `SessionNotCreatedException: This version of ChromeDriver only supports Chrome version N`。所以：

- 優先用 Selenium Manager（有網路時）。
- 若必須內附 driver，程式要偵測版本錯誤並給明確訊息，而不是直接崩潰。
- Selenium Manager 的快取在 `%USERPROFILE%\.cache\selenium`；離線部署可預先放好。

## 8. 隱藏匯入（hiddenimports）

症狀：開發機正常，exe 執行時 `ModuleNotFoundError`。原因通常是套件用字串動態匯入、entry point、plugin 掃描。

排查順序：

1. 先寫好 `--selftest`（見 `references/smoke-test.md`），讓建置時就能重現缺模組，而不是等使用者回報。
2. 看錯誤訊息缺哪個模組，加 `-HiddenImport 模組名`（多個用逗號：`-HiddenImport "a,b"`）。
3. 套件有很多子模組 → 在 spec 用：

```python
from PyInstaller.utils.hooks import collect_submodules, collect_data_files
hiddenimports = collect_submodules("your_package")
datas = collect_data_files("your_package")
```

4. 仍找不到 → 用 `--debug=imports` 建一份除錯版，看它從哪裡找。
5. 最後才 `--collect-all package`（會把測試、文件一起包進去）。

常見需要補的：`pkg_resources`、`babel`、`charset_normalizer`、`sqlalchemy.dialects.sqlite`、`pydantic` 的 plugin。

### 最容易漏的一種：延遲匯入（lazy import）

套件在 `__getattr__` 裡才 import 子套件時，PyInstaller 的靜態分析完全看不到。Selenium 是典型：

```python
from selenium import webdriver   # 只有這行 import，PyInstaller 看得到
webdriver.ChromeOptions()        # 這行才觸發 selenium.webdriver.chrome.options
webdriver.Chrome(...)            # 這行才觸發 selenium.webdriver.chrome.webdriver
```

開發機能跑、exe 一開就 `ModuleNotFoundError: No module named 'selenium.webdriver.chrome.options'`。

處理方式：

1. 程式內新增 `--selftest` 模式，**主動呼叫** `webdriver.ChromeOptions()`。
2. 建置時加 `-SelfTest`，讓缺模組直接讓建置失敗。
3. 補 `-HiddenImport "selenium.webdriver.chrome.options,selenium.webdriver.chrome.webdriver"`。

同樣模式適用於 `pydantic` 的 schema、`sqlalchemy` 的 dialect、`tiktoken` 的編碼檔、任何 `importlib.import_module(f"pkg.{name}")`。

## 9. 體積與啟動時間

依效果排序：

1. **乾淨 venv**（最大差異，常常 500MB → 60MB）。
2. `-Exclude` 沒用到的肥套件：`numpy`、`pandas`、`matplotlib`、`scipy`、`IPython`、`pytest`、`setuptools`、`pip`、`tkinter`（CLI 時）。
3. 改資料夾版（不影響體積，但大幅改善啟動）。
4. 關 UPX（體積略增，但穩定）。
5. `optimize=1` 可移除 docstring，但可能弄壞依賴 introspection 的套件，要測。

不要在 Windows 用 `strip=True`，可能破壞 DLL。

## 10. 版本資訊與簽章

- 版本資源讓右鍵「內容 → 詳細資料」有產品名／版本，也讓防毒少一點懷疑。
- 範本：`references/version_info.txt`。
- 驗證：

```powershell
(Get-Item .\dist\App.exe).VersionInfo | Format-List FileVersion,ProductName,CompanyName
```

- **中文產品名一定要從 UTF-8 檔讀**（`build.args.json`）。PowerShell 5.1 直接把中文放在命令列，寫進版本資源就是亂碼，而且要到「內容 → 詳細資料」才發現。
- 程式碼簽章（選用）：向 CA 購買 OV/EV 憑證，用 `signtool sign /fd SHA256 /tr <timestamp-url> /td SHA256 App.exe`。沒簽章 → 首次執行會有 SmartScreen「Windows 已保護您的電腦」，這是正常現象，交付文件要寫。本技能可直接給 `-SignThumbprint <憑證 SHA1>` 讓 `build.ps1` 自動簽，並在 `BUILD_INFO.txt` 記錄 `signed: True`。

### manifest：DPI 與提權

manifest 是**比程式內設定更早生效**的宣告，能影響視窗縮放與 UAC 行為：

| 需求 | 做法 |
|---|---|
| 高 DPI 不模糊（多螢幕、縮放 150%） | `build.ps1 -DpiManifest`，產生 `dpiAware=true/pm` + `dpiAwareness=permonitorv2` |
| 需要系統管理員 | `build.ps1 -UacAdmin`（等同 spec `uac_admin=True`） |
| 自訂 manifest | `build.ps1 -Manifest assets\app.manifest` |

注意：

- PyInstaller 會**覆寫** manifest 裡的 `requestedExecutionLevel`，要提權請用 `uac_admin=True`，不要手改 XML。
- PyInstaller 內建 manifest 已經包含 `longPathAware`，不需要自己加。
- `SetProcessDpiAwareness()` 仍然可以留著當備援，但 manifest 才是可靠來源；兩者衝突時 manifest 勝出。

## 11. 防毒誤判

PyInstaller 的 bootloader 常被啟發式判定。降低機率：

- 用最新版 PyInstaller（舊版樣本已被廣泛標記）。
- 關 UPX。
- 加圖示與版本資訊。
- 優先資料夾版。
- 簽章。
- 送 Microsoft 誤判回報：<https://www.microsoft.com/en-us/wdsi/filesubmission>
- 公司內部可請 IT 加白名單（hash 或路徑）。

不要做的事：改 bootloader、加殼、混淆、隨機化——只會更糟。

## 12. 錯誤對照表

| 訊息 | 原因 | 解法 |
|---|---|---|
| `ModuleNotFoundError: No module named 'x'` | 動態匯入 | `hiddenimports` / `collect_submodules` |
| `ImportError: DLL load failed while importing x` | 缺少 VC++ runtime 或架構不符 | 安裝 VC++ Redistributable；確認 64-bit |
| `Failed to execute script 'main' due to unhandled exception` | 啟動時就出錯 | 建 console 版看 traceback |
| `_tkinter.TclError: Can't find a usable init.tcl` | tcl/tk 資料沒帶到 | 重裝 Python／確認 tkinter hook；不要在精簡版 Python 建置 |
| `OSError: [WinError 193] %1 is not a valid Win32 application` | 32/64 位元混用 | 全部用同一位元數 |
| `PermissionError: [WinError 32]` | exe 正在執行或防毒鎖檔 | 關程式、等防毒掃完、重開 shell |
| `RecursionError: maximum recursion depth exceeded` | import 太深 | spec 開頭 `import sys; sys.setrecursionlimit(5000)` |
| 執行後馬上消失、無 log | windowed 模式吞錯 | 加 `sys.excepthook` + 檔案日誌 |
| 單檔啟動超慢 | 解壓 + 防毒 | 改 onedir |
| 中文亂碼 | console 編碼／檔案編碼 | 檔案 UTF-8、輸出明確 `encoding="utf-8"` |
| 版本資訊的中文是問號 | PS 5.1 命令列非 ASCII | 參數改放 `build.args.json` + `-ArgsFile` |
| `ERROR: Hidden import 'a,b' not found` | 逗號清單被當成單一模組 | 現在 `build.ps1` 會切分；直接 `-HiddenImport "a,b"` |
| 換資料夾／換機器建置失敗 | spec 寫死本機絕對路徑 | 用新版 `build.ps1` 重產（`SPECPATH` 相對路徑） |
| `ParameterAlreadyBound` | `-HiddenImport a -HiddenImport b` | 改逗號清單 |
| 找不到資料檔 | 相對路徑 | `resource_path()` + `datas` |
| spec 語法錯誤 | 手改壞 | 重新跑 `build.ps1` 產生 |

## 13. 平台備註

- **不能交叉編譯**：Windows exe 只能在 Windows 建；macOS 只能在 macOS 建；Linux 同理。
- macOS 產出 `.app`，對外散布需要簽章 + notarization，否則 Gatekeeper 會擋。
- Linux 產出無副檔名的 ELF，glibc 版本要 ≤ 目標機（在老一點的容器建置較保險）。

## 14. 最小 CI（GitHub Actions，選用）

```yaml
name: build-exe
on: [workflow_dispatch]
jobs:
  build:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt "pyinstaller>=6.10"
      - run: python scripts/make_logo.py --text APP --out assets/logo.png
      # -SelfTest  : run the exe's --selftest and fail on a missing module
      # -StrictWarnings: fail on hidden-import warnings too
      - run: powershell -ExecutionPolicy Bypass -File scripts/build.ps1 -ArgsFile build.args.json -StrictWarnings
      - uses: actions/upload-artifact@v4
        with:
          name: App-exe
          path: |
            dist/App.exe
            dist/SHA256.txt
            dist/BUILD_INFO.txt
            dist/BUILD_HISTORY.tsv
```

重點：

- `build.args.json` 裡 `"SelfTest": true`，CI 才會真的啟動 exe 驗證。沒有桌面工作階段不能開視窗 → selftest 必須是純 console/無 GUI 路徑。
- 不要用 `-ProductName` 傳中文；`windows-latest` 的 PowerShell 5.1 一樣會亂碼。
- 圖示與 logo 建議進版控，CI 就不用每次重產。
