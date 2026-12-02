# Boss

使用者的一句具體交付目標即授權在目前本機工作區執行完整流程。只有模式名稱或功能問題時先說明所需 brief，不建立 run。

1. 確認目標 workspace 與授權來源位置。新專案無指定位置時，選未使用的 `projects/<project-slug>/` 並回報假設；沿用既有專案時使用其位置與 DOX。規劃／請求／驗收狀態放 `.software-company/`，不混進授權來源集合。
2. 讀 [規劃成果](plan.md)、[交付 gates](delivery.md) 與 [調度流程](dispatcher.md)，完成 preflight，以使用者原始 brief 建立單一 `mode: boss` run。主聊天不預填 PRD 需求或機器 tasks。
3. 只照環境 pending 調度六個獨立角色。規劃驗證後，環境會在同 run 自動進入實作；普通角色轉移不需要使用者再次授權。不另建 Generate run，不把 Plan 模式的停止條件套在 Boss 中。
4. 依 DAG 完成每項 Engineer／QA／Reviewer，再完成目前來源的 run-final 整體 gate。任何上游修訂、退回或技術錯誤依共享環境處理；主聊天不補業務成果或繞過失效結果。
5. 只有環境 completed、必要產物與整體證據齊全時宣告交付。回報規劃及程式位置、run ID、六角色宿主身分、來源版本、實際測試及 review 產物，另列仍須使用者決定或未通過的項目。

狀態 stalled、paused、failed 或 recovery_required 都不能當成功。能力不足、權限／額度拒絕時保留證據，明確停止；不能換成單 agent、API key 或另一個模型介面繼續。
