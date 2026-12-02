# Delivery

## Generate

使用者已授權實作時，定位指定或本聊天已確定的 prd.md、system-design.md、task-list.md。三份均須在目標 workspace；缺少或計畫有歧義就停止並列出欠缺輸入。主聊天只定位原文，不自行補寫計畫。

依 [調度流程](dispatcher.md) 建立 `mode: generate`。呼叫 `import_plan`，paths 的 prd、architecture、plan 分別指向三份原文。

- 有與這三份文件可追溯的完整機器 manifest：將其中 requirement_ids、tasks 原值送入 import_plan；環境直接交 Reviewer。manifest 必須來自既有已提交 ProjectManager 成果，不由主聊天創作。
- 只有原文：不填 requirement_ids／tasks，環境持久發布 PLAN_IMPORT_REQUESTED，獨立 ProjectManager 只做 import-only 提取，不能改原始文件、需求或架構；再交 Reviewer 對原文驗證。無法可靠提取或需要產品決策時 PAUSE。

只有 PLAN_VALIDATED 提交後，環境才依 DAG 排 Engineer → QA → Reviewer。主聊天不自行排列額外角色、不從任務清單猜下一個事件。Engineer 僅改任務 scope；QA 與 Reviewer 對來源唯讀。每個任務的歷史 delivered 狀態與目前來源驗收分開，舊 PASS 不批准新版本。

全部任務 delivered 後，仍須環境保留的 `run-final` 整體 QA／Review 覆蓋最新完整來源及全部 acceptance。不能因逐項通過、沒有待辦或角色自述「完成」就停止。超出已授權需求／架構的變更交人工決策；不由主聊天直接修計畫。

## Testing

測試由獨立 QA 執行。先讀目前 code snapshot 與 claim acceptance，在自己的 attempt/output 產出實際測試程序或不可變測試清單，保存實際命令與輸出；不能交未執行範本。依 tests_ready → 正式 tests ref → 報告 outputs_ready → 正式 report ref → TEST_PASSED envelope 的最多三回合流程。

報告欄位與 artifact_ids 以 [本機介面](../../../scripts/README.md) 為準。skipped、blocked 或必要 acceptance 缺漏不能發布 PASS；以 CODE_REJECTED 或 HUMAN_INTERVENTION_NEEDED 表達結果。需要新增或修改專案內測試時，由 QA 發 test-proposal 交 Engineer 整合，新的 CODE_READY 重新測試。主聊天不自行補測試或修程式。

## Review

Review-only 建立 `mode: review`，source_scope 指向明確審查範圍，再呼叫 start_review。scope_description 原樣保存使用者的審查原文；有計畫時沿用其 requirement_ids，沒有 PRD 時使用固定 `review-scope` 作控制用的範圍引用，不宣稱它是 PRD 需求、不建立 PRD 或 tasks。把使用者原文、現有計畫與實測證據位置交給唯一獨立 Reviewer。

Reviewer 審查指定來源及證據，回報嚴重度、檔案與行號、已知需求及可執行修正；無計畫時明列 coverage 限制。只寫 `review:<work_item_id>` 產物，不改來源、不啟動 Engineer，不發布可自動修正的 REJECT。以 REVIEW_PASSED 或 REVIEW_FINDINGS_RECORDED 完成本模式；findings 表示審查完成，並不代表產品通過驗收。

Generate／Boss 中的 Reviewer 仍使用同一獨立角色，但由環境在 TEST_PASSED 後安排實作審查；發現問題交事件退回，不由 Reviewer 自行修改。主聊天只按 [調度流程](dispatcher.md) 原樣回收、提交與報告。
