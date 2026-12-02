# Excel → Access 匯入工具

## 開啟與匯入

在 Windows 10/11 x64 雙擊 `ExcelToAccess.exe`。選擇 Excel 活頁簿與 Access 資料庫，勾選要匯入的工作頁，確認資料表、欄位與寫入模式後執行。`.accdb` 或 `.mdb` 不存在時，程式會嘗試建立。

目標電腦必須先安裝 **64 位元 Microsoft Access Database Engine**，提供 `Microsoft Access Driver (*.mdb, *.accdb)` ODBC 驅動。Excel 與 Access 檔案可放在任意可寫資料夾；程式不會把資料庫寫在 exe 內。

## 檔案與移除

匯入結果寫入你選擇的 Access 檔案。程式錯誤日誌位於 `%LOCALAPPDATA%\ExcelToAccess\error.log`。移除程式時刪除 `ExcelToAccess.exe`；如不需保留錯誤日誌，再刪除 `%LOCALAPPDATA%\ExcelToAccess`。Access 資料庫需由你自行保留或刪除。

## 重新建置

建置指令已存成 `rebuild.ps1`，同資料夾的 `rebuild.cmd` 可直接雙擊執行（會自動使用 `-ExecutionPolicy Bypass`）。它會使用專案根目錄的 `.venv` 與本資料夾的 `build.args.json`：

```powershell
cd ExcelToAccess
.\rebuild.ps1
```

首次建置或 `.venv` 不存在時，先在專案根目錄建立環境：

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r ExcelToAccess\requirements.txt pyinstaller pillow
```

輸出在 `ExcelToAccess\dist\ExcelToAccess.exe`，同目錄有 `SHA256.txt` 與 `BUILD_INFO.txt`。目前建置未簽章，首次執行可能出現 SmartScreen 提示。發布前仍需在未安裝 Python 的 Windows 電腦上實際測試匯入。
