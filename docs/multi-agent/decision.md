# 在既有 repo 進行事件驅動多 agent 改版

日期：2026-11-25；狀態更新：2026-12-02。採用，T1–T6 通過，0.6.0 本機發行包已完成。基準：0.5.0、commit `006607a868d04838b1ea928ff3a67620a306198b`。

## 決策與理由

在 `D:\Working\my_project\software-company-plugin` 繼續修改，不另開 repo。

新設計延續同一個產品、plugin 識別、marketplace、五個技能入口與規劃／交付用途。改變的是內部執行機制：由同一 agent 依序執行階段，改為環境調度者透過 Codex 原生 subagents 執行角色。既有 repo 能保留歷史、封裝及團隊安裝方式；另開 repo 會增加重複維護與遷移成本，沒有必要的產品或安全邊界支持分拆。

需要獨立版本及遷移說明；版本號、新 ZIP 與可用宣告留待 T6 驗收，不在前置實驗階段發布。若日後演進成可脫離 Codex 的常駐服務、多使用者平台或供其他產品共用的 SDK，再評估拆分；目前不預先建立這些抽象。

## 範圍

| ID | 必要成果 |
| --- | --- |
| R1 | Windows ChatGPT 桌面 App 的 Codex 本機模式與 Codex CLI 均能安裝、探索技能並執行同一協定。 |
| R2 | 模型透過 Codex 的 ChatGPT 訂閱登入；本機輔助程式只管理狀態，不自行呼叫模型 API，不處理或複製登入憑證。 |
| R3 | 產品、架構、任務規劃、工程、QA 與審查由獨立角色 agent 執行；主聊天負責環境調度與使用者互動。 |
| R4 | 角色間的業務交接透過持久事件及產物版本；具訂閱匹配、去重、重試、退回、版本失效與恢復能力。 |
| R5 | 保留 Plan、Generate、Review、Boss 的授權與停止邊界。 |
| R6 | 完成判定需要可追蹤的角色執行、產物與驗收證據，能力不足時不能隱性退回單 agent。 |

不包含一般 ChatGPT 文字聊天、ChatGPT Work 託管環境的相容保證、關閉宿主後持續運行、公開多租戶服務、外部模型供應商或 MetaGPT Python runtime。訂閱用量與模型可用性仍受帳戶及宿主限制。

## 參考基準與證據界線

- 參照 **MetaGPT v0.8.2** 傳統角色概念，不使用最新版 TeamLeader 架構，也不宣稱逐行移植 MetaGPT。
- v0.8.2 以 ProductManager、Architect、ProjectManager 及依設定加入的 Engineer、QaEngineer 組隊。獨立 Reviewer 是本 plugin 為獨立審查增加的設計，不是對原版的等同性宣稱。
- 2026-11-25 已讀原始 repo、目前技能與 DOX；4 項既有封裝測試通過。既有測試不檢查多 agent、事件協定或 CLI 端完整執行。
- 規劃時僅確認 CLI 0.149.1 有 `plugin`、`exec`、`app-server` 入口及桌面聊天有 subagent 工具；這些觀察不能作為 0.149.1 的驗收證據。T1 後的實測版本以 compatibility.md 為準。
- 官方文件支持訂閱登入、App／CLI subagents 及 plugin 封裝；完整實作的雙端行為仍需 T1 驗證。
- T1 的當次實驗證據、版本差異與阻擋狀態以 [compatibility.md](compatibility.md) 為準，不將原先觀察版本當作通過版本。

## 官方來源

查閱日期：2026-11-25；實作時需重新核對變動中的能力。

- [MetaGPT v0.8.2 入口](https://github.com/FoundationAgents/MetaGPT/blob/v0.8.2/metagpt/software_company.py)
- [MetaGPT v0.8.2 Role](https://github.com/FoundationAgents/MetaGPT/blob/v0.8.2/metagpt/roles/role.py)
- [MetaGPT v0.8.2 Environment](https://github.com/FoundationAgents/MetaGPT/blob/v0.8.2/metagpt/environment/base_env.py)
- [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- [Codex 認證](https://learn.chatgpt.com/docs/auth)
- [Plugin 封裝與 marketplace](https://developers.openai.com/plugins/build/plugins)
- [Codex App Server](https://learn.chatgpt.com/docs/app-server)

## 取捨

採用原生 subagents，保留宿主顯示、訂閱及權限模型；代價是原生工具由主 agent 呼叫，不能讓本機狀態程式自行呼叫聊天內的 spawn 工具。邏輯業務拓樸是 Pub/Sub，實際執行拓樸仍是主 agent 與子 agent。

第一版採單一環境寫入者，減少並行交易與損壞恢復的複雜度。第一版不依賴 hooks、常駐服務、App Server 或巢狀 `codex exec`；若原生方案在 T1 不成立，應記錄證據並重新評估適配方案，不能直接換成 API key 或跳過必要端。

Generate 保留 0.5.0 完整三份 Markdown 計畫的接續能力。缺少機器任務 manifest 時，以狹義 `PLAN_IMPORT_REQUESTED` 控制事件交獨立 ProjectManager 轉換，再交 Reviewer 驗證；不要求重新產出 PRD／架構。原始文件不完整或轉換涉及產品決策時暫停，不自動擴大 Generate 授權。
