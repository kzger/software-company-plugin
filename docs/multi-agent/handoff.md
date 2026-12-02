# 新 session 實作交接

## 開始位置

請在 Codex 選取本機工作區 `D:\Working\my_project\software-company-plugin`。T1–T6 已通過，0.6.0 發行包已完成。既有 0.5.0 是單 agent 分階段流程；0.6.0 為獨立原生角色及持久事件流程。雙端能力見 [compatibility.md](compatibility.md)，後續關卡證據見 [verification.md](verification.md)。

閱讀順序：根目錄 AGENTS.md → docs/AGENTS.md → [decision.md](decision.md) → [design.md](design.md) → 本文件任務表。準備修改 plugin 或測試時，再沿路讀對應子層 AGENTS.md。

即時續接資料見 [checkpoint.md](checkpoint.md)；上下文精簡後優先讀取。App／CLI 必要案例均完成，CLI 原 root 已正常退出；沒有待續行的業務回合。不要重跑 completed 案例或重派歷史 open intent。

決策：沿用此 repo，保留五個技能入口及 plugin 識別。採 MetaGPT **v0.8.2** 傳統角色概念，執行依賴 Codex 原生 subagents 與 ChatGPT 訂閱，不執行 MetaGPT runtime。詳細定義以 design.md 為準。

## 實作任務與關卡

T1–T5 已通過。2026-12-02 獨立 QA 判定 T5 PASS、Reviewer 判定 APPROVE_T5，均無 finding；包含 App 八案例與 CLI 九個有效分項，兩個歷史失敗保留。T6 亦經獨立 QA PASS、Reviewer APPROVE_T6；0.6.0 ZIP、乾淨解壓測試及雙端隔離安裝／五技能啟用均通過，可分享本機發行包。

| Task | 依賴 | 範圍／預期檔案 | 對應需求 | 完成條件 |
| --- | --- | --- | --- | --- |
| T1 雙端能力實驗 | 無 | `.runtime/` 實驗資料；`docs/multi-agent/compatibility.md` 證據 | R1、R2、R3、R6 | Windows 桌面 Codex 與 CLI 各以訂閱登入，載入最小測試 skill，實際啟動兩個獨立角色，驗證結果回收與一次退回再執行。保存客戶端版本、認證方法、實際 agent IDs 與命令／工具結果；不存 token。不通過則先記錄 blocker，不能宣告正式方案完成。 |
| T2 協定與合法轉移 | T1 | 套件內 `schemas/`、`roles/`、`scripts/protocol.py`；`tests/`、相應 DOX | R3、R4、R5 | 固定角色表、JSON Schema、模式路由與終止條件；每種事件有合法 producer／subscriber；測試 NO_ACTION、非法事件、錯誤 payload、review-only 不觸發修正。 |
| T3 共享環境 | T2 | `scripts/`、`tests/`、相應 DOX | R4、R6 | SQLite 交易、版本產物、deliveries／attempts、去重、claim、第三次退回暫停、技術重試與總量上限、版本失效及恢復測試通過。 |
| T4 原生 agent 調度與 skills | T3 | 五個入口與共用 `references/`、角色文件、相應 DOX | R1–R6 | 依環境待辦啟動獨立角色；主 agent 不代寫業務成果；結果經環境驗證才提交；產物與宿主 agent ID 可追蹤；能力缺少時明確失敗。 |
| T5 四模式驗收 | T4 | `tests/`、`.runtime/` 驗收資料 | R1–R6 | Plan 停在驗證後、Generate 依計畫交付、Review-only 不改實作、Boss 完整閉環；兩端測試正常與異常分支，證據對應目前有效版本。 |
| T6 發行與文件 | T5 | README、manifest、marketplace、DOX、封裝測試與新 ZIP | R1、R6 | 明確最低已驗證版本、安裝前置條件、訂閱用量、升級與恢復方式；保留舊 ZIP；乾淨解壓測試與兩端安裝驗收通過後才標記新版本可用。 |

T1 可以建立明確標為實驗的最小腳本／skill，但未通過前不把正式入口改成聲稱可用的多 agent 流程。第一版不要求完整產品前就取得所有未知條件；先解決宿主能力，再落實協定與 runtime。

T3 接續時同時落實設計補充：Generate 的狹義 PLAN_IMPORT_REQUESTED、QA 測試提案交 Engineer 整合、source lineage 與任務 delivered 分離，以及 `run-final` 整體驗收；這些契約已記錄在 design.md，協定新增部分須重新驗證，不能沿用 T2 歷史 hash 的通過結果。

T4 原生 Plan 試跑於 ProjectManager 遭遇真實 usage_limit。2026-11-26 使用者要求續行後，已保存原生錯誤及停止證據，原 run 保留 PRD／架構並暫停。實測發現缺少明確的宿主暫停恢復入口；依 design.md 補 `resume_host_pause`／RUN_RESUMED 並重新驗證 helper 與技能後，再接續同一 run。T3 的既有 hash 是歷史驗收，不自動批准此次增量。

恢復增量的獨立 QA 另重現晚到 stopped 結果會影響新 attempt，以及同 handle 重試可重放舊 NO_ACTION 收據。schema 2 的明確 attempt_id 與呼叫前 dispatch intent 已通過 94 項測試及獨立 QA／Reviewer 增量驗收；86 項測試中間版不作可用證據。真實 run `t4-app-plan-20261125` 已用正式 resume_host_pause 恢復並 completed，獨立 QA／Reviewer 核對後 T4 通過；原生中斷、續行與產物證據留在 `.runtime/t4/app/`。

## 必要情境

- [x] 六個邏輯角色各有實際獨立 agent 執行證據；Engineer、Reviewer 與主聊天不同，允許循序啟動以符合槽位上限。
- [x] 多筆事件不漏處理；不同訂閱者能各自處理，同一 delivery 重送不重複提交。
- [x] PRD 退回、修訂、接受；同一 issue 第 3 次退回強制暫停。
- [x] 先出現的通過結果不能批准較新的程式或上游規劃版本。
- [x] Reviewer 取得的測試證據與程式版本一致；Boss 最終驗收覆蓋完整產物集合。
- [x] 模式越界、未知事件、格式錯誤、無訂閱者、無待辦但未完成均有可測的處置。
- [x] 中斷／重啟後可恢復已提交狀態；執行中 attempt 未確認停止前不重複啟動寫入。
- [x] 權限拒絕、用量不足、工具不可用時明確回報，無單 agent 或 API key 隱性替代。
- [x] 路徑有空白與繁體中文時可使用；plugin 安裝快取不作 run 狀態來源。
- [x] ZIP 不含登入資料、runtime 資料庫、私人報告或本機驗收暫存。

## 實作時的決策空間

設計已選擇原生 subagents、單一環境寫入者、SQLite 與本機輔助程式。T1 已確認 Python 3.12.3、角色續接與宿主 canonical task names、既有套件安裝方式及必要原生工具；詳見 compatibility.md。執行中角色的取消與停止確認已在 App／CLI 的 T5 實際驗證，沒有以已完成角色的停止回傳替代。若有實證顯示需改設計，先更新 decision.md／design.md，再實作；涉及改用 API 計費、失去任一必要端、常駐服務或縮減獨立角色要求時，需使用者決定。

本次版本為 0.6.0。已驗證版本基準是 Codex App 26.1120.6357.0、CLI 0.171.0-alpha.13.2、Python 3.12.3，不保證較舊版本相容。plugin 與 marketplace 識別保持一致。

## 已執行的基線檢查

2026-11-25：`python -X utf8 -m unittest discover -s tests -v`，4 項封裝測試通過。這不是多 agent 或雙端功能驗收。後續 94 項回歸、雙端原生流程及發行驗收見 verification.md；同快照已驗證成果不因新 session 重跑。

## 可貼到新 session 的指令

```text
在 D:\Working\my_project\software-company-plugin 實作事件驅動 Pub/Sub 多 agent 改版。
先讀 AGENTS.md 與 docs/multi-agent/handoff.md，再依其順序讀取決策和設計。
沿用既有 repo、plugin 名稱與五個入口；要求 Windows ChatGPT 桌面 App 的 Codex 本機模式及 Codex CLI，均使用 ChatGPT 訂閱登入。
T1–T5 已通過，先依 checkpoint 核對 T6 現況；不要重跑 completed 案例。角色工作必須交給獨立 subagents，主聊天只負責環境調度。
依文件實作、測試並更新 DOX。不能以主 agent 模擬所有角色或 API key 替代必要能力；遇到實證 blocker 時記錄結果並說明需要的決策。
```
