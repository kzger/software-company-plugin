---
name: software-company
description: 在目前 Codex App 或 CLI 本機聊天，以獨立原生角色及持久事件執行 Software Company 的 Plan、Generate、Review、Boss。
---

# Software Company

主聊天是 Environment Dispatcher：只負責使用者互動、可信宿主證據與本機環境調度。PRD、架構、任務、程式、測試及審查分別交給獨立原生角色；主聊天不代做缺席角色、不改寫業務 JSON。所有工作留在目前主聊天與選定的本機工作區，以 ChatGPT 訂閱登入執行。

## 選擇模式

由模式專用入口呼叫時，沿用其模式；否則依實際授權選擇。

| Mode | 輸入與授權 | 讀取分支 |
| --- | --- | --- |
| Plan | 規劃 brief；未授權實作時預設使用 | [Plan](references/plan.md)，驗證三份規劃後停止。 |
| Generate | 使用者指定的完整既有計畫及實作授權 | [Generate](references/delivery.md#generate)，先匯入並由 Reviewer 驗證。 |
| Review | 明確審查範圍；計畫可選 | [Review](references/delivery.md#review)，僅 Reviewer，來源唯讀。 |
| Boss | 使用者選擇 Boss，或明確要求從一句 brief 完整交付 | [Boss](references/boss.md)，同 run 完成規劃及交付。 |

只有模式名稱或功能問題時，說明所需輸入或四個專用入口，不建立 run、不寫檔。模式及目標已清楚時直接執行；普通 claim、stage、角色轉移不額外請示。只有欠缺必要輸入、目標工作區不明或需要新的授權決策時才詢問使用者。

## 執行順序

1. 讀取本次模式分支，再完整讀取 [原生環境調度](references/dispatcher.md)。其中 preflight 未通過就明確停止，不進行角色業務。
2. 從本技能的實際安裝目錄定位套件；讀 [角色共通契約](../../roles/AGENTS.md) 與 [本機介面](../../scripts/README.md)。狀態只放目標工作區 `.software-company/`，不能放 plugin 安裝快取。
3. 依模式建立 run，主聊天只從環境 pending 取得 delivery；claim → 原生待命 → bind 成功 → 交付業務 context。每個邏輯角色有獨立宿主；Engineer、Reviewer 與主聊天不同。能使用的工具以當次宿主為準，不把特定工具名稱當通用 API。
4. 每次業務呼叫前 prepare_dispatch，再以兩階段流程 native 回覆 → record_turn → stage／stage_source → 下次 dispatch／原角色完整 envelope → record_turn → submit。所有 bind 後訊息帶 schema_version=2 與本次 attempt_id；主聊天只傳遞原始成果與正式引用，不猜版本／hash，不補 business decision、content、reasoning。
5. 依每次 helper 的 ok、status、run_status 決定下一步。無待辦不等於完成；只在環境 completed 且該模式必要成果齊全時完成。其他狀態照 dispatcher 的恢復與停止分支處理。
6. 回報 run ID、原生角色身分、已提交規劃／來源／驗收產物、實際檢查及限制。人讀檔案的顯示別名只能機械複製已提交版本，保留引用與 hash，不由主聊天重寫。

必要能力缺少、權限拒絕或額度不足時，保存證據並明確回報。不得以單一 agent 模擬角色、API key、外部模型後端或巢狀 codex 執行替代。
