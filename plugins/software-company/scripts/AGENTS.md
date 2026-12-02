# Purpose

- 管理不呼叫模型的本機協定與狀態輔助程式。

# Ownership

- `protocol.py` 管理 envelope、可信 attempt 比對、路由、任務 manifest 與完成條件的純函式。
- `environment.py` 管理 SQLite 共享環境與 JSON request-file CLI；操作細節見 [README.md](README.md)。

# Local Contracts

- 僅使用 Python 標準函式庫；不讀登入憑證，不呼叫模型 API 或啟動宿主 agent。
- `AttemptContext` 由環境的 claimed delivery 與宿主實際回傳建立，不能從模型提案複製。
- `AttemptContext.requirement_ids` 來自目前 PRD，供非 ProductManager 角色核對完整需求集合。
- REJECT 通常不帶產物；唯一例外是 registry 宣告的 QA CODE_REJECTED，可攜一份 `test-proposal:<work_item_id>` 測試提案。環境仍須驗證 ownership、路徑及 hash。
- `validate_proposal` 驗證提案；`prepare_event` 配置環境提供的 event_id，NO_ACTION 回傳 None。
- `validate_environment_event` 驗證控制事件；`validate_transition`、`subscribers` 依 registry 驗證 producer 與模式。
- `can_complete` 只接受目前有效版本的可信證據。空待辦、PAUSE、舊版本通過皆不等於完成。
- 每個 run 使用磁碟 SQLite，ATTACH 工作區 lease 資料庫；兩者使用 DELETE journal／FULL 同步，事件與已提交產物不可覆寫。
- claim 先保存 spawn intent 與 lease，原生宿主待命後 bind 實際身分，再交業務。v2 context／所有準備及提案帶 attempt_id；Environment 控制事件 attempt_id=null，v1 歷史只讀。
- 每次業務 native 呼叫前 prepare_dispatch 預留 intent 與回合，一般角色最多 2、QA 3 回合，每 attempt 最多一 open；wait/list 只收同一 intent。record_turn 消耗它一次，保留原呼叫結果與可見 async 通知，完全相同才冪等。
- dispatch ID 是可信調度者的先行關聯，不冒充 native ID。公開 native ID 額外跨 attempt 去重；未公開時不依賴私有 state DB／rollout，原文來源由 dispatcher 負責。
- dispatch／收據遷移只新增 sidecar，原 event／context／turn 不重寫。stopped／completed 的晚到或衝突回覆、外來 attempt／intent 拒絕無副作用；completed 原結果 digest 保留冪等讀取。只有真正 running 且持 lease 的目前 attempt 的協定錯誤可進 failure 分支。
- 同工作區跨 run 只允許一個業務 attempt。未確認停止的 claimed／running attempt 不重派；failed 不可藉錯誤重分類或 recover 復活。
- 宿主歷史 tuple→role 保留，active handle 只能有證據且無不確定 attempt 時顯式退休，新 handle 使用新唯一名稱。同 root 恢復受支援，新聊天/root 不自動接管既有 run。
- 來源版本涵蓋授權完整集合及增刪，QA／Reviewer 對來源唯讀。來源 lineage 不使已 delivered 任務自動重做；規劃修訂使下游失效，完成須最新來源的 run-final QA／Review。
- Generate 缺機器 manifest 時，持久 PLAN_IMPORT_REQUESTED 只交 ProjectManager 狹義轉換原始計畫；不得由主聊天補寫。
- resume_host_pause 只恢復同 root、已停止且證據完整的 usage_limit／tool_unavailable／permission_denied 暫停；使用者明確續行與宿主證據必須保存。來源、輸入、lease 或任何上限不符即拒絕，不修改既有錯誤與計數。
- 宿主恢復稽核表由合法 helper 操作在交易內按需新增，append-only 記錄 RUN_RESUMED 與請求，舊 DB 不重寫業務歷史。相同 request/evidence 冪等，衝突拒絕。

# Work Guidance

- 測試載入時停用 bytecode 寫入，維持正式套件精確檔案白名單。

# Verification

- 根目錄 `python -X utf8 -m unittest discover -s tests -v`。

# Child DOX Index

- 無。
