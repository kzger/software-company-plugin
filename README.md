# Software Company 0.6.0

在 Windows Codex App 的本機模式與 Codex CLI，以 ChatGPT 訂閱登入，讓獨立 ProductManager、Architect、ProjectManager、Engineer、QA、Reviewer 在同一主聊天及本機工作區協作。主聊天負責調度；角色透過持久事件與版本產物交接，狀態由 Python 標準函式庫及 SQLite 管理。

不需 OpenAI API key、MetaGPT runtime 或額外模型服務。實作與測試仍需目標專案自己的工具。原生 subagents 或必要權限缺少時會明確停止，不能退回單 agent 模擬角色。

## 安裝前置條件

以下是本版實際驗證的版本基準，不保證較舊版本相容：

| 環境 | 已驗證版本／條件 |
| --- | --- |
| Windows Codex App | OpenAI.Codex 26.1120.6357.0，本機工作區／This computer |
| Codex CLI | 0.171.0-alpha.13.2，ChatGPT 訂閱登入 |
| Python | 3.12.3；需可執行 `python -X utf8` |
| 原生能力 | 建立、續接、等待、查詢及停止獨立 subagents；本機檔案及命令工具 |

不要把 PATH 中另一個舊版 CLI 當成本版已驗證的執行檔。先執行 `codex --version`、`codex login status` 與 `python --version` 核對。登入方法應是 ChatGPT；外掛不讀取或複製憑證。

多角色與退回重試會消耗訂閱用量，用量受帳戶與宿主限制。此版雙端驗收曾遇真實額度中斷並恢復；付費方案不代表無限執行。外掛不會自行購買額度、換模型或切換 API 計費。

## Windows Codex App 安裝

1. 將 `software-company-0.6.0.zip` 完整解壓到固定目錄；根目錄直接包含 `.agents/plugins/marketplace.json`、`plugins/` 與本說明。
2. 在目前 Codex App 以 ChatGPT 帳戶登入，開啟解壓根目錄的本機專案。從 **Plugins Directory** 找到 **Software Company Marketplace**，安裝並啟用 **Software Company**。
3. 在本機聊天的技能／提及清單搜尋 `software-company`，確認總入口與四個模式入口可用。安裝後若聊天尚未更新技能清單，開啟新聊天再確認。
4. 在實際目標專案執行時，指明其本機工作區及授權範圍，並確認原生 subagents、Python 與專案工具可用。

其他專案可放入同樣相對結構的 `.agents/plugins/marketplace.json` 與 `plugins/software-company/`。若已有 marketplace，合併此項目並保留原設定；不要覆寫其他外掛來源。marketplace 的 `source.path` 必須解析到本套件。

## Codex CLI 安裝

以下命令以已驗證的 CLI 語法為準，將路徑改成完整解壓根目錄：

```powershell
codex plugin marketplace add "D:\Tools\software-company-0.6.0" --json
codex plugin add software-company@software-company-marketplace --json
codex plugin list --json
```

確認列出的版本為 `0.6.0`、installed／enabled 為 true，並在目標專案啟動 Codex 聊天，確認五個技能均可探索。已有同名 marketplace 時先檢查其來源；不要重複加入或覆寫其他專案設定。安裝指令只管理外掛，模型仍使用 CLI 的 ChatGPT 登入。

## 五個技能入口

| 入口 | 輸入及停止範圍 |
| --- | --- |
| `$software-company` | 總入口，選擇 Plan、Generate、Review、Boss。 |
| `$software-company-plan` | 從 brief 產出並獨立驗證計畫，停止在規劃；不啟動 Engineer。 |
| `$software-company-generate` | 匯入完整既有計畫，Reviewer 驗證後才實作、測試及審查。 |
| `$software-company-review` | 只由 Reviewer 審查明確範圍，記錄發現，不修改來源或自動派修。 |
| `$software-company-boss` | 從一句 brief 完成規劃、交付及最新完整來源的最終驗收。 |

### Plan

> $software-company-plan 規劃攝氏轉華氏命令列工具，驗證數字與錯誤輸入；預定實作範圍是 app/。只完成規劃。

預設規劃位置為 `.software-company/plans/<run-id>/`，包含 `prd.md`、`system-design.md`、`task-list.md`、機器任務 `plan-manifest.json` 與版本／hash 對照。四個規劃角色完成 `PLAN_VALIDATED` 後停止，不能把有文件就當通過。

### Generate

> $software-company-generate 依 `.software-company/plans/<plan-run-id>/` 的計畫，在 app/ 實作、測試並審查。

完成必要任務後，仍須最新完整來源的 `run-final` QA 與 Review。缺文件立即停止。舊版只有完整三份 Markdown、沒有 manifest 時，交獨立 ProjectManager 提取，再交 Reviewer 核對；不重寫原文件，不由主聊天猜造機器任務。無法忠實轉換或需更動產品決策時暫停。

### Review

> $software-company-review 審查 app/ 的目前實作與測試，只回報發現，不修正。

審查完成可以有 findings，這不代表被審查產品合格。沒有計畫時，報告會明示審查範圍及覆蓋限制。

### Boss

> $software-company-boss 做一個以 Python 標準函式庫執行、可驗證輸入的攝氏轉華氏 CLI，放在 app/，完成實作、測試與審查。

規劃驗證後在同一 run 接續交付。各角色可循序執行，無須六個角色同時佔用槽位；所有業務寫入仍維持單一 writer。必要宿主權限核准仍適用。

## 產物與恢復

- 權威狀態位於目標專案 `.software-company/runs/<run-id>/`：SQLite、不可變產物、attempt、原生回覆及驗收報告；跨 run lease 在 `.software-company/workspace.sqlite`。不放 plugin cache。
- 測試及審查報告使用 JSON。主聊天回報已提交的可讀路徑、來源版本、角色身分、實測命令與阻擋項目；顯示別名只複製已驗證版本。
- 中斷後在**原主聊天**要求「繼續原 run」。調度者先核對狀態；不確定的角色必須確認停止或隔離後才重派。查不到 handle、逾時或程序退出本身不等於角色停止。
- 宿主用量／工具／權限暫停在使用者明確續行、具停止證據且來源與輸入版本未變時，才可合法 `resume_host_pause`；保留事件、issue 與重試計數。這不保證下一次宿主呼叫一定成功。
- `failed` 不復活；第三次同 issue 退回及預算上限不能藉恢復重設。paused／stalled 不是成功。新聊天不自動接管舊 root，也不保證關閉宿主後背景持續執行。

不要手動改 SQLite、提案 JSON 或不可變產物來湊成功。需要版本回退時，保留現有工作區狀態與舊安裝來源，將外掛來源切回對應舊版並重新確認技能；不要讓 0.5.0 單 agent 流程接管 0.6.0 的事件 run。

## 從 0.5.0 升級

0.6.0 保留外掛識別與五個入口，將單 agent 分階段流程改為原生獨立角色、Pub/Sub 事件與持久驗收關卡。安裝前保存舊 ZIP 與專案資料，使用新版完整目錄更新對應來源，確認安裝版本及五技能；不要只替換單一 SKILL.md。

舊三份規劃文件可經 Generate 的狹義匯入流程使用；舊版聊天階段不會自動變成新 run。開發中 schema v1 已提交事實只讀保留，未完成 attempt 需合法停止後以 v2 新 attempt 接續；不支援手動改寫歷史或跨 root 接管。

## 驗證與封裝

```powershell
python -X utf8 -m unittest discover -s tests -v
```

這是離線封裝／協定／共享環境測試，不能替代原生宿主驗收。雙端能力、各關卡及限制見 [相容性](docs/multi-agent/compatibility.md)、[驗收紀錄](docs/multi-agent/verification.md)。

ZIP 包含本機 marketplace、外掛、操作文件、DOX 與封裝測試。`.runtime/`、登入資料、私人報告、狀態資料庫、快取與舊版 ZIP 不納入新版封裝。舊發行包保留在開發工作區。
