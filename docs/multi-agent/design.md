# 事件驅動多 agent 設計

狀態：T1–T6 通過，0.6.0 本機發行包完成。產品範圍與來源見 [decision.md](decision.md)，執行順序見 [handoff.md](handoff.md)。本文件為 R1–R6 的設計來源。

## 分層與責任

1. **Plugin**：保留五個入口，封裝角色契約、協定及本機狀態輔助程式。
2. **Environment Dispatcher**：主聊天中的調度者。讀取環境選出的待辦、呼叫原生 subagent、等待結果、提交驗證、處理使用者決策。角色的業務成果由子 agent 產生。
3. **Shared Environment**：持久事件、訂閱與執行狀態、產物版本。以程式決定合法轉移、工作資格、去重、重試上限與完成條件，不依賴 LLM 自述。
4. **Role Agent**：依 Observe → Think → Act 處理明確的事件及輸入版本，回傳 JSON envelope。只在自己的動作範圍產出，不直接呼叫其他角色交辦。
5. **Codex Host**：執行模型、工具、權限與原生子 agent 管理。角色契約不是 OS 安全隔離；寫入平行度第一版設為單一業務寫入者。

主聊天可以向使用者提供進度與最終報告；角色的最終回傳只允許 JSON。宿主工具呼叫與執行紀錄不套用「只能 JSON」限制。

## 名詞

| 名詞 | 定義 |
| --- | --- |
| Run | 一次有模式、範圍與停止條件的流程執行。 |
| Event | 已提交、不可覆寫的業務事實或控制事實。 |
| Delivery | 某事件對某訂閱者／工作項目的處理實例。 |
| Attempt | 一次實際 agent 執行，失敗後重試產生新 attempt。 |
| Artifact | 被事件引用的已完成產物及其不可變版本。 |
| Issue | 可跨修訂識別的同一缺陷或退回原因。 |
| Wake | 調度者為匹配的 delivery 啟動或恢復角色工作；非永久背景模型程序。 |

## 角色與事件

下表是第一版業務路由；`*_REJECTED` 的 issue 必須指出被退回的產物與責任領域，環境只交付給合法訂閱者。

| Role | Subscribe | Action | Publish |
| --- | --- | --- | --- |
| ProductManager | REQUIREMENT_SUBMITTED、PRD_REJECTED | 撰寫或修正 PRD | PRD_READY、HUMAN_INTERVENTION_NEEDED |
| Architect | PRD_READY、ARCH_REJECTED | 驗證需求可設計性、設計或修正架構 | ARCH_READY、PRD_REJECTED、HUMAN_INTERVENTION_NEEDED |
| ProjectManager | ARCH_READY、PLAN_REJECTED、PLAN_IMPORT_REQUESTED | 拆解任務與驗收、修正計畫；Generate 可狹義轉換既有計畫 | PLAN_READY、PRD_REJECTED、ARCH_REJECTED、HUMAN_INTERVENTION_NEEDED |
| Engineer | IMPLEMENTATION_REQUESTED、CODE_REJECTED | 依指定任務實作與修正 | CODE_READY、PRD_REJECTED、ARCH_REJECTED、PLAN_REJECTED、HUMAN_INTERVENTION_NEEDED |
| QA | CODE_READY | 驗證需求、撰寫或執行必要測試、記錄證據 | TEST_PASSED、CODE_REJECTED、PRD_REJECTED、ARCH_REJECTED、PLAN_REJECTED、HUMAN_INTERVENTION_NEEDED |
| Reviewer | PLAN_READY、REVIEW_REQUESTED | 獨立核對規劃，或審查指定版本的程式與測試證據 | PLAN_VALIDATED、REVIEW_PASSED、PRD_REJECTED、ARCH_REJECTED、PLAN_REJECTED、CODE_REJECTED、HUMAN_INTERVENTION_NEEDED |

Reviewer 對 `PLAN_READY` 執行規劃檢查；對 `REVIEW_REQUESTED` 執行實作審查。每個角色在 run 中有獨立 agent instance；Engineer 與 Reviewer 必須不同，主 agent 不代做缺席角色。角色可依訂閱再次被啟動，不要求六個角色同時佔用執行槽位。實際續接能力與工具名稱由 T1 確認。

`PLAN_READY` 的 `payload.content.tasks` 是非空陣列。每項必填 `work_item_id`、`dependencies`、`requirement_ids`、`scope`、`expected_outputs`、`acceptance`；後五項為字串陣列，只有 `dependencies` 可空。任務 ID、依賴不得重複，依賴須存在且無循環。環境據此安排任務及驗證必要成果；不從 Markdown 自由猜測工作項目。Generate 匯入既有三份計畫時，若缺此機器可讀交接，由獨立 ProjectManager 轉換並交 Reviewer 驗證，不能由主聊天代寫。

機器 `tasks` 僅列 Engineer 可執行的交付工作。`task-list.md` 另明列必要 QA／Review 與各項 acceptance 的對應，標記為環境固定 gate，不能漏掉或當成 Engineer 任務。`payload.content.requirement_ids` 為非空且唯一的完整 PRD 需求集合；ProductManager 定義，其他角色與環境提供的目前 PRD 集合比對。

PRD 尚未定義時，初始控制事件可使用空需求集合；可信 bootstrap context 中的 ProductManager 或 import-only ProjectManager 亦可用空集合回 PAUSE／NO_ACTION，不為通過格式驗證而捏造需求 ID。任何 READY 交付及已有 PRD 的下游回傳仍須非空且符合目前集合。

Generate 的 `PLAN_IMPORT_REQUESTED` 僅由 Environment 在三份原始計畫均已匯入不可變版本、但缺機器 manifest 時發布，只有 ProjectManager 訂閱。它只能把原文的需求 ID、任務、依賴、scope 與 acceptance 轉成 manifest，發布 PLAN_READY 或 HUMAN_INTERVENTION_NEEDED；不改原始三份文件。若環境尚無結構化需求 ID，只有這個可信 import-only context 可由 ProjectManager 提取；提取結果仍須 Reviewer 對原文核對。PLAN_REJECTED 僅修正轉換，不授權重寫需求／架構。其他模式拒絕此控制事件；已有完整 manifest 可沿用直接匯入 PLAN_READY 的路徑。缺原始文件立即停止；無法可靠轉換或需改產品決策時暫停，不由主聊天補寫。

Review-only 模式的 Reviewer 僅寫審查報告，不發布可自動啟動修正的退回事件；以 REVIEW_PASSED 或 REVIEW_FINDINGS_RECORDED 結束該模式。退回協定僅在模式授權修正時啟用。

Review 沒有 PRD 時，以固定 `review-scope` 識別原始使用者審查範圍，start_review 的 scope_description 保存其原文。這是環境的範圍引用，不是主聊天創作的產品需求；報告須明示無計畫的覆蓋限制，不產生 PRD 或任務。

## 模式與完成條件

| Mode | 初始事件與輸入 | 環境允許的後續工作 | 完成條件 |
| --- | --- | --- | --- |
| Plan | REQUIREMENT_SUBMITTED | PM → Architect → ProjectManager → Reviewer；可退回 | 最新且相互一致的三份規劃文件有 PLAN_VALIDATED；不發布 IMPLEMENTATION_REQUESTED。 |
| Generate | 已有且完整的計畫；環境匯入產物版本並請 Reviewer 驗證 | 驗證後由環境發布 IMPLEMENTATION_REQUESTED，依任務前置條件實作、QA、Reviewer | 所有必要任務、測試及最終審查均對應目前有效版本。缺計畫時停止並回報欠缺內容。 |
| Review | REVIEW_REQUESTED；明確範圍、輸入版本、可選計畫 | 僅 Reviewer；可讀取現有測試證據與執行授權內檢查 | 審查報告完成；可以有發現，不代表被審查產品合格，也不自動修正。 |
| Boss | REQUIREMENT_SUBMITTED | Plan 全流程後自動發布 IMPLEMENTATION_REQUESTED，再接 Generate | 規劃、所有必要實作、測試及最終審查完成，無未解決阻擋問題。 |

環境在每個 CODE_READY 後先交 QA；只有該版本 TEST_PASSED 才產生 REVIEW_REQUESTED。第一次採循序處理，避免 Reviewer 在 QA 尚未完成時宣告通過。子任務可逐項測試；run 完成前必須有涵蓋最終有效產物集合的整體測試及審查證據。任何測試跳過／阻擋必須列出；必要驗收缺漏不能宣告成功。

QA 對被測來源版本唯讀；必要的新測試可先寫入自己的 attempt 產物目錄。TEST_PASSED 同時引用來源版本、實際執行的測試產物與報告。需要修改專案測試或將測試納入交付時，QA 以 CODE_REJECTED 交 Engineer 整合，再對新 CODE_READY 重測。提交 PASS 前重新核對來源集合；不得把已變更的來源自動替換成原測試輸入。狀態資料與工具暫存的排除由環境契約決定，角色不能自行忽略意外改動。

上游修訂使相依產物與通過結果失效。環境需重新排入受影響的下游工作，不因舊的 PLAN_VALIDATED／TEST_PASSED／REVIEW_PASSED 仍存在而跳過。Generate 遇到超出已授權範圍的需求變更，轉人工決策。

實作交付與目前來源的驗收資格分開保存：某任務在歷史來源快照通過後可標記 delivered；後續合法任務建立新來源快照時，舊 PASS 只批准舊快照，不自動把所有 delivered 任務退回重實作。來源快照的 parent 是歷史 lineage，不是要求前版持續為 latest 的依賴。規劃上游版本改變仍會使相依交付工作失效；明確 CODE_REJECTED 則啟動指定修正。

全部交付任務 delivered 後，環境以最新 CODE_READY 排入保留的 `run-final` 整體 QA delivery，再依 TEST_PASSED 交 Reviewer。此 gate 覆蓋完整來源集合與全部必要 acceptance；它不屬於使用者機器 tasks。修正產生新版來源後必須重跑整體 QA 與 Review，不能沿用舊版通過。只有目前來源的完整 gate 通過、無未解決 issue 或執行中 attempt，才可完成。

## 角色回傳與事件 envelope

角色回傳提案，由環境配置正式事件 ID、驗證、提交；正式事件不以模型宣稱的身分欄位作為執行證據。JSON Schema 與純協定驗證已在 T2 建立，持久提交由 T3 落實。

建立新宿主 agent 時先待命，取得實際身分並成功 bind 後，才傳入可信業務 context；bind 失敗須先停止該宿主執行，不得繼續工作。這個建立／綁定握手不提交業務事件。

每個綁定後的原生回傳必須攜帶環境提供的 `attempt_id`，包括準備訊息及最終 envelope；可信 context 同時提供目前 schema_version。新提案協定升為版本 `2`，正式業務事件保留其 producer attempt 關聯，Environment 控制事件不冒充角色 attempt。重試即使沿用相同角色、delivery、handle 與輸入版本，attempt_id 仍不同；舊／外來 attempt 的回覆或已用原生收據只能拒絕，不能批准、重寫或終止目前新 attempt。

每次綁定後的業務呼叫前，環境先持久建立 dispatch intent，綁定 attempt、root、role、實際 handle、工具與回合序號，並預留回合；同一 attempt 最多一筆 open intent。收據消耗此 intent 一次，包含原生工具原始結果與可見的非同步完成通知；完全相同的重送才可冪等，跨 attempt／intent 或改訊息重送均無副作用拒絕。open intent 失聯時不能盲目另呼叫，仍需 fail 與停止確認。

dispatch ID 是可信調度者的先行關聯，不冒充宿主提供的 ID，也不從 message hash 或模型事後生成 nonce 得出。當次宿主若公開真實 call_id／receipt identity，再以 root、tool、該識別做額外跨 attempt 去重；沒有公開 ID 時仍依唯一 dispatcher 保存真實工具來源及原文，helper 不宣稱能獨立證明原文新鮮度。私有 rollout／state DB 僅可作版本限定的本機驗收稽核，不是正式技能依賴。既有收據原文不改，識別有歧義時不猜測或重用。

既有實驗版 `schema_version: 1` 已提交事實只讀保留，不能當新提案重送；目前 App run 的既有 PRD／架構與事件由合法 helper 讀取並保留原文，不改寫其歷史。新回合一律使用新 context 與版本 `2`。stopped／completed 等終態的晚到或衝突請求不得改寫原錯誤、復活舊 attempt，或破壞其他執行中的 attempt／lease；completed 同一已提交結果的冪等讀取仍保留。

綁定後，同一 attempt 可包含有界的準備與提案回合：角色先寫入自己的 output 目錄，回傳 JSON `outputs_ready`（Engineer 為 `source_ready`）；調度者僅呼叫 stage／stage_source，再將環境產生的正式引用原樣續傳給原角色，由該角色回傳完整 envelope。QA 可先交 `tests_ready`，取得測試引用後撰寫實測報告，再取得報告引用並回傳 envelope。準備回傳不是業務事件，不可提交為完成；正常角色最多兩個業務回合，QA 最多三個，超出即按技術性失敗處理。attempt 與 lease 全程保留，每回合保存原生結果。調度者不猜版本／hash，也不代填或修改業務 decision、content、reasoning。

```json
{
  "schema_version": "2",
  "run_id": "run-001",
  "attempt_id": "attempt-001",
  "event_id": "evt-002",
  "causation_id": "evt-001",
  "work_item_id": "plan-main",
  "issue_id": null,
  "agent_role": "Architect",
  "agent_instance_id": "host-assigned-id",
  "triggered_by_event": "PRD_READY",
  "think_decision": "PROCEED",
  "reasoning": "需求完整，驗收條件可追蹤。",
  "publish_event": "ARCH_READY",
  "input_versions": [{"artifact_id": "prd", "version": 1, "sha256": "<sha256>"}],
  "payload": {
    "summary": "完成系統設計。",
    "content": {"requirement_ids": ["R1"]},
    "artifact_refs": [{"artifact_id": "architecture", "path": "artifacts/architecture/v1.md", "version": 1, "sha256": "<sha256>"}],
    "target_fix_instructions": null
  }
}
```

- `think_decision` 僅接受 PROCEED、REJECT、PAUSE、NO_ACTION；reasoning 是不超過 50 字的決策摘要，不要求完整思考過程。
- NO_ACTION 使用 `publish_event: null`，僅記錄 delivery 結果，不產生業務廣播。
- REJECT 必須有 `issue_id` 與結構化修正清單，至少包含受影響 artifact、requirement、問題與驗收方式；否則驗證失敗。
- PAUSE 發布 HUMAN_INTERVENTION_NEEDED；正常完成由環境發布 RUN_COMPLETED，不能用人工介入代替完成。
- 全文與程式放在產物檔案；事件攜帶版本化引用及必要結構化摘要。任何顯示用的最新文件必須可追溯到已提交版本。
- `schema_version`、事件、角色、輸入版本、產物範圍與檔案 hash 都經程式驗證。未知事件或非法轉移不得進入業務事件流。

## 最小持久狀態與一致性

採 Python 標準函式庫實作，延續現有測試環境；T1 兩端已確認 Python 3.12.3。狀態資料庫採 SQLite，利用交易管理事件、deliveries、attempts、issues、artifact versions 與 run 狀態；需要閱讀／匯出時才產生 JSONL。第一版僅調度者持有寫入權，不建立資料庫與 JSONL 兩份權威來源。

每個 run 使用磁碟資料庫，另以同工作區 `.software-company/workspace.sqlite` 保存跨 run 的寫入資格；透過 ATTACH 與同一交易管理。此多資料庫提交使用 rollback journal（DELETE）與 FULL 同步，不使用記憶體主庫或 WAL。這是 [SQLite ATTACH 跨資料庫原子性](https://www.sqlite.org/lang_attach.html) 的前提；檔案快照仍依前述獨立提交規則處理。

run 資料放在目標專案 `.software-company/runs/<run-id>/`，不放安裝快取；至少包含資料庫、版本化 artifacts、attempt 結果與驗收報告。原始碼仍寫在授權的專案位置；CODE_READY 必須綁定檔案清單與內容 hash，或等價可重建的版本快照。版本化產物寫完後才在同一邏輯提交中發布引用事件；啟動恢復時清查孤立檔案與未完成 attempt。

CODE_READY 的程式快照須涵蓋該次授權來源範圍內的完整檔案集合，能辨識新增、修改及刪除；整體 QA 與 Reviewer 綁定同一集合。事件資料庫與驗收暫存不屬於被測程式集合。SQLite 與檔案系統沒有共同交易：先寫妥不可變版本，再提交資料庫引用；提交失敗可留下孤檔，恢復時隔離，不得讓資料庫指向未完成檔案。

- Delivery 去重鍵至少包含 run、event、subscriber、work item；同一事件可交給多位訂閱者，每位只完成一次。
- 同一工作區跨 run 亦維持單一業務寫入者；未確認停止的 attempt 保留寫入資格，避免另一個 run 繞過限制。
- 先 claim 再執行，記錄 actual host agent ID、attempt ID、輸入版本及狀態。租約逾時不能直接假設 agent 已停止；確認停止或隔離後才重試，避免雙重寫入。
- T1 宿主身分為 canonical task name，須與 root thread ID 合併識別；不同 root 下相同 task name 不是同一 agent。先 claim、再建立宿主角色、最後綁定身分；中斷在建立與綁定之間的 unbound attempt 同樣需要停止確認。
- 保存不可變的宿主 tuple→role 歷史及各角色目前 active handle。宿主 handle 不保證跨程序存活；只有舊執行已確認停止／隔離，或相關 attempts 均完成且有不可續接證據時，才可顯式退休 handle，再為同角色建立新唯一 task name。舊 handle 永不轉給其他角色，遲到結果不能批准新 attempt。
- 恢復維持原主聊天 root thread ID；新聊天不自動接管舊 run，不提供跨 root 的隱性身分轉移。
- unbound attempt 的停止證據須與該 attempt 的可信 spawn 紀錄或明確未啟動證據關聯，並驗證 root、子 agent namespace 及歷史角色歸屬；不能拿另一角色或主聊天的停止結果釋放 lease。handle 查不到、租約逾時或 root 重啟本身均不構成停止／未啟動證據。
- 語義為可重送交付加冪等提交，不宣稱模型與外部副作用 exactly-once。崩潰後不得盲目重跑不可逆動作。
- 同一 issue 的退回按工作項目累計，**第 3 次退回**提交暫停狀態與 HUMAN_INTERVENTION_NEEDED，且不再排入第 4 次自動修正。Agent 不能自行重置計數；新修訂仍保留同一未解決 issue。
- 預設技術性失敗最多重試 2 次（總計 3 attempts）；同一缺陷不能藉新 issue 名稱規避，環境保存 issue 關聯。另設可配置的 run 總量上限，初始建議 100 個角色 attempts，達限暫停而非成功。
- 工具不可用、訂閱額度、權限核准與無人訂閱事件有不同錯誤分類。需要人決策用 HUMAN_INTERVENTION_NEEDED；無法恢復的環境／協定錯誤用 RUN_FAILED。
- 宿主類暫停在限制解除或使用者明確授權重新嘗試後，可由 `resume_host_pause` 恢復原 run：僅限 usage_limit／tool_unavailable／permission_denied，必須同 root、指定 attempt 已有有效停止確認、沒有其他不確定 attempt 或工作區 lease，且輸入版本、不可變產物與來源集合未變。保存使用者續行與宿主證據；這不保證下一次宿主呼叫一定成功。
- 此恢復操作以同一交易記錄 Environment→Environment 的 RUN_RESUMED（不直接派角色）及 append-only 決策稽核，只將指定 failed delivery 重排 pending，讓正常 claim 建立新 attempt。舊 attempt、錯誤分類、issue／退回／重試計數、總預算及宿主歷史全部保留；相同證據重送冪等，衝突重送拒絕。
- failed／completed、第三次業務退回、一般業務 PAUSE、重試或總預算耗盡均不能用此入口恢復；來源或授權改變時仍需明確處置，不自動接受未驗證改動。現有開發中資料庫以合法 helper 操作新增必要稽核結構，不直接改寫既有業務資料。
- 無待辦不等於完成。先檢查必要成果、未解決 issues、執行中工作與未滿足依賴；無法前進且不符合完成條件時報告停滯原因。

## 宿主適配與相容性

只依賴官方支援及當次可呼叫能力。主聊天讀取共享環境選出的 delivery，再呼叫原生 subagent；Python 程式不能直接呼叫本聊天的工具。保留適配責任邊界，但第一版不預建多種後端框架。

Plugin 的角色文件由調度 skill 明確傳入，不能假設安裝後自動註冊成 `.codex/agents/*.toml`。若採用原生 custom agents，必須在 T1 驗證載入與安裝路徑，不自動覆寫使用者全域設定。不要將本次聊天的工具名稱硬編碼成通用 Codex API。

兩端需檢查：訂閱登入、plugin 探索、subagent 建立／續接／等待／停止能力、實際身分證據、本機程式執行及工作區權限。登入狀態僅回報認證方法，不讀取或保存 token。必要能力缺少時停止；不能隱性改成單 agent、API key 或不同產品介面。

角色共享父層權限；「只讀 Reviewer」先作角色與寫入檢查契約，不宣稱獨立 OS sandbox。Reviewer 發現需修改時發布結果，由合法角色處理。第一版同一時間只允許一位 agent 修改共用業務檔案，後續若增加並行寫入才設計隔離與合併。

## 檔案配置與實作界線

T2 已在既有 `plugins/software-company/` 建立 `roles/`、`schemas/`、`scripts/protocol.py` 及其 DOX，T3 新增 `scripts/environment.py`、操作文件與共享環境測試。共用技能引用與宿主調度由 T4 接上，T5 驗證雙端真實執行；封裝維持精確白名單。

不新增模型後端、MCP 設定或 hooks；發行包留待 T6。實作依 [handoff.md](handoff.md) 分階段驗證。
