# Plan

本模式只授權規劃。主聊天讀 [調度流程](dispatcher.md) 後，以 `mode: plan`、使用者原始 brief 建立 run；source_scope 指向預定實作範圍，Plan 角色不修改來源。若未指定位置，使用工作區內尚未使用的專案子目錄，並回報此可逆假設；規劃資料預設放 `.software-company/plans/<run-id>/`。

環境依持久事件安排 ProductManager → Architect → ProjectManager → Reviewer，必要時退回合法責任角色。主聊天只交付輸入與回收結果，不自行撰寫、修正或審查三份文件。

| 獨立角色 | 版本產物／人讀別名 | 必要內容 |
| --- | --- | --- |
| ProductManager | prd／prd.md | 使用者成果、範圍、假設、穩定 requirement_ids、優先順序與可觀察驗收。 |
| Architect | architecture／system-design.md | 實作方式、責任與介面、失敗處理、需求 ID 對應及驗證方法。 |
| ProjectManager | plan／task-list.md | Engineer 任務、scope、expected_outputs、DAG、需求對應與 acceptance；另明列固定 QA／Review gates。 |
| Reviewer | review:plan-main／review.json | 獨立核對三份目前版本、需求完整覆蓋、任務 manifest 及原始 brief。 |

ProjectManager 的 `PLAN_READY.payload.content` 必須包含完整 requirement_ids 與機器 tasks，與人讀 task-list 一致；tasks 只列 Engineer 交付工作，不把 QA／Reviewer 當 Engineer 任務。結構與保留名稱依 [本機介面](../../../scripts/README.md)，主聊天不得從 Markdown 猜測或代造 manifest。

初始 brief 尚無需求 ID 時交 ProductManager 定義；需要決策可先 PAUSE，不能為格式捏造需求。一般可逆假設由角色寫入 PRD。Reviewer 發現問題時以合法 REJECT 退回，由環境保存同 issue 計數；第三次退回強制暫停。

只在 `PLAN_VALIDATED` 已提交、環境 status 為 completed，且其 input_versions 指向目前三份一致規劃時完成 Plan。按 dispatcher 的純機械出版步驟建立三份 Markdown 別名、manifest 與 provenance，回報供之後 Generate 使用的位置。停止在這裡，不發布 IMPLEMENTATION_REQUESTED、不啟動 Engineer；之後使用者授權實作才建立 Generate run。
