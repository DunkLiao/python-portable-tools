# 專案說明

本專案收納多個以 Python 製作的 Windows 桌面免安裝應用工具。每個工具可能有自己的程式入口、依賴套件、資源檔與建置方式；處理任務時，請先確認使用者指定的工具目錄及其說明文件，不要假設整個專案只有一個應用程式。

如果任務涉及將 Python 桌面程式打包成免安裝 Windows 執行檔，請先讀取並遵循 `.agents/skills/pyinstaller-portable/SKILL.md`。

該技能的**唯一實體來源**是 `.agents/skills/pyinstaller-portable/`；`.opencode/skills/pyinstaller-portable` 是指向它的 junction（讓 OpenCode 以專案版為準，優先於全域 `~/.config/opencode/skills`）。修改技能內容時只改 `.agents` 那份，不要把它複製成獨立目錄。
