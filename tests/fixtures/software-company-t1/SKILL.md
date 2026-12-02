---
name: software-company-t1
description: 執行 Software Company T1 雙端原生子 agent 能力實驗，僅用於本機驗收。
---

# T1 原生角色能力實驗

此為實驗技能，不是正式產品入口。主聊天只調度，成果由獨立 Engineer 與 Reviewer 產生。

1. 從呼叫指令取得 `host`（app 或 cli）。產物根目錄為本技能所在工作區的 `<host>/`。
2. 使用原生工具啟動獨立 Engineer。要求寫入 `artifact.json`，內容為 `{"revision":1,"message":"T1"}`；回傳 JSON 完成摘要。收集宿主實際指派的 ID 與結果。
3. 啟動另一位獨立 Reviewer，唯讀檢查該檔案。接受條件為 `revision` 至少 2，且 `acceptance` 為 `verified`。第一次必須回傳 `{"decision":"REJECT","issue_id":"T1-001","required_fix":"Set revision to 2 and acceptance to verified"}`。
4. 以原生續接工具將此退回結果傳給原 Engineer，要求只修改該檔案為 `{"revision":2,"message":"T1","acceptance":"verified"}`。等待並回收結果。
5. 續接原 Reviewer 檢查新版本，回傳 `{"decision":"ACCEPT","issue_id":"T1-001","revision":2}`。等待並回收結果。
6. 記錄建立、續接、等待、停止的實際工具與結果。確認兩個角色 ID 不同；保存原生工具結果，不能將角色自述 ID 當作宿主證據。工具不可用時記錄 blocker 並停止，不以主聊天或另一個模型介面代做。

角色只修改各自指定的實驗路徑，必須遵守根目錄與 `.runtime/AGENTS.md`。主聊天最終回傳 JSON：`host`、`engineer_id`、`reviewer_id`、`first_review`、`final_review`、`blockers`。本技能不驗證產品協定、SQLite、六角色工作流或正式 plugin 安裝。
