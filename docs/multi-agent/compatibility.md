# T1 雙端能力驗證

日期：2026-11-25。狀態：**T1 通過**，由獨立 QA 核對原始宿主紀錄後確認；後續進度見 [handoff.md](handoff.md)。正式套件仍為 0.5.0。

## 驗收宿主

使用者已確認「ChatGPT 桌面 App 的 Codex 本機模式」指本次聊天所在的 Codex 桌面 App。

| 宿主 | 實際版本 | 認證方法／來源 | 結果 |
| --- | --- | --- | --- |
| Windows Codex App | `OpenAI.Codex 26.1120.6357.0`，隨附引擎 `codex-cli 0.171.0-alpha.13.2` | 隨附執行檔 `login status`：`Logged in using ChatGPT`；未讀取憑證 | 雙角色退回續接循環通過 |
| PATH 中的 Codex CLI | `codex-cli 0.149.1` | `codex login status`：`Logged in using ChatGPT` | 模型啟動失敗；HTTP 400 `model_not_found` / `model_not_in_accessible_catalog` |
| App 隨附 CLI 的獨立執行 | `codex-cli 0.171.0-alpha.13.2` | 同一隨附執行檔的 `login status` | 雙角色退回續接循環通過 |

CLI 0.149.1 的失敗訊息為 `The 'gpt-6.1-sol' model is not supported when using Codex with a ChatGPT account.`。這只證明此版本、模型與本機設定組合失敗，不能推論所有訂閱帳戶或 CLI 皆不可用。未更換認證方式或修改全域設定。

## 實驗與證據位置

- 根目錄：`.runtime/t1/`，由 `.runtime/AGENTS.md` 管理；所有資料留在本機且不進入發行 ZIP。
- 最小技能：`.runtime/t1/.agents/skills/software-company-t1/SKILL.md`。App 明確讀取此技能後調度；CLI 從該實驗工作區以 `$software-company-t1` 請求載入。這與正式 plugin 安裝驗收不同。
- App 角色由 `collaboration.spawn_agent` 分別建立為 `/root/t1_engineer`、`/root/t1_reviewer`；這些是宿主工具回傳的 canonical task names，未另取得 UUID，不以角色自述補造。
- PATH CLI 失敗 thread：`01a210e0-ee62-7f50-b171-0d4916792a27`；原始事件與錯誤保存於 `.runtime/t1/cli/events.jsonl`、`stderr.txt`。
- 隨附 CLI 重測的原始事件與錯誤保存於 `.runtime/t1/cli-bundled/events.jsonl`、`stderr.txt`。
- 成功 CLI root thread：`01a210e1-b1fb-78c2-ab78-5ffd405c70dc`，角色為 `/root/engineer` 與 `/root/reviewer`；App root thread：`01a210de-03a7-7f53-b274-ee3b5823b789`。Canonical task names 必須與 root thread ID 合併識別。
- `.runtime/t1/app/host-tools.json`、`.runtime/t1/cli-bundled/host-tools.json` 從各自指定的原始 session 擷取 collaboration 工具呼叫、配對回傳與四次 `agent_message`；省略訊息引數，不讀取憑證。獨立 QA 比對兩端工具回傳各 10/10 與原始 session 一致。
- `.runtime/t1/versions-auth.json` 保存兩個執行檔的實際版本／`login status`、App 套件版本與 Python 命令結果；`qa-result.json` 保存獨立 QA 最終 PASS 的原生回傳。
- `--json` CLI 輸出省略部分角色工具細節，不能單靠 `events.jsonl` 判斷沒有啟動角色。`native-evidence.json` 是調度者摘要，身分與結果仍須以 `host-tools.json` 及其標明的原始 session 核對。

此實驗要求 Engineer 先寫缺少接受欄位的 revision 1，另一位 Reviewer 退回 `T1-001`，原 Engineer 續接修正為 revision 2，再由原 Reviewer 接受。主聊天只傳遞結果，不能代寫角色產物。

兩端均實際通過上述循環；續接工具為 `collaboration.followup_task`。App 使用非同步完成訊息／`list_agents` 回收，CLI 使用 `wait_agent` 與完成訊息回收。`interrupt_agent` 僅確認角色已完成，不代表已驗證取消執行中的寫入。

## Interpreter 與安裝探索

- App 與 CLI 工具均可執行 Python 3.12.3；CLI 實際 interpreter 為 `C:\Python312\python.exe`，記錄於 `cli-bundled/preflight-events.jsonl`。本機輔助程式採標準函式庫，不呼叫模型。
- App 啟動技能目錄包含五個正式 Software Company 入口。成功 CLI 原始啟動技能目錄同時包含這五個入口與工作區 `software-company-t1`，不是只憑模型自述探索成功。
- 實際以 App 隨附 CLI 執行 `plugin add software-company@software-company-marketplace --json`，exit 0，版本 `0.5.0`，安裝路徑為 `C:\Users\User\.codex\plugins\cache\software-company-marketplace\software-company\0.5.0`。結果保存於 `.runtime/t1/plugin-install.json`；此命令使用既有 marketplace，未變更正式套件內容。
- 外層 CLI 的實際安裝清單證據為 `.runtime/t1/top-level-plugin-list.json`，Software Company 為 installed／enabled。App 與 CLI 使用相同套件識別；正式新版本的乾淨安裝仍屬 T6。
- CLI 內部工具 shell 執行 `plugin list` 卻回傳空清單。診斷證明該 shell 身分為 `codexsandboxoffline`，且指定隨附執行檔仍為空；外層 shell 的兩個執行檔在同一目錄均能看到安裝。確切可見性原因尚未證實，不能把內部管理命令當作宿主安裝狀態的權威。正式流程不在角色工具沙箱內以巢狀 CLI 安裝或調度；證據見 `cli-bundled/plugin-diagnostic-events.jsonl`。

## 重跑方式

從 `tests/fixtures/software-company-t1/SKILL.md` 複製技能至全新實驗工作區的 `.agents/skills/software-company-t1/SKILL.md`，避免覆蓋舊證據。CLI 命令如下（以 `--version` 記錄實際執行檔；不指定模型，沿用使用者設定）：

```powershell
codex --version
codex login status
codex -a never exec --json -s workspace-write -C <probe-workspace> -o <final-json-path> 'Run $software-company-t1 for host cli. Use native subagents and resume both roles for one rejection cycle.'
```

上述 `codex exec` 僅啟動待驗證的 CLI 宿主，並非產品調度後端。正式設計仍由主聊天呼叫宿主原生 subagents。

## T1 當時未涵蓋的範圍

- 取消執行中的角色與停止確認；T1 僅驗證已完成角色的停止工具回傳；執行中取消已由後續 T5 雙端驗證。
- App 對實驗技能的自動探索；本次明確讀取該技能，CLI 則有初始探索紀錄。
- 完整六角色、事件協定、SQLite、四模式與發行安裝分別屬於 T2–T6；後續實際結果見 [verification.md](verification.md)，不以 T1 實驗代替。

既有離線封裝基線：`python -X utf8 -m unittest discover -s tests -v`，4 項通過；不作多 agent 成功證據。

官方文件重新核對：[subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)、[認證方法](https://learn.chatgpt.com/docs/auth)。文件說明支援不等於本機驗收通過，以本頁實際工具結果為準。
