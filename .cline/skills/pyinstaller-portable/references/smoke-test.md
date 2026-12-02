# 建置後的自我檢查（`--selftest`）

建置成功不代表能跑。這份文件的目標只有一個：**讓「使用者第一次雙擊就閃退」變成「建置時就失敗」**。

## 為什麼需要

PyInstaller 是靜態分析：它看的是 `import x` 這種字面匯入。以下情況它看不到，開發機永遠正常，打包後才炸：

| 寫法 | 為什麼打包後才爆 |
|---|---|
| `from selenium import webdriver` 之後才用 `webdriver.ChromeOptions` | selenium 以 `__getattr__` 延遲匯入子套件；`webdriver.ChromeOptions` 第一次存取時才 `import selenium.webdriver.chrome.options` |
| `importlib.import_module("pkg." + name)` | 模組名是執行期才算出來 |
| plugin／entry point 掃描（`pkg_resources.iter_entry_points`） | 名稱來自安裝 metadata |
| CLI 的 `-m` 子指令才 import 的模組 | 只有走那條路徑才載入 |
| 需要資料檔／driver 的模組（`tiktoken`、`pydantic` 的 schema） | 檔案存在才會成功 |

這些問題在 exe 上的表現是：雙擊 → 視窗閃一下 → 什麼都沒有；或 `Failed to execute script` 一行字就關掉。使用者只會回報「打不開」。

## 約定

程式支援一個不開 GUI 的模式：

```powershell
Name.exe --selftest C:\path\selftest.txt
```

規則：

1. **寫一份純文字報告到指定路徑**（沒有 GUI 也要留下證據）。
2. **成功 exit 0，失敗 exit 1**。建置腳本以 exit code 為準。
3. 報告第一行寫 `SELFTEST OK` 或 `SELFTEST FAILED`（給人看，也給 `build.ps1` 抓）。
4. 檢查只做「不需要網路、不需要登入、不開視窗」的事，必須在幾秒內結束。
5. 出報告後**立刻結束**，不要落到 `mainloop()`。

`build.ps1 -SelfTest` 會：跑 exe → 等它結束（預設 180 秒，逾時視為失敗）→ 印出報告 → 檢查 exit code 與 `SELFTEST FAILED` 字樣。

## 一定要檢查的四件事

1. **延遲匯入的模組**：主動存取會觸發 lazy import 的屬性。這是本檢查存在的主因。
2. **資源檔存在**：圖片、icon、範本、driver；順便印出路徑，之後排查「找不到檔案」很快。
3. **可寫資料夾可建立**：`%LOCALAPPDATA%\<Name>` 能建、能寫。
4. **版本／環境**：`frozen`、Python、套件版本。使用者回報問題時直接對照。

## 範例（tkinter + Selenium）

重點在 `check_lazy_imports()`：真的去「用」那些屬性，而不是只 `import selenium`。

```python
#! python3
# -*- coding: utf-8 -*-
import sys
import tempfile
import traceback
from pathlib import Path


def check_lazy_imports() -> list[str]:
    """Actively touch attributes that pull in modules lazily.

    PyInstaller cannot see these imports, so a missing hidden import only
    shows up here - which is exactly why this function exists.
    """
    failures = []
    try:
        # selenium lazy-imports selenium.webdriver.chrome.* on attribute access
        from selenium import webdriver
        webdriver.ChromeOptions()
        _ = webdriver.Chrome
    except Exception as exc:
        failures.append(f"chrome_options: {type(exc).__name__}: {exc}")
    return failures


def run_selftest() -> int:
    args = sys.argv
    if "--selftest" in args and args.index("--selftest") + 1 < len(args):
        out = Path(args[args.index("--selftest") + 1])
    else:
        out = Path(tempfile.gettempdir()) / "selftest.txt"

    lines = []
    failures = []

    failures += check_lazy_imports()

    try:
        import tkinter as tk
        tk_version = tk.TkVersion
    except Exception as exc:
        tk_version = f"FAILED ({exc})"
        failures.append("tkinter")

    icon = Path(getattr(sys, "_MEIPASS", ".")) / "assets" / "icon.ico"
    if not icon.exists():
        failures.append("icon.ico missing")

    data_dir = Path.home() / "AppData" / "Local" / "MyTool"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        probe = data_dir / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        data_dir_status = "OK"
    except Exception as exc:
        data_dir_status = f"FAILED ({exc})"
        failures.append("data dir not writable")

    lines.append("SELFTEST OK" if not failures else "SELFTEST FAILED")
    lines.append(f"frozen={getattr(sys, 'frozen', False)}")
    lines.append(f"python={sys.version.split()[0]}")
    lines.append(f"tk={tk_version}")
    lines.append(f"icon={icon} exists={icon.exists()}")
    lines.append(f"data_dir={data_dir} ({data_dir_status})")
    lines.append(f"exe={sys.executable}")
    if failures:
        lines.append("failures=" + "; ".join(failures))

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return 0 if not failures else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        try:
            sys.exit(run_selftest())
        except Exception:
            # Never die silently in a windowed build.
            log = Path(tempfile.gettempdir()) / "selftest-crash.txt"
            log.write_text(traceback.format_exc(), encoding="utf-8")
            sys.exit(2)
    # normal GUI start here
```

要點：

- `sys.argv` 有 `--selftest` 就先處理，**在建立任何 GUI 之前**。
- windowed（`console=False`）版本沒有 stdout，所以結果必須寫檔。
- `ChromeOptions()` 這種「呼叫但不用結果」的行是有意義的，加註解避免被當成死碼刪掉。
- 失敗清單放進報告，使用者貼回來就能直接定位。

## 建置腳本怎麼接

`build.args.json`：

```json
{
  "Entry": "main.py",
  "Name": "MyTool",
  "Icon": "assets/logo.png",
  "SelfTest": true,
  "SelfTestArg": "--selftest {out}",
  "SelfTestTimeoutSec": 180
}
```

或用命令列：`build.ps1 -Entry main.py -Name MyTool -SelfTest`。

成功的輸出長這樣：

```
selftest: dist\MyTool.exe --selftest "build\selftest.txt"
--- selftest output (build\selftest.txt) ---
SELFTEST OK
frozen=True
...
--- end selftest output ---
selftest: OK
```

失敗時建置直接中止，訊息會指向報告與 `build\pyinstaller.log`，並提示缺的模組該用 `-HiddenImport` 補。

## 反過來：先讓檢查失敗，再修

不確定某個模組是否被正確打包時，故意不要加 `-HiddenImport` 建置一次，看 selftest 是否抓到。抓到 = 檢查有效；沒抓到 = 這條路徑沒被觸發，檢查寫得不夠深。

這個「先失敗一次」的動作，比讀一百行 PyInstaller 警告有用。

## 常見錯誤

| 症狀 | 原因 | 解法 |
|---|---|---|
| `selftest produced no report` | exe 沒有 `--selftest`，或參數寫錯 | 確認 `SelfTestArg` 與程式解析一致 |
| 逾時 180 秒 | selftest 落到 `mainloop()`，或跳出對話框 | 寫完報告後 `sys.exit()`；GUI 訊息只在正常啟動時用 |
| 建置機通過、使用者端失敗 | selftest 沒檢查到那條路徑（網路、登入、權限） | 把「不需人為操作就能驗的部分」盡量加進去；其餘留在 qa.md 手動清單 |
| exit code 永遠 0 | 只寫報告沒回傳狀態 | `return 1` 或 `sys.exit(1)` |
| 報告是亂碼 | 用系統預設編碼寫檔 | 一律 `encoding="utf-8"` |

## CI

```yaml
      - run: powershell -ExecutionPolicy Bypass -File scripts/build.ps1 -ArgsFile build.args.json -StrictWarnings
```

`-SelfTest -StrictWarnings` 讓 CI 同時擋住「執行期缺模組」與「建置期缺匯入」。CI 上沒有桌面工作階段，selftest 不可以開視窗、不可以要求輸入。
