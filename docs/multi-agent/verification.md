# 實作關卡驗證

本頁保存已執行的驗收證據。任務狀態以 [handoff.md](handoff.md) 為準；T1 雙端能力另見 [compatibility.md](compatibility.md)。歷史快照通過不代表後續修改自動通過。T5 已通過；T6 的 0.6.0 metadata／文件差異與安裝證據另列於頁尾。

## T2 協定與合法轉移

2026-11-25：Engineer 實作，獨立 QA 判定 PASS，獨立 Reviewer 判定 APPROVE_T2，主調度者另重跑相同命令。

- `python -X utf8 -m unittest discover -s tests -v`：27 項全部通過。
- `git diff --check`：通過。
- QA 獨立探針：46 個反例均正確拒絕；需求集合順序、整數值 `1.0`、受限 QA 提案附件、菱形 DAG 等 4 個正例通過。
- Reviewer 以本機既有 `jsonschema.Draft202012Validator` 比對 8 個數值邊界，與標準函式庫驗證器一致；未新增套件依賴。
- 覆蓋角色與事件對稱路由、NO_ACTION 不廣播、REJECT／PAUSE、非法 payload、Plan／Review-only 模式、可信 attempt 比對、需求 ID 集合、任務 DAG、QA 附件邊界。

| 檔案 | 驗收 SHA256 |
| --- | --- |
| `scripts/protocol.py` | `9a75c839973e560a723a6f2662e0593305aa53a67c9f8af03d924e0fb2cda9f5` |
| `roles/registry.json` | `a942291f02e953cd90c87318c584122bb0a16980e3ef25cfddb8c971918aa7db` |
| `schemas/protocol.schema.json` | `0fbfc83825842008f2000b1ab2f99af65b5650465f0ac3f0f69227603c88e1cc` |
| `tests/test_protocol.py` | `7d5ebe6202d82978cde551499a7be929538257baf9ef4d06936cc416ad811bf7` |

前三列相對於 `plugins/software-company/`。宿主原生 QA／Reviewer 回傳保存於 `.runtime/t2/qa-result.json`、`review-result.json`；來源為本次 App root thread `01a210de-03a7-7f53-b274-ee3b5823b789` 的指定角色訊息。

T2 不驗證 SQLite、真正檔案 ownership／hash、版本失效、恢復或正式調度。這些須由 T3 起的程式及宿主驗收證明；`can_complete` 接受的可信證據不能由模型自行填寫來取代環境檢查。

## T3 共享環境

2026-11-25：Engineer 凍結後，獨立 QA 判定 PASS，獨立 Reviewer 判定 APPROVE_T3；主調度者亦重跑凍結版測試。

- `python -X utf8 -m unittest discover -s tests -v`：73 項全部通過；主調度者原始結果為 `.runtime/t3/final-suite.txt`。
- `git diff --check`：通過。
- QA 額外 7 組探針通過：產物自身修訂、legacy 原文保留與再次轉換、跨路由同 issue 第三次暫停、claim 跨資料庫回滾、staging 孤檔恢復、submit 程序強制崩潰回滾、雙連線 claim 競爭。
- Reviewer 額外核對退休 tuple 不可重用、failed 不可再 bind 或復活、corruption 保留 lease／停止要求、提案不可被調度者改寫、業務回合超限保留 lease。
- QA 的最終探針結果：`.runtime/t3/qa/final-ba9d375ecf494552a054e92aeb2d9010/report.json`；原生 QA／Reviewer 回傳另存 `.runtime/t3/qa-result.json`、`review-result.json`。

| 檔案 | 驗收 SHA256 |
| --- | --- |
| `scripts/environment.py` | `dfa9e1cac7ee79bb75f47d264f3bf18372a0ab1aa9d32658e1540ec7c3e96592` |
| `scripts/protocol.py` | `23a2e9538013d0d029c554c2b4eb54ec8f73f13885188a802055f7de5b8b1911` |
| `roles/registry.json` | `b4c2abd9ac97cb5b307fdb9621509521344d6825dbb43ed76918160c016646af` |
| `schemas/protocol.schema.json` | `1aadf8e8b16d6bc659913782b6a46d7ce2edc66edc9c80e59b269a7a1233dd01` |
| `tests/test_environment.py` | `57eb1d5a316e3acdfc4bf408ee136048bf65bcb85430df38d216e91aefa8dbe8` |
| `tests/test_protocol.py` | `f4f851ff2965abe573a7741c42c225e09507f9a199903680e2edb001af7b9506` |

前四列相對於 `plugins/software-company/`。此次原生收據為明確離線 fixture，崩潰注入是程序強制終止，均不作真實宿主或硬體斷電驗收。T4／T5 仍須證明目前技能可用原生工具完成角色調度、執行中停止與雙端四模式。已驗證 Python 3.12.3；來源 symlink／junction 明確拒絕；恢復限原 root，不自動接管新聊天。

## T4 原生技能整合

2026-11-25 靜態版由 Engineer、獨立 QA 及 Reviewer 分別執行 75 項測試通過；App 原生 Plan 已提交獨立 ProductManager 的 PRD 及 Architect 的架構，尚未完成 ProjectManager／Reviewer 交接。來源、版本、登入及工具對照見 `.runtime/t4/app/原生 Plan 驗收/.software-company/preflight.json`，實際角色與其工具紀錄見 `.runtime/t4/app/native-audit.json`。這些不是完整 T4 或 T5 的通過證據。

ProjectManager 的真實宿主回報 usage_limit；2026-11-26 使用者要求續行後，以原生 interrupt 結果確認停止，再經 fail／confirm_stopped 留為 paused。原始證據為 `usage-interruption-native.json`、`resume-user-native.json`、`resume-host-native.json`；沒有重建 run 或改用其他模型介面。

中間恢復增量曾通過 86 項測試，但 QA 又重現晚到結果副作用及跨 attempt 重放，因此未對真實 run 執行恢復，也未標記通過。目前依 design.md 補 schema 2／dispatch intent 隔離並重新驗證。真實 paused 工作區另有唯讀備份與前後 hash，位於 `.runtime/t4/qa/paused-clone-08eba3e4d2ef4785917147961201bd10/.software-company/clone-evidence.json`；私有宿主檔案僅作本機稽核，不是正式技能的必要介面。

版本 2 增量其後由 Engineer、主調度者、獨立 QA 與 Reviewer 分別執行 94 項測試通過，diff check 通過。QA 在真實 paused 工作區的副本驗證合法恢復、新版 claim／bind／prepare、四筆舊收據索引、歷史原文保留及程序崩潰回滾；Reviewer 另核對晚到、跨 attempt、公開收據 ID 重放及 open intent 阻止舊提案提交。原生回傳為 `.runtime/t4/v2-qa-result.json`、`v2-review-result.json`。

| 檔案 | 增量驗收 SHA256 |
| --- | --- |
| `scripts/environment.py` | `c90004e0e12aa0c09eee12229b8117835699d7b411d9ca7b00ff7128c7bb486a` |
| `scripts/protocol.py` | `1af722f1e291e276175adff48f50fce0e989763cd42cf93577ca749481c9eacb` |
| `roles/registry.json` | `e16b2671f492046f082f82ce6cf2ab4725abd30f623e91b7d9fae0d4fb53f6a0` |
| `schemas/protocol.schema.json` | `2578d90b916309ad5f3b16a693de4a001b08a52a949c2472e801ea0e6e952f8f` |
| `skills/software-company/references/dispatcher.md` | `8814383875b82622c77b0319b56a5c890f6344292e676743cd140c605740c4cb` |

以上相對套件根目錄。此增量通過後，才對原 App run 正式執行 resume_host_pause，取得 RUN_RESUMED，再為原 ProjectManager delivery claim 新 attempt `attempt-0c6bdee3cf4547018a0a704b4f0ae73b`。ProjectManager 與獨立 Reviewer 均完成 v2 原生回合，PLAN_READY／PLAN_VALIDATED／RUN_COMPLETED 已提交，狀態 completed、pending 空；無 IMPLEMENTATION_REQUESTED、Engineer attempt 或 app/ 實作來源。事件匯出為該 run 的 `events-completed.jsonl`，最終狀態為 `.runtime/t4/app/completed-status.json`。規劃別名、manifest、review JSON 與 hash provenance 位於目標工作區 `.software-company/plans/t4-app-plan-20261125/`，皆由已提交資料機械複製／擷取。完整原生證據的最終獨立判定見下段。

2026-11-26：獨立 QA 判定 T4 PASS，獨立 Reviewer 判定 APPROVE_T4。兩者核對四個不同原生 thread ID、8 次角色回覆及事件、v2 dispatch intent／原文回收、真實用量恢復、產物與別名 hash、無實作請求及來源。此 run 的 PRD／架構是保留的 v1 歷史，續行 ProjectManager／Reviewer 是 v2；全新 v2 四模式另由 T5 執行。

## T5 雙端四模式（PASS）

2026-12-02：獨立 QA 判定 `PASS`，Reviewer 判定 `APPROVE_T5`，均無 finding；最終報告為 `.runtime/t5/qa/t5-final.json`、`.runtime/t5/reviewer/t5-final.json`。App 八案例與 CLI 九個有效分項均完成，CLI 的兩個歷史 failed run 保留，未復活或改寫原提案。

CLI 結果 `.runtime/t5/cli/acceptance-result.json` 為 `T5_CLI_PASS`，最後 session 50187 正常 exit 0；涵蓋 Plan、隔離 corrected Generate、Review-only、Boss、Legacy、缺文件停止、受控 PRD 循環、真 running 中斷恢復及 94 項離線測試。85 筆原生回覆原文比對一致，其中漏 attempt_id 的提案正確拒絕；Generate／Boss／Legacy 的任務及 run-final gates 綁定目前完整 code。原生角色及工具補充稽核在 CLI `.software-company/native-audit/`，不是正式外掛依賴。

六份 CLI QA 報告由原生執行與完整捕捉檔支持；部分終端輸出遭截斷或包裝，獨立驗證者透過不可變 tests bundle／落地執行輸出補核，未宣稱所有全文均直接顯示於工具 stdout。用量中斷、技術重試、受控 fixture 與 OFFLINE 分列。下列受阻敘述屬歷史證據，不代表目前尚有 CLI 業務待辦。

- App 全新 v2 Plan `t5-app-plan-20261126` 已 completed，沒有 app/ 來源或實作請求；產物與完整收據位於 `.runtime/t5/app/四模式 驗收/.software-company/`。Generate `t5-app-generate-20261126` 先經獨立 Reviewer 驗證才派 Engineer，已完成任務 QA／Review 及目前 code v1 的 run-final QA／Review，狀態 completed，結果為 `.runtime/t5/app/generate-result.json`。
- App Review-only `t5-app-review-20261126` 由獨立 Reviewer 實測受控 +30 公式缺陷，完成 REVIEW_FINDINGS_RECORDED；來源前後 hash 一致，只有 Reviewer attempt，無修正派發。fixture 由另一位獨立 Engineer 明確注入，與自然錯誤區分，結果為 `.runtime/t5/app/review-result.json`。
- App 真實 running agent 中斷案例：recover 先保留 stop_required／lease，重派被拒；native interrupt 後 list 顯示 interrupted，正式 confirm_stopped 後才 claim 新 attempt。新回覆合法 NO_ACTION，產品 run 刻意 stalled；`.runtime/t5/app/interruption-result.json` 的 PASS 僅代表中斷恢復測試通過，不代表產品完成。此為實際原生中斷與新 helper 程序恢復，未宣稱關閉整個 App 後重啟。
- App Boss `t5-app-boss-20261126` 已 completed，9 個角色 attempts 涵蓋規劃、實作、任務 QA／Review 與 run-final QA／Review；6 種角色使用不同原生 agent。完整來源 code v1 為 `1698b6a357bcc0cd2dbafd309e48c7e8ea9a5d98060acdcdd40e3532d60ae94e`，結果為 `.runtime/t5/app/boss-result.json`，持久事件位於 `.runtime/t5/app/Boss 完整驗收/` 對應 run 的 `events-completed.jsonl`。
- App 受控 PRD 缺漏經真實獨立 ProductManager／Architect 完成 PRD_READY v1 → PRD_REJECTED → 同 PM 的 PRD_READY v2 → 同 Architect 的 ARCH_READY，保留相同 issue 與需求 ID。`.runtime/t5/app/prd-rejection-result.json` 僅判定該循環通過；run 仍 active、待 ProjectManager，不冒稱整體 Plan 完成。第三次退回等上限另屬離線矩陣。
- App 缺計畫文件案例正確回傳業務 status=failed，沒有 attempts、pending 或 app/ 來源。`.runtime/t5/app/missing-plan-result.json` 記錄輸入缺漏及調度探針修正：helper 命令可 ok=true，但必須檢查業務失敗狀態；未復活該 failed run。
- App legacy import `t5-app-legacy-import-20261126` 已 completed，7 attempts：獨立 ProjectManager 將三份 Markdown 提取為 manifest，Reviewer 核對原文 hash、需求與任務接受；Engineer 交付後通過任務與 run-final QA／Review。原三文件 hash 未變，最新完整 code v1 為 `aedd33b132394f1484b737ba63e2207e74401fa2ada237e1507d8e15c3710660`。結果為 `.runtime/t5/app/legacy-result.json`。
- CLI root `01a215fb-21e3-7d80-9cf0-531bf2599d17` 的首次 Plan 因驗收調度誤將 preflight 放在來源集合而 failed；保留該結果，不復活 failed run。此為調度操作錯誤，後續乾淨重測須另列 harness-corrected rerun。
- CLI 隨後真實回報 `Your workspace is out of credits. Ask your workspace owner to refill in order to continue.`，保存於 `.runtime/t5/cli/events.jsonl`。依使用者續行指令重試同一宿主後曾恢復，結果另存 `resume-events.jsonl`；乾淨重測 Plan 已完成，但 Generate 到 QA 時再次回報同類 credits 錯誤，續行 shell 已確認 exit 1。未改認證、模型或 API 計費方式。後續由原 CLI root 核對並完成合法恢復，App 沒有代管其身分或 run；最終雙端批准見本節開頭。

2026-11-26 App 最終獨立驗證：QA 判定 `APP_CASE_MATRIX_PASS_CLI_BLOCKED`，Reviewer 判定 `APPROVE_APP_EVIDENCE`，均無 finding。八案例共 68 次原生回覆的原文、dispatch、attempt、提交與產物 hash 一致；Generate／Boss／Legacy 的六份任務與整體 QA 報告均有獨立 QA 真實工具輸出支持。報告為 `.runtime/t5/qa/app-final.json`、`.runtime/t5/reviewer/app-final.json`；CLI 阻擋摘要為 `.runtime/t5/cli/blocker-status.json`。

受測套件 27 檔 aggregate SHA256 維持 `72676262fd9ff1bc90708cc22f9566815693b16aef0c630d083370da1918733f`。本輪未修改正式套件、未重跑既有 94 項離線測試；只接續原生驗收與文件，`git diff --check` 通過。文件 DOX 索引與責任邊界未變，根及子層 AGENTS.md 不需追加規則。該時點的 CLI 額度阻擋與未發行狀態已由後續續行及本頁最終批准取代。


## T6 0.6.0 發行驗收

2026-12-02：0.6.0 僅修改 manifest 版本／顯示資訊、package AGENTS 狀態及 QA 引用欄位澄清三檔。release package 27 檔 aggregate 為 `f18e3f7e6c3a66b119378007989c4bbd06a1abc0df909606b306e3f445a8a8ef`；runtime、protocol、registry、schema 及所有技能逐檔 hash 與 T5 完全相同。完整 before／after 差異為本機 `.runtime/t6/engineer/release-delta.json`，因此 T5 業務驗收仍對應相同執行程式與技能，並明示本次 metadata／文件差異。

已完成檢查：

- Engineer 對 release metadata 執行既有 suite：94 項通過，diff check 通過。
- 43 檔明確白名單 ZIP 與來源 bytes 一致；不含 `.runtime/`、登入資料、私人報告、狀態資料庫、快取、`.git/` 或舊 ZIP。0.4.0／0.5.0 ZIP 保留。
- root `software-company-0.6.0.zip` 乾淨解壓後執行完整 suite：94 項通過，exit 0。完整命令與輸出在本機 `.runtime/t6/clean-result.json`、`clean-suite.txt`。
- CLI 使用獨立 CODEX_HOME，實際 marketplace add、plugin add、plugin list 均 exit 0；安裝版本 0.6.0，installed／enabled 為 true。
- Codex Desktop 隨附 0.171.0-alpha.13.2 的 app-server 以另一獨立 CODEX_HOME 實際執行 initialize、plugin/list、plugin/read、plugin/install、plugin/installed、skills/list；五個 plugin-prefixed 入口皆 enabled，cache 版本 0.6.0，逐檔 hash 與發行套件相符。這是 App 安裝服務／探索驗收，未宣稱視覺 UI 點擊或重跑新版模型業務回合；ChatGPT 訂閱與原生業務能力由 T5 證明。
- 探針初次將 marketplacePath 誤傳目錄，服務正確拒絕；修正為 plugin/list 回傳的 marketplace.json 後通過。原始錯誤另存，不把探針修正當產品失敗或隱匿它。

安裝摘要與原始收據在本機 `.runtime/t6/installation-summary.json`、`cli-install.json`、`app-install.json` 與 skills JSON；兩份隔離安裝不複製憑證、不覆寫使用者原有 marketplace／外掛。ZIP 清單及檔案 hash 在本機 `release-manifest.json`。2026-12-02 最終獨立 QA 判定 PASS、Reviewer 判定 APPROVE_T6，均無 finding，T6 完成。報告位於本機 `.runtime/t6/qa/final.json`、`reviewer/final.json`。送審 ZIP 的 SHA256 為 `8bfa390b0797a831e3518105fcfb8c7d18e32ed53a215c0ed362c0782d2ff044`；雙批准後僅同步完成狀態文件，最終發行 ZIP 的完整檔案清單與 hash 由本機 `release-manifest.json` 保存，程式／技能／測試 payload 不變。
