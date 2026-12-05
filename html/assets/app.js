/* ============================================================
   Python 免安裝工具 戰記 — 共用互動
   目錄、scrollspy、搜尋、複製、勾選、主題、閱讀進度
   全離線，不依賴任何外部服務。
   ============================================================ */
(function () {
  'use strict';

  var $ = function (selector, root) {
    return (root || document).querySelector(selector);
  };
  var $$ = function (selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  };

  var store = {
    get: function (key, fallback) {
      try {
        var raw = localStorage.getItem(key);
        return raw === null ? fallback : JSON.parse(raw);
      } catch (error) {
        return fallback;
      }
    },
    set: function (key, value) {
      try {
        localStorage.setItem(key, JSON.stringify(value));
      } catch (error) {
        /* file:// 或隱私模式下忽略 */
      }
    }
  };

  var body = document.body;
  var page = body.getAttribute('data-page') || 'index';

  /* ---------- 主題：和紙 / 夜襲 ---------- */
  var themeButton = $('#themeToggle');
  var themeLabel = $('[data-theme-label]');

  function syncThemeButton() {
    var night = document.documentElement.getAttribute('data-theme') === 'night';
    if (themeLabel) {
      themeLabel.textContent = night ? '和紙' : '夜襲';
    }
    if (themeButton) {
      themeButton.setAttribute('aria-label', night ? '切換為和紙亮色主題' : '切換為夜襲深色主題');
      themeButton.setAttribute('title', night ? '切換為和紙亮色主題' : '切換為夜襲深色主題');
      themeButton.setAttribute('aria-pressed', night ? 'true' : 'false');
    }
  }

  syncThemeButton();

  if (themeButton) {
    themeButton.addEventListener('click', function () {
      var night = document.documentElement.getAttribute('data-theme') === 'night';
      if (night) {
        document.documentElement.removeAttribute('data-theme');
      } else {
        document.documentElement.setAttribute('data-theme', 'night');
      }
      store.set('sengoku-theme', night ? 'paper' : 'night');
      syncThemeButton();
    });
  }

  /* ---------- 目前卷別 ---------- */
  $$('.volume-nav a').forEach(function (link) {
    if (link.getAttribute('data-page') === page) {
      link.setAttribute('aria-current', 'page');
    }
  });

  /* ---------- 行動版選單 ---------- */
  var menuButton = $('#menuButton');

  function closeNav() {
    body.classList.remove('nav-open');
    if (menuButton) {
      menuButton.setAttribute('aria-expanded', 'false');
    }
  }

  if (menuButton) {
    menuButton.addEventListener('click', function () {
      var open = body.classList.toggle('nav-open');
      menuButton.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  $$('.page-sidebar a, .search-result').forEach(function (link) {
    link.addEventListener('click', closeNav);
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      closeNav();
    }
  });

  /* ---------- 目錄自動生成 ---------- */
  var toc = $('#toc');
  var headings = $$('.content h2, .content h3[id]').filter(function (heading) {
    if (!heading.id) {
      var section = heading.closest('section[id]');
      if (section) {
        heading.id = section.id;
      }
    }
    return Boolean(heading.id);
  });

  if (toc && headings.length) {
    headings.forEach(function (heading) {
      var link = document.createElement('a');
      link.href = '#' + heading.id;
      link.textContent = heading.textContent.replace(/\s+/g, ' ').trim();
      if (heading.tagName === 'H3') {
        link.className = 'toc-sub';
      }
      toc.appendChild(link);
    });
  }

  /* ---------- Scrollspy ---------- */
  var tocLinks = $$('#toc a');
  var ticking = false;

  function updateScrollState() {
    ticking = false;

    var scrollTop = window.pageYOffset || document.documentElement.scrollTop;
    var docHeight = document.documentElement.scrollHeight - window.innerHeight;
    var progress = docHeight > 0 ? Math.min(100, Math.max(0, (scrollTop / docHeight) * 100)) : 0;
    var progressBar = $('#readingProgress');
    if (progressBar) {
      progressBar.style.width = progress + '%';
    }

    var activeId = '';
    for (var i = 0; i < headings.length; i += 1) {
      var top = headings[i].getBoundingClientRect().top;
      if (top <= 140) {
        activeId = headings[i].id;
      } else {
        break;
      }
    }

    tocLinks.forEach(function (link) {
      var isActive = link.getAttribute('href') === '#' + activeId;
      link.classList.toggle('is-active', isActive);
      if (isActive) {
        link.setAttribute('aria-current', 'location');
      } else {
        link.removeAttribute('aria-current');
      }
    });

    var toTop = $('#toTop');
    if (toTop) {
      toTop.classList.toggle('is-visible', scrollTop > 640);
    }
  }

  function requestUpdate() {
    if (!ticking) {
      ticking = true;
      window.requestAnimationFrame(updateScrollState);
    }
  }

  window.addEventListener('scroll', requestUpdate, { passive: true });
  window.addEventListener('resize', requestUpdate);
  updateScrollState();

  var toTop = $('#toTop');
  if (toTop) {
    toTop.addEventListener('click', function () {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  /* ---------- 程式碼複製 ---------- */
  $$('.code-card').forEach(function (card) {
    var bar = $('.code-card__bar', card);
    var code = $('pre code', card);
    if (!bar || !code) {
      return;
    }
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'copy-btn';
    button.textContent = '複製';
    bar.appendChild(button);

    button.addEventListener('click', function () {
      var text = code.innerText;
      var done = function () {
        button.textContent = '已複製';
        button.classList.add('is-copied');
        window.setTimeout(function () {
          button.textContent = '複製';
          button.classList.remove('is-copied');
        }, 1500);
      };

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {
          fallbackCopy(text);
          done();
        });
      } else {
        fallbackCopy(text);
        done();
      }
    });
  });

  function fallbackCopy(text) {
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.left = '-9999px';
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand('copy');
    } catch (error) {
      /* 忽略 */
    }
    document.body.removeChild(area);
  }

  /* ---------- 檢查清單（localStorage） ---------- */
  var checks = store.get('sengoku-checks', {});
  if (!checks || typeof checks !== 'object') {
    checks = {};
  }

  $$('input[type="checkbox"][data-check]').forEach(function (input) {
    var key = page + ':' + input.getAttribute('data-check');
    input.checked = checks[key] === true;
    input.addEventListener('change', function () {
      if (input.checked) {
        checks[key] = true;
      } else {
        delete checks[key];
      }
      store.set('sengoku-checks', checks);
    });
  });

  $$('[data-reset-checks]').forEach(function (button) {
    button.addEventListener('click', function () {
      var scope = button.closest('.checklist') || document;
      $$('input[type="checkbox"][data-check]', scope).forEach(function (input) {
        input.checked = false;
        delete checks[page + ':' + input.getAttribute('data-check')];
      });
      store.set('sengoku-checks', checks);
    });
  });

  /* ---------- 全站搜尋索引 ---------- */
  var searchIndex = [
    { page: 'index.html', anchor: 'route', group: '首頁', title: '學習路線', desc: '從備戰到檢分的六個階段', keywords: '學習 路線 階段 新手 順序' },
    { page: 'index.html', anchor: 'volumes', group: '首頁', title: '五卷入口', desc: '打包、GUI、Selenium、辦公、桌面整合', keywords: '目錄 章節 入口' },
    { page: 'index.html', anchor: 'audience', group: '首頁', title: '適合對象', desc: '這份手冊寫給誰、不寫給誰', keywords: '對象 前提 需求' },
    { page: 'index.html', anchor: 'quickstart', group: '首頁', title: '快速開始', desc: '三個步驟開始第一個免安裝工具', keywords: '快速 開始 三分鐘' },

    { page: 'basics.html', anchor: 'scope', group: '卷一 基礎', title: '打包前盤點', desc: '入口、目標環境、資源、模式與依賴', keywords: '盤點 事前 入口 資源 requirements' },
    { page: 'basics.html', anchor: 'venv', group: '卷一 基礎', title: '乾淨虛擬環境', desc: '避開 Anaconda base 與全域 Python', keywords: 'venv 虛擬環境 anaconda pip python' },
    { page: 'basics.html', anchor: 'mode', group: '卷一 基礎', title: 'onefile 與 onedir', desc: '單檔版與資料夾版差異、體積與啟動速度', keywords: 'onefile onedir 單檔 資料夾 啟動 速度 防毒' },
    { page: 'basics.html', anchor: 'paths', group: '卷一 基礎', title: '路徑改裝', desc: 'resource_path 與 user_data_dir 標準寫法', keywords: 'resource_path user_data_dir _MEIPASS LOCALAPPDATA 路徑' },
    { page: 'basics.html', anchor: 'selftest', group: '卷一 基礎', title: '自我檢查 --selftest', desc: '在交付前攔截缺模組與不可寫路徑', keywords: 'selftest 自我檢查 延遲匯入 缺模組' },
    { page: 'basics.html', anchor: 'icon', group: '卷一 基礎', title: '圖示三處設定', desc: '多尺寸 ICO 與工作列 AppUserModelID', keywords: 'icon ico 圖示 工作列 檔案總管 dpi' },
    { page: 'basics.html', anchor: 'build', group: '卷一 基礎', title: '建置設定', desc: 'build.args.json、build.ps1 與 PyInstaller CLI', keywords: 'build.args.json build.ps1 pyinstaller spec 建置' },
    { page: 'basics.html', anchor: 'rules', group: '卷一 基礎', title: '九條黃金原則', desc: '乾淨環境、關閉 UPX、例外捕捉、ASCII 檔名', keywords: '原則 upx 例外 ascii 簽章 驗收' },
    { page: 'basics.html', anchor: 'acceptance', group: '卷一 基礎', title: '驗收矩陣', desc: '七項交付前檢查標準', keywords: '驗收 測試 清單 沙箱' },
    { page: 'basics.html', anchor: 'troubleshoot', group: '卷一 基礎', title: '錯誤速查', desc: 'ModuleNotFoundError、閃退、體積過大', keywords: '錯誤 排解 閃退 modulenotfound 體積' },

    { page: 'gui.html', anchor: 'how-to-choose', group: '卷二 選將', title: '選型心法', desc: '先問五個問題再挑框架', keywords: 'gui 框架 選型 tkinter 問題' },
    { page: 'gui.html', anchor: 'compare', group: '卷二 選將', title: '六框架比較表', desc: '外觀、體積、授權與封裝模式', keywords: 'customtkinter ttkbootstrap pyside6 pywebview flet 比較 體積 授權' },
    { page: 'gui.html', anchor: 'customtkinter', group: '卷二 選將', title: 'CustomTkinter', desc: '輕量現代化，小工具首選', keywords: 'customtkinter ctk 深色 主題 collect-data' },
    { page: 'gui.html', anchor: 'ttkbootstrap', group: '卷二 選將', title: 'ttkbootstrap', desc: '現有 tkinter 專案無痛換膚', keywords: 'ttkbootstrap bootstrap 主題 flatly darkly' },
    { page: 'gui.html', anchor: 'pyside6', group: '卷二 選將', title: 'PySide6（Qt6）', desc: '中大型商用工具、QThread 與大表格', keywords: 'pyside6 qt6 pyqt lgpl qthread 表格' },
    { page: 'gui.html', anchor: 'pywebview', group: '卷二 選將', title: 'pywebview', desc: '用 HTML/CSS/JS 寫桌面介面', keywords: 'pywebview webview2 html css javascript js_api' },
    { page: 'gui.html', anchor: 'flet', group: '卷二 選將', title: 'Flet', desc: '純 Python 打造 Flutter 風格介面', keywords: 'flet flutter material 動畫' },
    { page: 'gui.html', anchor: 'decision', group: '卷二 選將', title: '情境決策表', desc: '依需求直接對照首選框架', keywords: '決策 情境 選擇 建議' },
    { page: 'gui.html', anchor: 'common', group: '卷二 選將', title: '通用打包原則', desc: '非同步、例外、圖示、DPI、乾淨環境', keywords: '通用 原則 執行緒 dpi 例外' },

    { page: 'selenium.html', anchor: 'traps', group: '卷三 出兵', title: 'Selenium 四大雷', desc: '延遲匯入、Driver 版本、黑窗、離線', keywords: 'selenium 地雷 延遲匯入 driver 黑窗' },
    { page: 'selenium.html', anchor: 'driver', group: '卷三 出兵', title: 'Driver 策略', desc: '線上 Selenium Manager、離線內附、Edge', keywords: 'chromedriver selenium manager 離線 edge 快取' },
    { page: 'selenium.html', anchor: 'lazy-import', group: '卷三 出兵', title: '延遲匯入與 HiddenImport', desc: '補齊 chrome options、webdriver、service', keywords: 'hiddenimport lazy import chrome.options webdriver service' },
    { page: 'selenium.html', anchor: 'factory', group: '卷三 出兵', title: '啟動模組', desc: 'browser_factory.py 隱藏黑窗與下載路徑', keywords: 'browser_factory create_chrome_driver options service' },
    { page: 'selenium.html', anchor: 'hide-window', group: '卷三 出兵', title: '黑窗與下載', desc: 'CREATE_NO_WINDOW、download.default_directory', keywords: 'create_no_window 黑窗 下載 crdownload' },
    { page: 'selenium.html', anchor: 'selftest', group: '卷三 出兵', title: 'Selenium selftest', desc: '主動觸發延遲匯入與寫入測試', keywords: 'selftest 自我檢查 延遲匯入' },
    { page: 'selenium.html', anchor: 'build', group: '卷三 出兵', title: '打包設定', desc: 'build.args.json 與 CLI 範例', keywords: 'build.args.json pyinstaller onedir drivers' },
    { page: 'selenium.html', anchor: 'acceptance', group: '卷三 出兵', title: '驗收清單', desc: '無黑窗、無殘留、版本錯誤提示', keywords: '驗收 黑窗 殘留 sessionnotcreated' },
    { page: 'selenium.html', anchor: 'practical', group: '卷三 出兵', title: '七項實務細節', desc: '卡死、重複開啟、Profile、下載、DPI、Proxy', keywords: '實務 proxy profile mutex dpi 下載' },
    { page: 'selenium.html', anchor: 'troubleshoot', group: '卷三 出兵', title: '錯誤速查', desc: 'ModuleNotFound、SessionNotCreated、黑窗', keywords: '錯誤 sessionnotcreated modulenotfound 黑窗' },

    { page: 'office.html', anchor: 'traps', group: '卷四 治國', title: '辦公工具四大雷', desc: 'pandas 體積、ODBC 位元、PDF 掃描、COM 殘留', keywords: 'pandas odbc pdf com excel 地雷' },
    { page: 'office.html', anchor: 'packages', group: '卷四 治國', title: '套件選型', desc: 'Excel、PDF、Word、Access、COM 體積表', keywords: 'openpyxl xlsxwriter xlrd pdfplumber pymupdf reportlab docx pyodbc pywin32' },
    { page: 'office.html', anchor: 'excel', group: '卷四 治國', title: 'Excel 實戰', desc: '甩掉 pandas、鎖檔預檢', keywords: 'excel openpyxl pandas read_only permission' },
    { page: 'office.html', anchor: 'pdf', group: '卷四 治國', title: 'PDF 實戰', desc: '掃描檔偵測、ReportLab 中文字型', keywords: 'pdf pdfplumber reportlab 掃描 字型 ocr' },
    { page: 'office.html', anchor: 'word', group: '卷四 治國', title: 'Word 實戰', desc: 'default.docx 模板與東亞字型', keywords: 'python-docx word docx eastasia 字型' },
    { page: 'office.html', anchor: 'odbc', group: '卷四 治國', title: 'ODBC 32/64 位元', desc: 'IM002 找不到驅動的根因與解法', keywords: 'odbc 32 64 im002 access driver pyodbc' },
    { page: 'office.html', anchor: 'access', group: '卷四 治國', title: 'Access 連線', desc: '參數化查詢、中文欄位、laccdb 鎖定', keywords: 'access laccdb fast_executemany 參數化 中文' },
    { page: 'office.html', anchor: 'com', group: '卷四 治國', title: 'Office COM', desc: 'CoInitialize、DispatchEx、徹底清除行程', keywords: 'com pywin32 coinitialize dispatchex excel.exe 殘留' },
    { page: 'office.html', anchor: 'selftest', group: '卷四 治國', title: '辦公工具 selftest', desc: '記憶體測試 Excel、驗證模板與 pyodbc', keywords: 'selftest openpyxl docx pyodbc 模板' },
    { page: 'office.html', anchor: 'slim', group: '卷四 治國', title: '體積瘦身', desc: 'excludes 與 onedir 選擇', keywords: '瘦身 excludes pandas numpy onedir' },
    { page: 'office.html', anchor: 'acceptance', group: '卷四 治國', title: '驗收清單', desc: '缺驅動、鎖檔、掃描 PDF、行程殘留', keywords: '驗收 驅動 鎖檔 掃描 殘留' },
    { page: 'office.html', anchor: 'troubleshoot', group: '卷四 治國', title: '錯誤速查', desc: 'IM002、PackageNotFound、CoInitialize', keywords: 'im002 packagenotfound coinitialize permission' },

    { page: 'desktop.html', anchor: 'keys', group: '卷五 築城', title: '四個關鍵細節', desc: '防重複、零阻力、背景友善、體貼', keywords: '桌面整合 mutex 拖放 系統匣 通知 dpi' },
    { page: 'desktop.html', anchor: 'packages', group: '卷五 築城', title: '整合功能選型', desc: '套件、體積與打包重點', keywords: 'ctypes tkinterdnd2 pystray winotify pillow' },
    { page: 'desktop.html', anchor: 'mutex', group: '卷五 築城', title: '單一實例 Mutex', desc: 'Named Mutex 防連點與喚回視窗', keywords: 'mutex 單一實例 重複開啟 183' },
    { page: 'desktop.html', anchor: 'dragdrop', group: '卷五 築城', title: '檔案拖放', desc: 'tkinterdnd2 與 splitlist 解析', keywords: 'drag drop tkinterdnd2 splitlist tkdnd 拖放' },
    { page: 'desktop.html', anchor: 'sendto', group: '卷五 築城', title: '拖到 exe 與傳送到', desc: 'sys.argv 接收檔案、shell:sendto', keywords: 'sendto sys.argv 右鍵 傳送到' },
    { page: 'desktop.html', anchor: 'tray', group: '卷五 築城', title: '系統匣常駐', desc: 'pystray 與 root.after 執行緒安全', keywords: 'pystray 系統匣 tray withdraw after' },
    { page: 'desktop.html', anchor: 'notify', group: '卷五 築城', title: '桌面通知', desc: 'winotify Toast 與絕對路徑圖示', keywords: 'winotify toast 通知 絕對路徑' },
    { page: 'desktop.html', anchor: 'polish', group: '卷五 築城', title: '專業感細節', desc: 'AppUserModelID、DPI、反白、雙螢幕', keywords: 'appusermodelid dpi explorer select 雙螢幕 geometry' },
    { page: 'desktop.html', anchor: 'selftest', group: '卷五 築城', title: '桌面整合 selftest', desc: 'Mutex、模組與圖示資源驗證', keywords: 'selftest mutex tkinterdnd2 pystray winotify' },
    { page: 'desktop.html', anchor: 'acceptance', group: '卷五 築城', title: '驗收清單', desc: '重複啟動、拖放、系統匣、DPI、通知', keywords: '驗收 拖放 系統匣 dpi 通知' },
    { page: 'desktop.html', anchor: 'troubleshoot', group: '卷五 築城', title: '錯誤速查', desc: 'tkdnd、路徑切段、羽毛圖示、視窗消失', keywords: 'tkdnd split 羽毛圖示 視窗消失' },

    { page: 'roadmap.html', anchor: 'async', group: '卷六 遠征', title: '非同步架構', desc: 'threading、queue、QThread 與取消', keywords: 'threading queue event qthread 進度條 取消' },
    { page: 'roadmap.html', anchor: 'config', group: '卷六 遠征', title: '設定與帳密', desc: 'config.json、sqlite3、keyring', keywords: 'config sqlite keyring 帳密 credential' },
    { page: 'roadmap.html', anchor: 'logging', group: '卷六 遠征', title: '日誌系統', desc: 'RotatingFileHandler 與敏感資訊遮罩', keywords: 'logging rotatingfilehandler log 遮罩' },
    { page: 'roadmap.html', anchor: 'playwright', group: '卷六 遠征', title: 'Playwright', desc: '與 Selenium 比較、離線部署', keywords: 'playwright selenium 自動化 瀏覽器' },
    { page: 'roadmap.html', anchor: 'cicd', group: '卷六 遠征', title: 'CI/CD 與更新', desc: 'GitHub Actions、版本比對、SHA256', keywords: 'github actions ci cd 更新 release' },
    { page: 'roadmap.html', anchor: 'protect', group: '卷六 遠征', title: '程式碼保護', desc: 'Nuitka 與 Inno Setup', keywords: 'nuitka inno setup 安裝檔 反編譯' },
    { page: 'roadmap.html', anchor: 'schedule', group: '卷六 遠征', title: '八週學習排程', desc: '把六個主題排進可行進度', keywords: '排程 八週 學習計畫' },

    { page: 'appendix.html', anchor: 'error-table', group: '附錄', title: '跨卷錯誤總表', desc: '症狀、原因、解法一次查', keywords: '錯誤 總表 排解 症狀' },
    { page: 'appendix.html', anchor: 'checklist', group: '附錄', title: '交付總檢分', desc: '可勾選的交付前檢查清單', keywords: '交付 檢查 清單 驗收' },
    { page: 'appendix.html', anchor: 'glossary', group: '附錄', title: '名詞對照', desc: 'PyInstaller、ODBC、COM 等術語', keywords: '名詞 術語 對照 解釋' },
    { page: 'appendix.html', anchor: 'commands', group: '附錄', title: '指令速查', desc: 'venv、pip、PyInstaller、selftest', keywords: '指令 速查 powershell pip pyinstaller' }
  ];

  var overlay = $('#searchOverlay');
  var input = $('#searchInput');
  var resultsBox = $('#searchResults');
  var emptyBox = $('#searchEmpty');
  var selectedIndex = -1;
  var renderedResults = [];

  function openSearch() {
    if (!overlay) {
      return;
    }
    overlay.classList.add('is-open');
    overlay.removeAttribute('aria-hidden');
    document.body.style.overflow = 'hidden';
    if (input) {
      input.value = '';
      input.focus();
    }
    renderResults('');
  }

  function closeSearch() {
    if (!overlay) {
      return;
    }
    overlay.classList.remove('is-open');
    overlay.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
    selectedIndex = -1;
  }

  function scoreEntry(entry, tokens) {
    var title = entry.title.toLowerCase();
    var desc = entry.desc.toLowerCase();
    var keywords = entry.keywords.toLowerCase();
    var group = entry.group.toLowerCase();
    var score = 0;

    for (var i = 0; i < tokens.length; i += 1) {
      var token = tokens[i];
      if (!token) {
        continue;
      }
      if (title.indexOf(token) === 0) {
        score += 12;
      } else if (title.indexOf(token) > -1) {
        score += 8;
      }
      if (keywords.indexOf(token) > -1) {
        score += 5;
      }
      if (desc.indexOf(token) > -1) {
        score += 3;
      }
      if (group.indexOf(token) > -1) {
        score += 2;
      }
    }
    return score;
  }

  function renderResults(query) {
    if (!resultsBox) {
      return;
    }
    var tokens = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
    var matches = searchIndex.map(function (entry) {
      return { entry: entry, score: tokens.length ? scoreEntry(entry, tokens) : 1 };
    }).filter(function (item) {
      return item.score > 0;
    }).sort(function (a, b) {
      return b.score - a.score;
    }).slice(0, 24);

    renderedResults = matches.map(function (item) {
      return item.entry;
    });
    selectedIndex = -1;
    resultsBox.innerHTML = '';

    matches.forEach(function (item) {
      var entry = item.entry;
      var link = document.createElement('a');
      link.className = 'search-result';
      link.href = entry.page + '#' + entry.anchor;
      link.innerHTML =
        '<span class="search-result__meta">' + entry.group + '</span>' +
        '<strong></strong>' +
        '<span></span>';
      $('strong', link).textContent = entry.title;
      $('span:last-child', link).textContent = entry.desc;
      resultsBox.appendChild(link);
    });

    if (emptyBox) {
      emptyBox.style.display = matches.length ? 'none' : 'block';
    }
  }

  if (overlay) {
    $$('.search-open').forEach(function (button) {
      button.addEventListener('click', openSearch);
    });
    $$('.search-close').forEach(function (button) {
      button.addEventListener('click', closeSearch);
    });
    overlay.addEventListener('click', function (event) {
      if (event.target === overlay) {
        closeSearch();
      }
    });
    if (input) {
      input.addEventListener('input', function () {
        renderResults(input.value);
      });
      input.addEventListener('keydown', function (event) {
        var links = $$('.search-result', resultsBox);
        if (event.key === 'ArrowDown') {
          event.preventDefault();
          selectedIndex = Math.min(links.length - 1, selectedIndex + 1);
        } else if (event.key === 'ArrowUp') {
          event.preventDefault();
          selectedIndex = Math.max(0, selectedIndex - 1);
        } else if (event.key === 'Enter') {
          event.preventDefault();
          if (links.length) {
            var target = links[selectedIndex >= 0 ? selectedIndex : 0];
            if (target) {
              window.location.href = target.getAttribute('href');
            }
          }
          return;
        } else {
          return;
        }
        links.forEach(function (link, index) {
          link.classList.toggle('is-selected', index === selectedIndex);
        });
        if (links[selectedIndex]) {
          links[selectedIndex].scrollIntoView({ block: 'nearest' });
        }
      });
    }
  }

  document.addEventListener('keydown', function (event) {
    var tag = (event.target.tagName || '').toLowerCase();
    var typing = tag === 'input' || tag === 'textarea' || tag === 'select' || event.target.isContentEditable;

    if ((event.key === '/' && !typing) || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k')) {
      event.preventDefault();
      openSearch();
    }
    if (event.key === 'Escape' && overlay && overlay.classList.contains('is-open')) {
      closeSearch();
    }
  });

  /* ---------- 錨點抵達時高亮 ---------- */
  if (window.location.hash) {
    var target = document.getElementById(window.location.hash.slice(1));
    if (target) {
      window.setTimeout(function () {
        target.scrollIntoView({ block: 'start' });
      }, 60);
    }
  }

  /* ---------- 表格即時篩選 ---------- */
  $$('[data-table-filter]').forEach(function (input) {
    var table = document.getElementById(input.getAttribute('data-table-filter'));
    if (!table) {
      return;
    }
    var rows = $$('tbody tr', table);
    var dataRows = rows.filter(function (row) {
      return !row.hasAttribute('data-filter-empty');
    });
    var counter = document.getElementById(input.getAttribute('data-table-count'));
    var emptyRow = $('[data-filter-empty]', table);

    function applyFilter() {
      var query = input.value.toLowerCase().trim();
      var visible = 0;
      dataRows.forEach(function (row) {
        var match = !query || row.textContent.toLowerCase().indexOf(query) > -1;
        row.classList.toggle('is-hidden', !match);
        if (match) {
          visible += 1;
        }
      });
      if (emptyRow) {
        emptyRow.classList.toggle('is-hidden', visible !== 0);
      }
      if (counter) {
        counter.textContent = visible + ' / ' + dataRows.length + ' 筆';
      }
    }

    input.addEventListener('input', applyFilter);
    applyFilter();
  });

  /* ---------- 年份 ---------- */
  $$('[data-year]').forEach(function (node) {
    node.textContent = new Date().getFullYear();
  });
})();
