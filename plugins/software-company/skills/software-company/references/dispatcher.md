# 原生環境調度

本文件由主聊天執行。先讀 [本機介面](../../../scripts/README.md)、[角色共通契約](../../../roles/AGENTS.md) 與 [事件結構](../../../schemas/protocol.schema.json)。介面表、產物 ID、報告精確欄位與停止證據以本機介面為準；以下固定宿主操作順序。

## Preflight

1. 確認目前主聊天的目標 workspace、使用者模式與來源授權，讀取沿路適用的 AGENTS.md。從**本次被載入技能的絕對路徑**回到套件根目錄，確認 scripts/environment.py、roles/registry.json、schemas/protocol.schema.json 都存在；不使用硬編碼的使用者 cache 路徑。
2. 檢查當次工具列表及文件，確認可建立、續接、等待、停止獨立原生 agent，並能回收實際 canonical task name。建立宿主操作對照表，不盲呼叫不存在的工具。T1 曾使用 collaboration.spawn_agent、followup_task、wait_agent、interrupt_agent；這些僅是已測例子，不是所有 App／CLI 的固定 API。缺任一必要能力即停止，記錄 capability_missing，不由主聊天代做角色。
3. 在主聊天核對實際 root thread ID 與根 canonical task name。若當次宿主提供 CODEX_THREAD_ID，可只讀取此單一環境值，不能列出全部環境或讓子 agent 的 thread ID 取代主聊天 root。若無可信 ID 來源，停止並指出缺口，不能自行生成 root 身分。
4. 探索可用 Python interpreter，執行 `python --version` 或等價已解析絕對路徑命令，確認 Python 3.12+；保存實際 interpreter 路徑及版本。helper 不會呼叫模型，不需要 API key。
5. 保存當次 App／CLI 版本與 ChatGPT 訂閱登入方法證據。CLI 可用 `codex --version`、`codex login status`；App 使用同一宿主的登入狀態或外層可信驗收證據。不讀 token／auth 檔，不另開 API key 登入，不覆寫全域 config。CLI sandbox 內 plugin list 可能為空，不能據此否定啟動時已載入的技能；以啟動技能目錄及外層可信安裝／登入證據確認，缺證據就明確停止。
6. 確定來源 scope 是工作區相對 POSIX 明確檔案／目錄，涵蓋必要來源與專案測試，不接受 glob 或 ..。請求、規劃與執行證據放 workspace/.software-company/，不寫入 plugin cache、不先產生業務成果。保存 preflight.json，記錄上述版本、認證方法、路徑、操作對照及實際工具結果，不保存憑證。

驗收尚未安裝的工作區版本時，明確指定本工作區 SKILL.md，保存技能／套件的實際路徑與 hash；不能把舊版安裝快取的執行結果當新版驗收。

## 建立與呼叫環境

在 workspace/.software-company/requests/ 寫 UTF-8 request，再呼叫已解析的 Python 與 helper。每筆 request 及 stdout 原樣保存於目標工作區的本機證據中。下例佔位值必須替換為已確認的路徑、身分及使用者原文；主聊天不能先創作需求 IDs 或 tasks。

```powershell
& $companyPython -X utf8 $companyHelper --request $companyRequestPath
```

```json
{
  "operation": "init",
  "workspace": "<absolute target workspace>",
  "run_id": "<new unused run ID>",
  "mode": "plan",
  "root_thread_id": "<actual root thread ID>",
  "root_task_name": "/root",
  "source_scope": ["projects/example"],
  "requirement": "<user brief verbatim>"
}
```

run_id 使用協定允許的英文識別字，例如 run-日期-短UUID；它是狀態 ID，不是角色證據。Boss 使用 mode=boss；Generate／Review 依模式分支初始化，後接 import_plan／start_review。已知 run 要接續時先 status/recover，不另建同名 run、不重置退回計數或 budget。

```json
{"operation":"pending","workspace":"<workspace>","run_id":"<run ID>"}
```

只選回傳的 pending delivery，每次只處理一筆。保存 role → 實際 host handle 對照；第一版保持單一業務寫入者，不因多 agent 槽位可用就平行啟動業務。

## Claim、待命、綁定

```json
{
  "operation":"claim",
  "workspace":"<workspace>",
  "run_id":"<run ID>",
  "delivery_id":"<pending delivery ID>",
  "expected_task_name":"/root/sc_run5f2a_productmanager"
}
```

新角色的 expected_task_name 使用當次原生工具支援、且未被其他角色／退休 handle 使用的唯一 canonical 名稱；requested_task_name 是 helper 回傳的 leaf。新 run 必須明確指定名稱，例如把 run ID 轉為當次工具允許的字元後使用 `sc_<run-safe-id>_<role>`，不能只依 helper 預設 role.lower()，也不能把本聊天既有同名開發 agent 視為此 run 角色。沿用 handle 須有此 run 的成功 bind 與未退休證據；將該對照連同原生收據存入 run 的 host-bindings.json。尚無 handle 時依當次工具建立獨立角色，若支援 fork_turns=none 可減少無關歷史，稍後必須傳足契約與輸入；不自行換模型。

新宿主的初始訊息只做握手：

```text
你是 <role> 的獨立宿主。現在只回傳 JSON {"phase":"standby"}，等待 bind 後才接收業務。
不得修改檔案、呼叫環境 helper、交辦其他 agent 或開始角色成果。
```

等待原生待命結果，保存實際工具結果與 canonical task name。必須與 claim intent 吻合，再 bind：

```json
{
  "operation":"bind",
  "workspace":"<workspace>",
  "run_id":"<run ID>",
  "attempt_id":"<claimed attempt ID>",
  "root_thread_id":"<actual root thread ID>",
  "canonical_task_name":"<actual canonical child task name>",
  "host_receipt":{"tool":"<native tool name>","result":"<unmodified standby result>"}
}
```

既有宿主接新 attempt 時，也先用其實際身分及已保存的真實 handle 證據 bind，成功後才 followup 業務；不能先派工作再補綁。若新宿主 ID 不吻合或 bind 失敗，停止該宿主並依停止證據流程處理，不能把 intent 冒充 actual ID。主聊天、Engineer、Reviewer 必須不同；其他角色也各有獨立實例，可循序執行以符合槽位上限。

## 傳入業務與回收

bind 成功後，每次業務 native 呼叫前先預留 dispatch intent，再向同一實際宿主傳下列資料，使用本機絕對路徑或原值 JSON，不只給角色名稱：

- 目標 workspace、適用 DOX、此次模式／使用者原文與授權來源 scope。
- claim.role_contract 與本機介面、事件 schema 的實際路徑；要求角色先讀。
- **bind 回傳 context**，包括 schema_version="2"、attempt_id、可信 agent_instance_id、causation_id、input_versions、requirement_ids、import_only；不要沿用尚未 bind、ID 為 null 的 claim.context。
- claim.trigger_event、input_artifacts（immutable 檔案 absolute_path）、task、acceptance、output_directory；QA／Reviewer 另附先前原生測試工具輸出之本機證據位置。
- 要求只做訂閱動作，不交辦其他角色、不呼叫 helper／直接寫 DB；準備回覆及最後提案都只回 JSON，來源及產物符合角色契約。

一般交付第一回合寫成果於 output_directory 後回準備 JSON。完整格式與 QA 三回合流程見本機介面；NO_ACTION／PAUSE／無附件 REJECT 可第一回合直接交完整 envelope。業務 native 呼叫前：

```json
{"operation":"prepare_dispatch","workspace":"<workspace>","run_id":"<run ID>","attempt_id":"<attempt ID>","tool":"<actual native business-call tool>"}
```

保存回傳 dispatch_intent_id／ordinal。只有 prepared 才發起該工具呼叫；同一 attempt 最多一個 open intent，一般角色 2、QA 3 回合。wait/list 只收這筆 intent，不額外預留；open 失聯走 fail 與停止確認，不盲目重叫。待命握手不算業務回合，仍由 claim／bind 保存證據。

每次原生回覆均先核對 message.attempt_id 與 schema_version=2，再連同已預留 intent 原樣記錄：

```json
{
  "operation":"record_turn",
  "workspace":"<workspace>",
  "run_id":"<run ID>",
  "attempt_id":"<attempt ID>",
  "dispatch_intent_id":"<prepared dispatch ID>",
  "message":{"schema_version":"2","attempt_id":"<attempt ID>","phase":"outputs_ready","outputs":[{"artifact_id":"prd","source_path":"<absolute attempt output>/prd.md"}]},
  "tool":"<same prepared business-call tool>",
  "host_receipt":{"result":"<unmodified native result>"}
}
```

message 必須是原生回傳解析後的原值 JSON；host_receipt 保存其原始結果，不能用改寫摘要代替。若呼叫立即回空結果，再由可見 async 完成通知收齊，host_receipt 保留該空原值，另填 async_notification 及 collection_tool；collection_tool 可不同於原 dispatch 工具。當次公開真 native ID 時可填 native_receipt_id 額外跨 attempt 去重，未公開則省略，不能編 UUID 冒充，也不能把私有 state DB／rollout 當正式能力前提。dispatch ID 只證明可信 dispatcher 的先行關聯；沒有公開 native ID 時，原文來源與新鮮度仍由 dispatcher 保證。

例如空 followup 結果與可見 async 回覆分開保存：

```json
{
  "operation":"record_turn",
  "workspace":"<workspace>",
  "run_id":"<run ID>",
  "attempt_id":"<attempt ID>",
  "dispatch_intent_id":"<same prepared dispatch ID>",
  "message":{"schema_version":"2","attempt_id":"<attempt ID>","phase":"source_ready"},
  "tool":"<same prepared native followup tool>",
  "host_receipt":{},
  "collection_tool":"<visible async event source>",
  "async_notification":"<unmodified visible FINAL_ANSWER notification>"
}
```

外來／舊 attempt、已消耗 intent 的衝突收據或 ForeignAttemptError 只保存拒絕證據，不改寫 attempt_id／content 重送，也不 fail 目前新 attempt 或覆寫舊錯誤。對確實屬於目前執行的格式／協定失敗，才走既定 fail 與停止流程。角色超出預留回合上限亦按技術失敗處理，不能主聊天補提案。

收到 outputs_ready／tests_ready 時，逐項使用角色列出的 ID／source_path 執行 stage；Engineer 的 source_ready 使用 stage_source：

```json
{"operation":"stage","workspace":"<workspace>","run_id":"<run ID>","attempt_id":"<attempt ID>","artifact_id":"prd","source_path":"<absolute attempt output>/prd.md"}
```

```json
{"operation":"stage_source","workspace":"<workspace>","run_id":"<run ID>","attempt_id":"<Engineer attempt ID>"}
```

再次 prepare_dispatch 取得下一業務 intent，再把 stage 回傳的正式 refs **原樣**續傳原角色。一般角色此時完成完整 envelope；QA 首先取得 tests ref 後，自己寫報告並回 outputs_ready，再取得 report ref 以完成 TEST_PASSED。event_id 必須 null，宿主身分與 input_versions 使用 bind.context 原值；業務最後回合不再修改已 staged 的產物或來源。主聊天不代算版本／hash、不創作任何 payload，也不將準備回覆當業務事件。

最後 envelope 同樣先 record_turn，再 submit，其中 proposal 就是最後 native message 的同一物件：

```powershell
$companySubmitRequest = @{
    operation = 'submit'
    workspace = $companyWorkspace
    run_id = $companyRunId
    attempt_id = $companyAttemptId
    proposal = $companyNativeMessage
}
[System.IO.File]::WriteAllText(
    $companyRequestPath,
    ($companySubmitRequest | ConvertTo-Json -Depth 100),
    [System.Text.UTF8Encoding]::new($false)
)
& $companyPython -X utf8 $companyHelper --request $companyRequestPath
```

檢查每次 ok 及 result；stage／bind 成功不代表業務完成。submit 可能拒絕 stale input、ownership、hash、來源改動或不完整證據，不得改 business JSON 再湊成功。提交成功後保存 event、artifact refs、attempt、宿主 tuple 與所有原生回合結果，回到 status/pending。業務 lease 在準備、續接及提交期間持續保留。

## 狀態與恢復分支

| 狀態／錯誤 | 調度者動作 |
| --- | --- |
| active 且有 pending | 只按環境待辦繼續。 |
| active 但無 pending | 查 status／recover 的完成、執行中及依賴判定；不能自行發布 RUN_COMPLETED。 |
| awaiting_plan／awaiting_review | 補齊本模式已授權的匯入／範圍輸入；欠缺必要資料才詢問使用者。 |
| paused／stalled | 回報原因及需使用者決定的範圍，不隱性重設 issue、budget 或另建 run 繞過。只有已停止的宿主拒絕 paused 可依下列狹義續行操作恢復。 |
| recovery_required／stop_required | 保留 lease，查 inspect_attempt 與原生實際執行狀態；必須有該 attempt 的停止／隔離或明確 not_started 證據才 confirm_stopped。 |
| failed | 終態；可以停止確認以釋 lease，但不 reclassify/recover 為成功或重新派發。 |
| technical | fail 記錄，再取得可信停止證據；環境最多總計 3 attempts，與業務 REJECT 計數分開。 |
| tool_unavailable／permission_denied／usage_limit | 分類保存原始錯誤、停止確認；環境暫停。缺工具／權限／用量不以另一個模型介面替代。 |
| protocol／corruption | 明確失敗、保存證據，不自動修 JSON、刪 DB 或重寫不可變檔案。 |
| completed | 核對本模式必要產物與最終引用，才出版顯示別名及回報完成。 |

同 root 中斷後先 recover；不確定 attempt 不重派。既有 v1 事實與產物保持原文，不當新提案重送；未完成 v1 先停止確認再新 claim，所有新準備／提案使用 v2 context。具備停止證據的失效角色 handle 可以 retire_role，再 claim **新唯一名稱**並重新待命／bind；保留舊 tuple 歷史。查不到 handle、root 重啟或逾時本身都不是停止證據；新聊天/root 不自動接管既有 run。停止／退休 request 的精確 evidence 欄位見本機介面。

若 usage_limit／tool_unavailable／permission_denied 已經 fail→原生停止→confirm_stopped 而暫停，使用者之後明確說「繼續」，仍不得重分類舊錯誤或另建 run。保存使用者原文與真實宿主解除／重試授權結果；原角色可只做 standby 探測，尚不能做業務。依 [本機介面](../../../scripts/README.md) 的完整 resume_host_pause request 範例，傳原 attempt_id、同 root、唯一 request_id 與 evidence。helper 通過全部來源／輸入／停止／上限檢查後，回 resumed 或冪等 duplicate；接著只按原 run 的 pending→claim **新 attempt**→bind→業務流程，不直接續做已停止 attempt。來源變更、一般業務 PAUSE、failed、任一 cap 或不確定執行均不得用此入口繞過。

## 出版與最終回報

本機介面定義的 JSON 報告是驗收權威。使用 test-report.json／review.json，不能為相容舊名稱把 JSON 偽裝成 Markdown，也不能由主聊天重寫業務報告。三份人讀規劃仍為 UTF-8 Markdown。

run completed 後，以 export 匯出新 JSONL 路徑。只從最後 RUN_COMPLETED.input_versions 取得目前有效集合，在歷史 event.payload.artifact_refs 中以 artifact_id、version、sha256 **完全相符**查找不可變檔案。根據已通過 PLAN_VALIDATED 的同一 plan reference，取對應 PLAN_READY.payload.content 作 plan-manifest.json；純機械擷取 requirement_ids/tasks，不從人讀文自由重建。

需要人讀別名時，複製已提交檔案的原始 bytes：prd→prd.md、architecture→system-design.md、plan→task-list.md，及已驗收的 JSON 報告。預設規劃在 `.software-company/plans/<run-id>/`，報告在該 run/reports/；使用者指定其他位置時先確認沒有覆蓋不相關資料、沒有活躍 attempt，且不把規劃／請求納入來源 scope。保留 artifacts.json 對照 alias、原檔、event ID、版本與 hash，複製後重新比對 hash；別名不是新的權威版本。

回覆使用者：模式與 run 狀態、產物可讀路徑、實際角色宿主 tuple、目前來源版本、實測命令與未通過／跳過／阻擋項目。Review findings 與產品通過分開報告；Plan 明示已停止規劃，Boss／Generate 明示是否完成最新來源的 run-final gate。
