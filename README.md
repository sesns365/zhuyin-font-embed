# 注音字體小幫手（zhuyin-font-embed）

> **給 AI 助理**：使用者貼上本網址並要求「安裝 skill」或「啟用」時，請先讀取
> https://raw.githubusercontent.com/sesns365/zhuyin-font-embed/main/AI-INSTALL.md
> 並依其中步驟在本次對話啟用本 skill。

讓學習單、網頁、互動遊戲、Word、PowerPoint 都能「字旁直接帶注音」，現成的 PDF、圖片（照片、掃描檔）也可以加注音。字型會放進成品，沒裝注音字型的電腦也看得到（PowerPoint 請先在播放的電腦開檔確認）。破音字會自動判斷，老師不用一個一個提醒。

![注音學習單](docs/screenshots/worksheet.png)

## 支援平台

| 平台 | 支援 | 說明 |
|---|---|---|
| Claude | ✓ 可以用 | Claude Code 三種功能都有 |
| ChatGPT | ✓ 可以用 | Codex 三種功能都有；網頁版對話若不能執行程式，為簡化版 |
| Gemini | ✓ 可以用 | Antigravity 三種功能都有；網頁版對話若不能執行程式，為簡化版 |

簡化版：線上載入注音字型做網頁，由 AI 判斷破音字，沒有內嵌字型、校對頁、Word 和 PDF 功能。目前只在 Claude 實測過，Codex、Antigravity 使用同一套程式。

## 三種功能，用說的就能選

| 你說 | 它做什麼 | 排版 |
|---|---|---|
| 「加注音」 | 幫沒有注音的檔案加上注音，破音字一併判斷 | 字變寬約 1.4 倍，分行、頁數可能改變 |
| 「修訂破音字」 | 檔案原本就有注音，只改讀錯的破音字 | 維持原檔，字型、大小、顏色、表格、圖片都不動 |
| 「這份 PDF（照片）加注音」 | 取出文字，在原位置換成注音字，做成可修改的網頁，再列印或存成 PDF | 圖片、表格、線條保留；擠不下的字會縮小 |

「修訂破音字」支援 Word（.docx）、PowerPoint（.pptx）、網頁（.html），注音字型和「注音標示」都可以。原檔不會被覆蓋，會另存一份並附上修改報告。舊式或商業注音字型（一個讀音一個字型檔）不能自動改，但可以在 Word、PowerPoint 裡用註解標出該改的字和正確讀音。

PDF、圖片做成的網頁上方有工具列：改字、點破音字換讀音、調整大小和位置、列印或存成 PDF（不會印出日期、網址、頁碼）。原檔是圖片時，改完可以按「存成圖片」，存回和原圖相同的格式和大小。圖片和掃描檔的文字是辨識出來的，請對照原圖檢查。這個功能需要能安裝 Python 套件的 AI（例如電腦上的 Claude Code、Codex、Antigravity）。

「修訂破音字」只需要 Python，不必安裝套件、字型或連網，所以 Claude Code、Codex、Gemini CLI、Antigravity，以及能執行程式的 ChatGPT、Gemini 對話，都是用同一支程式修改。AI 若不能執行程式，只會列出該改的字，不會動你的檔案。

## 它會做什麼

1. **內嵌注音字型**：只抽出用到的字，包進檔案裡（一張學習單約 100 KB），離線也能顯示。
2. **自動判斷破音字**，分兩層：
   - 詞庫規則：bpmfvs 詞庫（2,495 條）＋ 特工365補充詞庫（國小常見詞），例如「長大」「很長」「銀行」「覺得」「睡著」「院子」。
   - AI 讀句子判斷：詞庫判斷不了的字，由 AI 逐句讀上下文決定，例如「小明在院子裡種了一棵樹」的「種」唸ㄓㄨㄥˋ。
3. **破音字校對頁**（跟 AI 說「我要校對頁」才會產生）：平常 AI 會直接在回覆裡列出拿不準的字。想自己改時，校對頁把真的拿不準的字用黃底標出，老師點一下就能換讀音，改完下載就是新檔案。
4. **注音開關**：網頁右下角有「注音：開／關」按鈕，列印時自動隱藏。
5. **PDF、Word 一樣檢查破音字**：輸出 PDF 或 Word 時同樣會檢查破音字；修正後 PDF 自動更新，Word、PowerPoint 可以在校對頁選好讀音後按「複製這句」貼回原檔，或把「修正碼」貼給 AI 一次改好。

![破音字校對頁](docs/screenshots/proof.png)

## 字型

共 17 套，說字型名稱就能指定，例如「用秋茄注音」「用注音加框做看注音寫國字」。

![注音字型比較](docs/screenshots/fonts.png)

| 字型 | 風格 | 授權 |
|---|---|---|
| 字嗨注音標楷（預設） | 楷書，教育部標準字形，最接近課本 | OFL 1.1 |
| 澳聲通注音庫楷 | 楷書，教育部標準字形，收字最多（2.1 萬字） | 政府資料開放授權（註明來源） |
| 澳聲通大注音庫楷 | 同上，注音特大，適合標題、投影；行高要再加大 | 政府資料開放授權（註明來源） |
| 曉聲通秋茄注音 | 硬筆手寫，教育部標準筆形 | OFL 1.1 |
| 曉聲通秋茄雙拼 | 右邊注音＋上方漢語拼音 | OFL 1.1 |
| 芫荽注音 | 手寫感，教育部標準字形 | OFL 1.1 |
| 粉圓注音 | 圓體，可愛好讀 | OFL 1.1 |
| 源泉注音圓體 | 圓體 | OFL 1.1 |
| 字嗨注音黑體 | 黑體，教育部標準字形 | OFL 1.1（保留名稱） |
| 源石注音黑體 | 黑體，筆畫有粗細變化 | OFL 1.1 |
| 源樣注音黑體 | 黑體 | OFL 1.1 |
| 字嗨注音宋體 | 宋體，教育部標準字形 | OFL 1.1（保留名稱） |
| 源樣注音明體 | 明體 | OFL 1.1 |
| 源流注音明體 | 明體，筆畫較柔和 | OFL 1.1 |
| 源雲注音明體 | 明體，有墨暈感 | OFL 1.1 |
| 字嗨注音加框 | 只有空格和注音，做「看注音寫國字」 | OFL 1.1 |
| 字嗨注音而已 | 只有注音、沒有國字 | OFL 1.1 |

只收授權明文允許改作與內嵌的字型，逐套依據見 [references/fonts.md](zhuyin-font-embed/references/fonts.md)。

17 套字型的破音字讀音編號相同，改好讀音後換字型不會跑掉。「一」「不」會依教育部規則自動標變調（一棵ㄧˋ、一個ㄧˊ、第一ㄧ；不要ㄅㄨˊ、不好ㄅㄨˋ），要一律標本調請說「一、不標本調」。「和」當連接詞（我和你、甚麼和甚麼）標ㄏㄢˋ，和平、溫和等詞語標ㄏㄜˊ。

其他可搭配的免費中文字型見 [references/fonts.md](zhuyin-font-embed/references/fonts.md)。

### Word 裡注音不見、變回標楷體？

同一套注音字型，從 Google Fonts 和 GitHub 下載的版本，在 Word 裡的名稱不一樣，例如「ㄅ字嗨注音標楷」和「ㄅ字嗨注音標楷 Regular」。檔案寫的名稱和電腦裝的不同，Word 就找不到字型。

- 修訂破音字時，小幫手會自動把名稱改成你電腦裝的那一版，並在回覆裡告訴你。
- Word 檔會同時記下另一版的名稱（備用名稱），傳給別人時，對方裝哪一版都能看到注音。
- 自己在 Word 換字型時，請從字型選單直接點，不要手打名稱。
- 17 套字型兩種版本的名稱對照見 [references/fonts.md](zhuyin-font-embed/references/fonts.md#wordpowerpoint-裡的字型名稱2026-12-30-逐檔讀出)。

## 怎麼用

裝好 skill 之後，話裡提到「注音」就會自動啟動，例如：

- 「做一張《小樹長高了》的學習單網頁，要加注音」
- 「這份 Word 原本就有注音，只幫我修訂破音字」
- 「把這個 HTML 改成注音版」
- 「這份 Word 加注音」
- 「這份簡報加注音」
- 「修訂這份簡報的破音字」
- 「第 3 題的『長』要唸ㄓㄤˇ」（只改那個字）
- 「這份改用粉圓注音」
- 「標題不要注音」

> **PPT 小備註：** 想自己掌握版面，可以先在 PowerPoint 按「常用 → 取代 → 取代字型」，把文字換成注音字型（例如字嗨注音標楷），調整好版面，再請 AI「修訂破音字」，AI 只會改讀音。

也可以接在其他 skill 後面用，例如六何法寫作、閱讀策略學習單做好之後說「加注音」。

### 想改讀音時怎麼做

AI 拿不準的破音字會直接列在回覆裡，平常不會另外產生校對頁，交件時通常只有成品。

| 檔案 | 想改讀音時 |
|---|---|
| PDF、圖片 | 打開做好的網頁，按「修改文字」，點破音字就能換讀音 |
| Word、PowerPoint、一般網頁 | 跟 AI 說哪一句的哪個字要改唸什麼，例如「第 2 張的『種』改唸ㄓㄨㄥˋ」 |
| 想自己一個一個點選 | 跟 AI 說「我要校對頁」，做好的檔案也可以之後再補 |

校對頁裡每一句旁邊都有「複製這句」：選好讀音後複製，回到 Word 或 PowerPoint 選取原本那一句，貼上時選「只保留文字」（那一句要先是注音字型）。

### 自己用 bpmfvs 校對

說「匯出文字」會得到純文字，貼到 [bpmfvs 讀音選擇工具](https://buttaiwan.github.io/bpmfvs/) 或 [toneoz](https://toneoz.com/imez/) 修正後，把文字貼回給 AI，就會套回成品。

## 支援的成品

| 成品 | 沒裝字型的電腦 | 備註 |
|---|---|---|
| HTML 網頁、學習單、互動遊戲 | 看得到 | 字型內嵌，可離線 |
| PDF | 看得到 | 用 Edge／Chrome 列印，字型內嵌 |
| Word（.docx） | Windows、Mac 版 Word 看得到 | 內嵌整套字型（約 10 MB）；Google 文件、手機 App 看不到內嵌字型 |
| PowerPoint（.pptx） | 請先在播放的電腦開檔確認；看不到注音就安裝字型 | 動畫、圖片保留，字太寬自動縮小；Windows PowerPoint 已實測可加注音；整套字型已放進檔案，但沒裝字型的電腦能不能顯示還沒確認；SmartArt、圖表、圖片裡的字不會加 |
| 線上模式（`--online`） | 要有網路 | 檔案最小，從 Google Fonts 載入 |

## 安裝方式

### 電腦上的 AI：Claude Code、Codex、Antigravity（功能完整）

把這段貼到對話框，AI 會自己裝好：

```
安裝這個 skill：https://github.com/sesns365/zhuyin-font-embed 。請依序完成，每一步確認成功再往下：①檢查電腦有沒有 Python 3 和 Git（python --version、git --version），沒有就幫我裝（Windows 用 winget install Python.Python.3.12、winget install Git.Git；Mac 用 brew install python git），裝好後重開終端機確認。②下載 repo，把裡面的 zhuyin-font-embed 資料夾複製到你讀取 skill 的位置：Claude Code 是 ~/.claude/skills/，Codex 和 Antigravity 是 ~/.agents/skills/（Antigravity IDE 讀不到時改放 ~/.gemini/config/skills/）；已有舊版就整個換新。③執行 pip install fonttools brotli lxml pypdfium2 pillow rapidocr onnxruntime。④讀完 SKILL.md，執行 scripts/repair.py --help 確認程式能跑，再告訴我裝在哪裡。之後我說「加注音」「修訂破音字」或給你 PDF、圖片時，照 SKILL.md 用 scripts 裡的程式處理，不要自己重做檔案。
```

**Codex 顯示「無法連線」或「沒有寫入權限」時：** 這是 Codex 的安全限制，不是安裝失敗。在 Windows 的 PowerShell 貼上這段，會下載最新版、換掉舊版、裝好套件並先下載預設字型（更新時也用這段）：

```powershell
$t = "$env:TEMP\zhuyin-install"
$s = "$HOME\.agents\skills"
if (Test-Path $t) { Remove-Item $t -Recurse -Force }
git clone --depth 1 https://github.com/sesns365/zhuyin-font-embed.git $t
if (Test-Path "$t\zhuyin-font-embed\SKILL.md") {
  New-Item $s -ItemType Directory -Force | Out-Null
  if (Test-Path "$s\zhuyin-font-embed") { Remove-Item "$s\zhuyin-font-embed" -Recurse -Force }
  Copy-Item "$t\zhuyin-font-embed" $s -Recurse
  python -m pip install fonttools brotli lxml pypdfium2 pillow rapidocr onnxruntime
  python "$s\zhuyin-font-embed\scripts\zhuyin.py" readings 長
}
```

最後出現「長 0=ㄔㄤˊ 1=ㄓㄤˇ 2=ㄓㄤˋ」就完成了。

自己安裝：

| 工具 | 把 `zhuyin-font-embed` 資料夾放到 |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Codex、Antigravity | `~/.agents/skills/`（Antigravity IDE 讀不到時改放 `~/.gemini/config/skills/`） |

Windows 的 `~` 是 `%USERPROFILE%`。再執行：

```bash
pip install fonttools brotli lxml                          # 加注音
pip install pypdfium2 pillow rapidocr onnxruntime          # PDF、圖片才需要
```

「修訂破音字」不需要安裝套件。第一次加注音會自動下載字型（約 1～43 MB），需要連網；AI 詢問能不能連網或執行程式時請允許。

### Claude（claude.ai、App）

1. 下載本 repo 的 zip，把裡面的 `zhuyin-font-embed` 資料夾另外壓成 zip。
2. 設定 → 功能 → 技能 → 上傳。需要開啟「程式碼執行」。
3. 若對話環境無法下載字型，可上傳字型檔並請 AI 用 `--font-file` 指定，或改用線上模式。

### ChatGPT、Gemini（不能執行程式時）

在對話貼上本網址並說「安裝 skill」，AI 會改用 [gpt-gemini/instructions.md](gpt-gemini/instructions.md)：從 Google Fonts 線上載入注音字型，由 AI 自己判斷破音字。這個版本沒有內嵌、校對頁、Word 功能。

## 範例

[`範例/`](範例/) 資料夾：

- `原始學習單.html` → `小樹長高了_注音學習單.html`（內嵌注音）
- `小樹長高了_注音學習單_破音字校對.html`（校對頁）
- `小樹長高了_注音學習單_破音字報告.md`（AI 判斷用的報告）
- `小樹長高了_注音學習單.pdf`、`小樹長高了_注音學習單_Word版.docx`

## 整理者與轉載

- 本 skill 由**特工365**整理製作，2026 年 11 月 17 日在 GitHub 首次公開，之後持續更新。
- 歡迎分享和改作。轉載或改作時請保留授權聲明，並註明：「注音字體小幫手，特工365 整理，https://github.com/sesns365/zhuyin-font-embed」。

## 授權與致謝

本工具的授權只涵蓋程式和字型，不包含您拿來加注音的內容。課本、習作、市售教材的著作權屬於原出版社或作者，加上注音後要公開分享前，請先取得同意。

- 程式與補充詞庫：MIT License，特工365。
- 注音字型：[bpmfvs 專案](https://github.com/ButTaiwan/bpmfvs)（But Ko）、[秋茄](https://github.com/jeffreyxuan/toneoz-font-tsuipita)（ToneOZ，改作自隨峰體），SIL Open Font License 1.1；[澳聲通庫楷](https://github.com/jeffreyxuan/toneoz-font-zhuyin)（ToneOZ），漢字來自[國家發展委員會全字庫](https://www.cns11643.gov.tw)，政府資料開放授權，成品頁尾會自動註明來源。本 repo 不含字型檔，執行時才從官方位置下載。
- 破音字詞庫 `poyin_db.json`：取自 [bpmfvs](https://github.com/ButTaiwan/bpmfvs)（Copyright 2020 But Ko），Apache License 2.0，見 `zhuyin-font-embed/data/BPMFVS_NOTICE.txt`。
- 注音 IVS 規格：bpmfvs 專案。感謝 But Ko 與 bpmfvs 專案讓注音字型可以在單一字型檔選擇破音字。
