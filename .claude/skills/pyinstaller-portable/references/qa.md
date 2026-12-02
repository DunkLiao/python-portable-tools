# 建置後驗收（QA）

驗收的目標不是「我這台可以跑」，而是「**別人那台沒有 Python 的電腦**可以跑」。

## 0. 建置前

- [ ] 用乾淨 venv（`python -c "import sys; print(sys.prefix)"` 不是 anaconda）。
- [ ] `requirements.txt` 是最新的，且從零安裝可成功。
- [ ] 程式內沒有寫死的 `D:\...` 路徑。
- [ ] 所有資源讀取都走 `resource_path()`。
- [ ] 所有寫入都走 `user_data_dir()`（或明確的可攜模式）。
- [ ] 入口在 `if __name__ == "__main__":` 底下。
- [ ] 有 `freeze_support()`（若用 multiprocessing）。
- [ ] GUI 有全域例外處理 + 日誌。
- [ ] 有 `--selftest <outfile>` 模式，失敗會回非 0（寫法見 `smoke-test.md`）。

## 1. 建置輸出

- [ ] `dist\Name.exe`（單檔）或 `dist\Name\Name.exe`（資料夾）存在。
- [ ] 檔案大小合理，與上次相比沒有異常暴增（`BUILD_INFO.txt` / `BUILD_HISTORY.tsv` 有紀錄；成長 ≥20% 腳本會警告）。
- [ ] `SHA256.txt` 與實際檔案相符：

```powershell
Get-FileHash .\dist\Name.exe -Algorithm SHA256
```

- [ ] **建置時的自動檢查通過**：`selftest: OK`，且 `build\BUILD_INFO.txt` 的 `warnings` 為 0 或已逐一解釋。
- [ ] 建置 log 沒有未解釋的 `Hidden import ... not found`（`build\pyinstaller.log`，或 `build\pyinstaller-warnings.txt`）。
- [ ] `Name.spec` 已進版控，且**不含本機絕對路徑**（換資料夾仍可建置）：

```powershell
Select-String -Path .\Name.spec -Pattern '([A-Za-z]:\\|\\\\[^''"]+\\[^''"]+)'
```

- [ ] `build.args.json` 已進版控，重跑同一行指令即可重建。

## 2. 圖示與版本（三處 + 內容）

- [ ] 檔案總管：大圖示（256）、中圖示、小圖示（16）都正確。
- [ ] 執行中的視窗左上角圖示正確（`iconbitmap`）。
- [ ] 工作列圖示正確，且不會跟其他 Python 程式合併（AppUserModelID）。
- [ ] 右鍵 → 內容 → 詳細資料：產品名稱、版本、公司正確，**中文沒有亂碼**。

```powershell
(Get-Item .\dist\Name.exe).VersionInfo | Format-List FileVersion,ProductVersion,ProductName,CompanyName,FileDescription
```

- [ ] 產品名稱是從 `build.args.json` 來的話，用記憶體比較確認，不要只看 console 輸出（console 編碼會誤導）：

```powershell
$cfg = [System.IO.File]::ReadAllText('build.args.json', [System.Text.Encoding]::UTF8) | ConvertFrom-Json
(Get-Item .\dist\Name.exe).VersionInfo.ProductName -eq $cfg.ProductName   # 應為 True
```

## 3. 乾淨機器（必做）

至少有其中一種：

- Windows Sandbox（`WindowsSandbox.exe`，最快）。
- 一台沒裝 Python 的電腦。
- 全新使用者帳號（避免吃到使用者層級的套件／設定）。

檢查：

- [ ] 雙擊可啟動，沒有「缺少 python3x.dll」「api-ms-win-crt」。
- [ ] 在乾淨機器再跑一次自我檢查（`Name.exe --selftest %TEMP%\st.txt`），退出碼 0。這一步能在不點任何按鈕的情況下抓到缺模組。
- [ ] 沒有 console 黑窗閃現（GUI 版）。
- [ ] 首次啟動時間：小工具 < 3 秒、大工具 < 8 秒；超過要改資料夾版。
- [ ] 主要功能走一遍（登入、下載、匯出、存檔）。
- [ ] 關閉程式後，`%TEMP%` 沒有殘留大量 `_MEI` 資料夾（正常會清掉）。

## 4. 路徑與權限

- [ ] 放在 `C:\測試 資料夾\工具\`（中文＋空白）可執行。
- [ ] 放在 `D:\` 與 `C:\` 都可執行（不要依賴特定磁碟）。
- [ ] 從桌面捷徑啟動（工作目錄不同）仍正常。
- [ ] 放在唯讀資料夾（或 `Program Files`）可執行且能寫入資料。
- [ ] 使用者名稱含中文／空白時，資料夾建立正常。
- [ ] 防毒即時掃描開啟時，啟動不會被鎖住或延遲過久。

## 5. 資料與設定

- [ ] 設定檔、日誌、輸出檔落在 `%LOCALAPPDATA%\Name\`（或文件指定位置）。
- [ ] 關閉再開，設定仍在。
- [ ] 換一個 Windows 使用者，程式不會試圖讀別人的資料。
- [ ] 程式崩潰時，`error.log` 有完整 traceback。
- [ ] 移除方式：刪除 exe／資料夾 + 刪除 `%LOCALAPPDATA%\Name`，沒有殘留服務或註冊表。

## 6. 邊界情境

- [ ] 沒有網路時的行為（明確錯誤訊息，不是卡死）。
- [ ] 目標機沒有 Chrome／driver 時，訊息看得懂。
- [ ] 檔名含空白／中文／emoji 時可處理。
- [ ] 大量資料（1000 筆以上）不會凍結 UI。
- [ ] 多螢幕、125%／150% 縮放不模糊、不破版。
- [ ] 使用者按兩次啟動：不會互相覆蓋資料（單一實例鎖或明確允許）。

## 7. 安全與散布

- [ ] 執行檔沒有夾帶 `.env`、金鑰、測試帳密。
- [ ] `strings`／解包後看不到敏感字串（單檔可用 `pyinstxtractor` 自查）。
- [ ] 公司防毒／EDR 掃描通過，或已申請白名單。
- [ ] 有 SHA256 供使用者核對。
- [ ] 交付說明寫清楚：系統需求、資料位置、移除方式、SmartScreen 可能提示。
- [ ] `BUILD_INFO.txt` 已附上（含 selftest 結果、警告數、是否簽章）。

## 8. 交付清單

| 項目 | 內容 |
|---|---|
| 執行檔 | `dist/Name.exe` 或 `dist/Name.zip` |
| 雜湊 | `dist/SHA256.txt` |
| 建置資訊 | `dist/BUILD_INFO.txt`（版本、時間、Python、PyInstaller、selftest、warnings、大小、簽章） |
| 建置歷史 | `dist/BUILD_HISTORY.tsv`（每次建置一列，用來比體積） |
| 原始碼 | `Name.spec`、`build.args.json`、`assets/logo.png`、`assets/icon.ico` |
| 說明 | 一頁 README：怎麼開、資料在哪、怎麼移除、已知限制 |

## 回報格式

```
建置完成
- 檔案：dist\Name.exe（12.4 MB）
- SHA256：ABCD...
- 模式：onefile / windowed
- 自動檢查：selftest OK、warnings 0
- 驗收：乾淨機器 ✓、中文路徑 ✓、圖示三處 ✓、版本資訊 ✓（中文正確）
- 已知限制：需本機安裝 Chrome；首次啟動約 2 秒；未簽章會有 SmartScreen 提示
```

沒有做的項目要明說「未驗證」，不要預設使用者不會遇到。
