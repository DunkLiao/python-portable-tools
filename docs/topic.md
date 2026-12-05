# Python 免安裝桌面工具學習主題清單

本清單整理製作 Windows 免安裝（綠色版）Python 桌面應用工具的學習進度與後續補強主題。

## 已完成指南（`docs/`）

- [x] `Python免安裝程式製作指南_PyInstaller.docx` — PyInstaller 打包基礎流程、乾淨環境、路徑改裝、圖示與驗收標準
- [x] `Selenium免安裝程式打包指南_PyInstaller.docx` — Selenium 延遲匯入、Driver 管理、隱藏黑窗、`--selftest` 與實務注意事項
- [x] `Python_GUI框架選型與PyInstaller打包指南.docx` — tkinter 以外 5 大 GUI 框架比較（CustomTkinter、ttkbootstrap、PySide6、pywebview、Flet）與打包重點
- [x] `辦公文件與資料庫套件打包指南_PyInstaller.docx` — Excel / PDF / Word / Access（`pyodbc` 32/64 位元驅動排雷）與 Office COM（`pywin32`）打包實戰、體積瘦身與 `--selftest`
- [x] `Windows桌面整合與體驗優化指南_PyInstaller.docx` — 單一實例防呆（Named Mutex）、檔案拖放（`tkinterdnd2`）、右鍵「傳送到」、系統匣常駐（`pystray`）、桌面通知（`winotify`）與高 DPI／雙螢幕細節

---

## 待補充學習主題

### 1. GUI 非同步架構：多執行緒、即時進度條與「中途取消」
- **為什麼值得學**：解決桌面自動化工具「按下開始後視窗凍結（沒有回應）」以及「使用者想中途停止卻停不掉」的痛點。
- **核心項目**：
  - `threading` + `queue.Queue` + `threading.Event`（tkinter / CustomTkinter）
  - PySide6 的 `QThread` 與 Signal / Slot 通訊機制
  - 安全更新進度條、即時顯示執行日誌，以及優雅中止背景任務

### 2. 設定檔、本機資料庫與帳密安全保存
- **為什麼值得學**：實務工具常需保存使用者偏好、執行紀錄或登入帳密，避免把密碼明碼寫進程式碼或設定檔。
- **核心項目**：
  - `config.json`：儲存使用者偏好設定（存放於 `%LOCALAPPDATA%\<AppName>`）
  - `sqlite3`：儲存結構化任務紀錄與歷史查詢
  - `keyring`：將帳密安全保存於 **Windows 認證管理員（Credential Manager）**

### 3. 正式日誌系統（`logging` 與自動輪替）
- **為什麼值得學**：交付給他人使用後，發生問題時能靠 log 快速定位，且避免日誌檔無限膨脹。
- **核心項目**：
  - `RotatingFileHandler` 自動切檔與保留份數設定
  - 同時輸出至 GUI 畫面與 `%LOCALAPPDATA%` 檔案
  - 敏感資訊（帳密、Token）遮罩過濾

### 4. Playwright 進階自動化（對比 Selenium）
- **為什麼值得學**：Playwright 執行速度快、內建自動等待，並可直接攔截網頁 API 回傳的 JSON，適合現代前端網頁自動化。
- **核心項目**：
  - Playwright vs Selenium 選型比較
  - 搭配 PyInstaller 打包時的瀏覽器核心配置與離線部署方式

### 5. 自動檢查更新與 GitHub Actions 自動打包（CI/CD）
- **為什麼值得學**：工具發給多位同事後，避免版本分散、手動重傳檔案的維運負擔。
- **核心項目**：
  - 啟動時自動比對版本號（透過內網 JSON 或 GitHub Releases）並提示更新
  - 使用 GitHub Actions 自動建置 `.exe`、執行 `--selftest` 並產出 `SHA256.txt`

### 6. 程式碼保護與進階封裝（Nuitka / Inno Setup）
- **為什麼值得學**：因應保護商業邏輯（防止 PyInstaller 反編譯）、降低防毒誤判，或製作標準安裝精靈的需求。
- **核心項目**：
  - **Nuitka**：將 Python 編譯為 C 原生機器碼，提升保護性與效能
  - **Inno Setup**：將 `--onedir` 輸出封裝成單一 Windows 安裝檔與桌面／開始功能表捷徑
