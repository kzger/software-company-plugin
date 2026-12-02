# 本機共享環境操作契約

`environment.py` 只管理狀態，不啟動模型或原生 agent。所有命令由主聊天調度者執行；角色只修改授權來源及自己的 attempt 產物。共用技能引用本介面執行調度，實際雙端整合能力以相應驗收證據為準。

```powershell
python -X utf8 "<plugin>/scripts/environment.py" --request "<workspace>/.software-company/requests/request.json"
```

request 使用 UTF-8 JSON。每筆必填 `operation`、`workspace`（絕對路徑）、`run_id`；其餘欄位如下。stdout 為一筆 UTF-8 JSON，成功為 `{"ok":true,"result":...}`，錯誤為 `{"ok":false,"error":...,"message":...}` 並回傳 exit code 1。業務暫停、等待輸入或失敗可出現在成功執行命令的 `result.status`，調度者必須檢查它，不能只檢查 exit code。

| operation | 額外輸入 | 結果／用途 |
| --- | --- | --- |
| init | mode、root_thread_id、source_scope；Plan/Boss 另需 requirement；可選 root_task_name、max_attempts | 建立新 run，不覆寫既有 run。mode 為 plan/generate/review/boss。預設根 task 為 /root，attempt 總量 100。 |
| status | 無 | run 狀態、pending、attempt 身分與錯誤、work_items、issues。 |
| pending | 無 | 依建立順序列出待辦。 |
| claim | delivery_id；可選 expected_task_name | 先取得跨 run lease 與 attempt，保存預期 canonical 子 agent 名稱。回傳 requested_task_name（leaf）、context、trigger_event、input_artifacts（含 absolute_path）、task、acceptance、output_directory。預期名稱僅為 spawn intent，尚非實際宿主證據。 |
| bind | attempt_id、root_thread_id、canonical_task_name、host_receipt | 用實際宿主回傳綁定；host_receipt 保存原生待命握手／續接工具結果。回傳已綁定 context。 |
| prepare_dispatch | attempt_id、tool | 每次業務 native 呼叫前持久預留 dispatch_intent_id 與回合；綁定 attempt/root/role/handle/tool/ordinal，每 attempt 最多一個 open。普通角色最多 2 回合，QA 3 回合。 |
| record_turn | attempt_id、dispatch_intent_id、message、tool、host_receipt；可選 collection_tool、async_notification、native_receipt_id | 消耗已預留 intent，保存原生 message／呼叫結果／非同步通知。tool 必須為原 dispatch 工具，collection_tool 可不同；完全相同重送冪等，衝突／跨 attempt 拒絕無副作用。 |
| stage | attempt_id、artifact_id、source_path | 從該 attempt/output 複製產物為不可變版本，回傳正式 artifact reference。source_path 為絕對路徑。 |
| stage_source | attempt_id | Engineer 完整來源快照，包含內容 blobs、新增／修改／刪除與歷史 parent_source；回傳 code 的正式 reference。 |
| submit | attempt_id、proposal | 驗證後在同一交易提交產物、事件、delivery、attempt 與後續待辦。proposal 必須完全等於最後 record_turn 的原生提案；相同 attempt/result 重送冪等，衝突結果拒絕。 |
| fail | attempt_id、error_class、message | 保存技術錯誤，要求停止確認，保留 lease。error_class 為 technical/tool_unavailable/permission_denied/usage_limit/protocol/corruption。 |
| confirm_stopped | attempt_id、evidence | 以可信宿主停止或隔離證據釋放 lease；只有 technical 可自動重試，最多總計 3 attempts。其他宿主拒絕分類暫停，protocol/corruption 失敗。 |
| resume_host_pause | attempt_id、root_thread_id、request_id、evidence | 使用者明確要求續行且具宿主解除／重試授權證據時，狹義恢復原 run 的已停止宿主拒絕；保留所有計數與歷史，只重排原 delivery。 |
| retire_role | role、evidence | 在該角色無不確定 attempt 時，顯式退休失效 handle；下一次 claim 必須指定新的唯一名稱。歷史 tuple 永不轉給其他角色，也不能重用退休 handle。 |
| recover | 無 | 檢查不可變檔案與 blobs、隔離孤檔、將不確定 attempt 標記 stop_required。未確認停止不重派。 |
| inspect_attempt | attempt_id | 取得 context、綁定及回合收據、結果與 output_directory；不讀原始資料庫猜狀態。 |
| export | path | 匯出不可覆寫的事件 JSONL；path 為 run 目錄內的新絕對路徑。SQLite 仍為權威來源。 |
| import_plan | paths；可選 requirement_ids 與 tasks（兩者同時提供） | Generate 專用。paths 為 prd/architecture/plan 三個絕對路徑，原始檔須在 workspace。完整 manifest 直接交 Reviewer；缺 manifest 時，持久發布 PLAN_IMPORT_REQUESTED 交獨立 ProjectManager 提取。缺文件立即停止。 |
| start_review | requirement_ids、scope_description | Review 專用，保存明確來源範圍與目前快照，只啟動 Reviewer。 |

`source_scope`、tasks 的 `scope`／`expected_outputs` 為工作區相對 POSIX 路徑，指向明確檔案或目錄，不接受 glob、絕對路徑或 `..`。任務 scope 必須在 run source_scope 內；expected_outputs 在提交 CODE_READY 時必須存在。規劃文件及驗收請求放 `.software-company/`，避免混入來源集合。

## 原生角色與兩階段提交

1. `claim` 保存 spawn intent。若需新宿主，使用該次能力已驗證的原生工具與 `requested_task_name`，只要求角色回報待命，先不交付業務；此握手不計業務回合。預設 leaf 為角色英文名稱小寫；若宿主命名限制不同，由調度者傳入已驗證的 expected_task_name，不能把某次工具限制當通用 API。
2. 取得實際 canonical task name 與 root thread ID，連同原生握手結果 `bind`。只有成功後才傳業務 context、角色契約、trigger_event、input_artifacts、task、acceptance 與 output_directory。既有角色也須先綁定這個新 attempt，才續傳業務。bind 失敗要先停止該宿主並確認，不能讓其開始業務。
3. 每次綁定後的業務呼叫前先 prepare_dispatch，保存 dispatch_intent_id；只有取得 prepared 才呼叫所指定 native 工具。角色在自己的 output_directory 寫成果，回傳準備 JSON，例如 `{"schema_version":"2","attempt_id":"<current attempt ID>","phase":"outputs_ready","outputs":[{"artifact_id":"prd","source_path":"<absolute output path>"}]}`。Engineer 完成來源修改後回 `{"schema_version":"2","attempt_id":"<current attempt ID>","phase":"source_ready"}`。調度者用 `record_turn` 連同該 dispatch_intent_id 原樣保存 message、原生呼叫結果及可見非同步完成通知；此準備回覆不是業務事件。
4. 調度者依明確 outputs 執行 `stage`，或對 Engineer 執行 `stage_source`；不補寫角色成果、不猜版本／hash。再 prepare_dispatch 預留下一業務回合，把正式 refs 原樣續傳**同一角色**，要求其回傳完整協定 envelope。`event_id` 為 null，`agent_instance_id` 使用 bind 回傳的值，input_versions 使用 context 原值。
5. 依同一 dispatch intent 用 `record_turn` 保存最終原生提案，再把完全相同的 JSON `submit`。全程同一 attempt 保有 lease；其他角色不能進入業務。NO_ACTION／PAUSE／無附件 REJECT 可直接在第一回合回完整 envelope。

QA 的正常 PASS 使用 3 回合：先回 `tests_ready` 並列出實測測試檔，調度者 stage tests；將正式 tests ref 交原 QA 寫報告，回 outputs_ready；調度者 stage report，再將 tests/report refs 交原 QA 回完整 TEST_PASSED。QA 的被測來源始終唯讀。需要專案測試整合時，改回 CODE_REJECTED，僅可附該任務 test-proposal，由 Engineer 整合後對新來源重測。

| Role | 允許產物 ID |
| --- | --- |
| ProductManager | prd |
| Architect | architecture |
| ProjectManager | plan |
| Engineer | code（僅 stage_source） |
| QA | tests:&lt;work_item_id&gt;、test-report:&lt;work_item_id&gt;、test-proposal:&lt;work_item_id&gt; |
| Reviewer | review:&lt;work_item_id&gt;；規劃驗證使用 review:plan-main |

READY／PASS 事件必須引用完整且對應的產物集合。檔案先寫妥再由 SQLite 引用；提交失敗可留下已 staged 檔案或孤檔，不能覆寫既有版本。未提交的 staging 記錄不是業務完成證據。


### v2 attempt 與 dispatch 隔離

新 context 含 schema_version="2"、attempt_id。綁定後每個準備 JSON 及最後 envelope 都須原樣帶回這兩欄；Environment 新控制事件使用 attempt_id=null。每次重試建立新 attempt，即使 delivery、角色、handle 與輸入皆相同，也不能沿用舊回覆。不得由主聊天事後替換訊息 attempt_id。

prepare_dispatch 回傳 status=prepared、dispatch_intent_id、attempt_id、ordinal、limit、tool。它在呼叫前預留回合，不是呼叫後以結果 hash 或自製 UUID 冒充宿主識別。wait/list 輪詢只收同一 open intent，不新預留、不算新業務呼叫；open 失聯時走 fail／停止確認，不盲目發起另一呼叫。inspect_attempt 可讀 dispatch_intents 與 dispatch_records，原始非同步通知保存在 record_body。

host_receipt 保存原始呼叫結果，允許空 followup 結果，但此時必須另有非空 async_notification。tool 使用 prepare 時的業務呼叫工具；collection_tool 可標記真正收集通知的工具或非同步事件來源，無須等於 tool。當次宿主若公開真 native call/message ID，可另傳 native_receipt_id，或由原始 receipt 中明確 call_id／receipt_id／amsg_* id 識別；以 root + 真實 ID 跨 attempt／dispatch 去重，不能猜測或事後生成 host ID。沒有公開 ID 時仍可使用 dispatch intent，不依賴私有 rollout／state DB。此時 helper 證明的是可信調度者先行關聯，原文的新鮮度與真實來源由唯一 dispatcher 負責，不聲稱獨立或密碼學宿主證明。

schema_version=1 的已提交歷史只讀保留：原 context、turn、event、result 與 artifact 不改。合法 helper 以 sidecar 新增 dispatch 及 native receipt 索引，只辨認既有明確 identity；識別衝突或有歧義就拒絕，不重寫歷史。未完成 v1 attempt 必須先停止確認，再由正常 claim 建立 v2 attempt，不能直接 bind／record／stage／submit 舊執行。completed 的原結果 digest 重送仍可冪等讀取；stopped／completed 晚到或衝突回覆只拒絕，不重寫舊錯誤、不殺目前新 attempt，也不動新 lease。

## 測試與審查報告

QA 的 test-report 是 JSON，精確欄位為 `source`、`tests`、`acceptance`、`passed`、`skipped`、`blocked`、`executions`。

- source 是 context 中 code 的 `{artifact_id,version,sha256}`，tests 是本次實測 tests 產物的同形正式 reference。
- acceptance 必須完全使用 claim 回傳的清單（每項 work_item_id、acceptance），不可漏項。passed 為 true，skipped／blocked 必須空。
- executions 是非空陣列，每項精確為 `{command,exit_code,output}`，記錄實際命令與工具輸出；exit_code 必須為整數 0。環境驗證結構與版本，獨立 Reviewer 仍須核對實際原生工具紀錄是否支持報告，不能把角色自述當實測。

Reviewer 的報告為 JSON，精確欄位為 `input_versions`、`acceptance`、`passed`、`findings`。input_versions 必須完全等於 context；規劃驗證 acceptance 為空，實作與 run-final 使用 claim acceptance。PLAN_VALIDATED／REVIEW_PASSED 要求 passed=true 且 findings 空。Review-only 的 REVIEW_FINDINGS_RECORDED 要求 passed=false 且 findings 非空；這表示審查完成，並非產品合格。

初始 brief 與 legacy import 尚未建立 PRD 需求集合時，Environment 控制事件使用空 requirement_ids。僅可信 bootstrap ProductManager／import-only ProjectManager 的 PAUSE 或 NO_ACTION 可沿用空集合；交付 READY 仍須非空唯一需求集合。其他角色及已有 PRD 時維持完整集合比對。

## 恢復與停止證據

confirm_stopped 的 evidence 精確包含 `attempt_id`、`tool`、`result`、`root_thread_id`、`canonical_task_name`、`outcome`。result 保存實際宿主回傳；outcome 只接受 stopped／isolated／not_started。bound attempt 必須吻合實際宿主；unbound 的 stopped／isolated 須吻合已記錄 spawn intent 並有該 attempt 的可信原生收據。not_started 必須有明確未啟動證據，canonical_task_name 為 null；查不到 handle、時間過期或 root 重啟不能代替。

retire_role 的 evidence 使用上述欄位去除 attempt_id，outcome 為 stopped／isolated／unavailable，並須吻合 active handle。沒有相關未確認 attempt 才能退休。請保留每次原生原始結果，調度者對證據來源負責；本機狀態程式不會自行向宿主查證。

failed 為不可恢復終態，停止確認仍可釋 lease，但不能重分類為 technical 來復活。paused、stalled 也不等於成功；不自動重設業務退回計數或預算。規劃目標統一以 plan-main 計數；同 owner/artifact/work 的新 issue 名稱合併，既有 alias 跨路由仍沿用 canonical issue。

### 宿主暫停後明確續行

`resume_host_pause` 僅接受原 root 中，最新 attempt 已確認 stopped、error_class 為 usage_limit／tool_unavailable／permission_denied，且當前 pause 確實由該錯誤造成的情況。必須沒有其他 uncertain attempt 或跨 run workspace lease，原 delivery 的輸入版本／hash、不可變產物及完整來源集合仍相同；任何 issue 第三次退回、delivery 三次技術失敗或 run attempt 總量上限均阻止恢復。Engineer's 部分來源修改亦不會自動接受，來源變更時明確拒絕。

evidence 精確包含 user_authorization 與 host_authorization。前者保留真實續行訊息的 source／message；後者保留實際 tool／result、原 root_thread_id 與已停止執行的 canonical_task_name，outcome 為 available 或 retry_authorized。若舊 attempt 有明確 not_started 證據，host canonical_task_name 必須為 null。這些是可信調度者提供的證據，不是模型自行宣稱的授權，也不保證下一次宿主呼叫一定成功。

```json
{
  "operation": "resume_host_pause",
  "workspace": "<absolute target workspace>",
  "run_id": "<existing run ID>",
  "attempt_id": "<stopped host-error attempt ID>",
  "root_thread_id": "<original root thread ID>",
  "request_id": "resume-20261126-projectmanager",
  "evidence": {
    "user_authorization": {
      "source": "<actual current-chat user message reference>",
      "message": "請繼續"
    },
    "host_authorization": {
      "tool": "<actual native probe or retry-authorization tool>",
      "result": "<unmodified native availability or retry-authorization receipt>",
      "outcome": "available",
      "root_thread_id": "<original root thread ID>",
      "canonical_task_name": "<actual stopped canonical child name>"
    }
  }
}
```

成功回傳 resumed 與 request_id、attempt_id、delivery_id、event_id。操作在同一交易新增 append-only host_pause_resumptions 稽核及 Environment→Environment 的 RUN_RESUMED，然後只把該 failed delivery 排回 pending、run 轉 active；不直接派角色、不覆寫原 attempt／錯誤／計數／宿主歷史。RUN_RESUMED 的 payload.content.resume 連到 attempt、delivery、request 及完整請求的 evidence_sha256；cause 指向原宿主 pause。新／舊開發中資料庫皆由此合法操作按需建立稽核表與不可變 triggers，不需直接操作 DB。

同一 request_id／attempt_id 及完整 evidence 重送回 duplicate，沿用同一 event，不再次改狀態；換證據或 request_id 重送同 attempt 視為衝突。恢復後照常 pending→claim 建立新 attempt，成功 bind 後才傳業務；已停止的舊 attempt 不能繼續提交。failed／completed、一般業務 PAUSE／stalled、第三次業務退回及各種 cap 不適用此入口。它也不允許新聊天/root 接管。

同 root 的程序恢復與顯式 handle 退休重建受支援；切換新聊天／root 不自動接管既有 run。來源 parent_source 只保留歷史，不是要求前版本持續有效的依賴；後續合法來源版本保留 delivered 歷史，規劃修訂則使相依工作及通過證據失效。所有任務 delivered 後仍須最新完整來源的 run-final QA／Review，必要 acceptance 缺漏不能完成。

## 磁碟與排除範圍

每個 run 的 state.sqlite 位於 `.software-company/runs/<run-id>/`；跨 run lease 位於 `.software-company/workspace.sqlite`，磁碟主庫與 ATTACH 庫均使用 DELETE journal、FULL 同步。來源快照固定排除 `.git`、`.software-company`、`.runtime`、`__pycache__`、`.pytest_cache` 及 .pyc/.pyo，排除規則不是角色可修改的參數。來源 symlink／junction 不支援，會明確拒絕。已驗證 Python 為 3.12.3；本程式使用 Python 3.12 的 Windows junction 檢查。
