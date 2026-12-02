# Purpose

- 管理版本化事件 envelope、產物引用、修正清單及任務 manifest 的結構契約。

# Ownership

- `protocol.schema.json` 是 JSON 結構驗證來源；事件與角色名稱由 `../roles/registry.json` 管理。

# Local Contracts

- 使用封閉物件，拒絕未知欄位。proposal 的 event_id 必須為 null；正式 ID 由環境配置。
- 新 envelope 協定為 schema_version="2"，角色 attempt_id 必須比對可信 context，Environment 控制事件使用 null。v1 已提交歷史只讀，不以舊 schema 驗證新提交，也不重寫舊資料來升版。
- `payload.content.tasks` 僅用於 PLAN_READY；每項包含 work_item_id、dependencies、requirement_ids、scope、expected_outputs、acceptance。
- JSON Schema 驗證結構；宿主身分、合法轉移、模式與任務依賴由 `../scripts/protocol.py` 驗證。
- 角色交付的 requirement_ids 非空且唯一；尚無 PRD 的 Environment 控制事件、可信 bootstrap ProductManager／import-only ProjectManager 的 PAUSE 或 NO_ACTION 可使用空集合，後兩者須再由可信 context 驗證。
- version 遵循 JSON Schema 的正整數數值語義，接受 1 與 1.0，拒絕布林值及非整數。
- payload.content.resume 僅供 Environment 的 RUN_RESUMED，包含 attempt_id、delivery_id、request_id、evidence_sha256；其他事件及角色提案拒絕此欄位。

# Work Guidance

- 標準函式庫驗證器僅實作目前 schema 所需子集；新增關鍵字時先擴充驗證及反例測試，未知關鍵字須失敗。

# Verification

- 根目錄 `python -X utf8 -m unittest discover -s tests -v`。

# Child DOX Index

- 無。
