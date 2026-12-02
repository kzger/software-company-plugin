# Software Company 技能

## 用途

- 讓 Codex App／CLI 在同一主聊天與本機工作區，以持久事件及獨立原生角色完成規劃與交付。

## 責任範圍

- `SKILL.md` 定義模式選擇與授權範圍。`references/plan.md` 定義規劃產物，`references/delivery.md` 定義交付及審查，`references/boss.md` 定義從需求開始的全流程。
- `references/dispatcher.md` 管理 preflight、原生待命綁定、可信回合收據、環境 API 調度、恢復與已提交產物出版。

## 本地契約

- `plan` 由 ProductManager、Architect、ProjectManager 與 Reviewer 獨立產出／驗證三份目前規劃，環境 completed 後停止，不啟動 Engineer。
- `generate` 依完整的既有計畫及任務順序接續已授權的實作。缺少計畫時停止並指出欠缺文件。
- `boss` 可用一項具體交付需求完成規劃、實作、測試及審查。流程在同一聊天接續，遵守工作區範圍及必要核准。
- 測試與審查以已提交 test-report／review JSON 為權威，提供 .json 可讀路徑；主聊天可報告結果，但不代寫報告。三份規劃 Markdown 與 manifest 可用純機械別名，保留來源事件、版本及 hash。
- 六角色皆為獨立宿主 agent，主聊天只負責環境調度。claim 後待命／bind，才交業務；普通角色最多兩業務回合、QA 三回合，原生結果經 record_turn 保存後才提交。
- 狀態放目標 workspace/.software-company/，不放安裝快取。缺原生能力、訂閱登入或必要輸入時明確停止；不採單 agent、API key、巢狀 codex 替代。
- 綁定後新訊息使用 schema v2／attempt_id；每次業務呼叫先 prepare_dispatch，record_turn 關聯同一 intent。空 native followup 結果可由可見 async 通知補收，正式流程不依賴私有宿主狀態。

## 工作指引

- 變更階段、授權或產物時同步檢查技能入口、參考文件及 README。

## 驗證

- 在 Windows Codex App 的本機工作區以攝氏轉華氏案例驗證三份規劃文件、需求交接及 `plan` 停止範圍。
- 根目錄 unittest 驗證連結、request 範例與精確封裝；真正原生整合由 App smoke 及雙端四模式驗收確認，靜態檢查不能代替。

## 子層 DOX 索引
