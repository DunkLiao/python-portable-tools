# Python 免安裝工具集

這個專案收納以 Python 製作的 Windows 桌面工具。每個工具放在自己的資料夾，並附上程式、建置設定與使用說明。

## 目前工具

| 工具 | 用途 | 說明 |
| --- | --- | --- |
| [ExcelToAccess](ExcelToAccess/) | 將 Excel 工作表匯入 Access 資料庫，可新增、附加或重新匯入資料表。 | [使用說明](ExcelToAccess/ExcelToAccess-使用說明.md) |

## 使用 ExcelToAccess

取得或建置執行檔後，在 Windows 10/11 x64 執行 `ExcelToAccess/dist/ExcelToAccess.exe`，選擇 Excel 檔與目標 Access 資料庫，再勾選工作表及寫入模式。目標電腦需安裝 **64 位元 Microsoft Access Database Engine**，提供 Access ODBC 驅動程式。

如需從原始碼重新建置，先在專案根目錄建立 Python 環境並安裝依賴，再執行工具的建置腳本：

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r ExcelToAccess\requirements.txt pyinstaller pillow
cd ExcelToAccess
.\rebuild.ps1
```

建置結果位於 `ExcelToAccess/dist/`。測試資料與操作步驟見 [測試說明](ExcelToAccess/test/README.md)；其他參考文件放在 [docs](docs/)。
