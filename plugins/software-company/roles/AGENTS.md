# Purpose

- 定義六個獨立角色的業務責任及事件路由。

# Ownership

- `registry.json` 是角色、producer、subscriber、模式與 trigger/output 對應的機器可讀來源。
- 各角色同名 Markdown 管理動作範圍；共通規則由本文件管理。

# Local Contracts

- 每個角色必須由獨立宿主 agent 執行；主聊天僅調度。Engineer、Reviewer 與主聊天身分不同。
- 角色 Observe 指定輸入、Think 回傳簡短決策摘要、Act 產出指定責任的版本產物。角色只回傳提案，由環境驗證後提交。
- 以調度者提供的 attempt、宿主身分、輸入版本、模式及授權路徑工作；不直接寫事件資料庫或呼叫其他角色。
- Reviewer 僅修改自己的審查產物；角色契約不宣稱 OS 層隔離。
- payload.content.requirement_ids 為目前 PRD 的完整需求集合，非空且唯一。ProductManager 定義此集合，其他角色必須與可信 AttemptContext.requirement_ids 一致。
- 尚無 PRD 的 bootstrap ProductManager，及 Generate 的可信 import-only ProjectManager，可先 PAUSE／NO_ACTION 並使用空集合；READY 仍須非空唯一集合。
- 原生待命握手先於 bind，bind 成功才接業務。準備回覆及正式 envelope 的兩階段流程見 `../scripts/README.md`；一般角色最多 2 業務回合、QA 3 回合，lease 全程保留。
- RUN_RESUMED 僅為 Environment→Environment 的宿主恢復控制事件，不是角色發布或交付事件；恢復後仍由原 delivery 的新 attempt 正常綁定與執行。
- 新準備及最後 envelope 一律攜 schema_version="2" 與可信 attempt_id，重試不沿用舊訊息。每次 native 業務呼叫前的 dispatch intent 由調度者建立，角色不生成或猜測宿主 receipt ID。

# Work Guidance

- 修改路由時同步核對 `../scripts/protocol.py`、`../schemas/protocol.schema.json` 與協定測試。
- 角色文件由調度者明確傳入，不自動註冊或修改全域 custom agents。

# Verification

- 根目錄 `python -X utf8 -m unittest discover -s tests -v` 驗證協定路由與封裝。
- 原生角色執行與訂閱登入需另做雙端宿主驗收。

# Child DOX Index

- 無。
