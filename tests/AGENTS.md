# 外掛驗證

## 用途

- 驗證 Codex App 外掛的封裝與技能參考。

## 責任範圍

- `test_company.py` 驗證 marketplace、manifest、五個技能入口及共用參考文件。
- 套件連結與 dispatcher JSON request 範例亦須解析並對照實際 helper 公開介面，不能只檢查口號文字。
- `test_protocol.py` 驗證全部事件路由、可信身分、提案、模式、任務依賴與完成條件。
- `test_environment.py` 以磁碟 SQLite 驗證交易、跨 run lease、宿主身分／恢復、退回上限、快照／失效與模式關卡；測試角色收據是測試 fixture，不替代 T5 的原生宿主驗收。
- HostPauseRecoveryTests 驗證狹義宿主暫停續行、舊 DB 的稽核結構新增、冪等／衝突與歷史／計數保留；不得讓恢復繞過來源、身分或上限。
- DispatchIsolationTests 驗證 v2 attempt／dispatch 綁定、晚到及跨執行重播的無副作用拒絕、空 followup／async、回合預留與 v1 sidecar 遷移；不宣稱可在缺少公開 native ID 時獨立證明宿主原文新鮮度。
- `fixtures/software-company-t1/SKILL.md` 是可複製至本機實驗工作區 `.agents/skills/software-company-t1/` 的最小宿主能力技能；不是正式套件入口。

## 本地契約

- 離線封裝檢查使用 Python 標準函式庫。外掛安裝和執行使用 Codex App。
- App 驗收在 Windows 本機工作區核對 `plan` 的三份文件及停止範圍。
- 發行 ZIP 在乾淨目錄解壓後再跑封裝測試，並以隔離的 Windows Codex App 服務核對 marketplace 探索、安裝、技能啟用及額外驗證需求。

## 工作指引

- 封裝測試維持精確正式檔案白名單，包含技能、角色、schema 與輔助程式；不得放寬為任意檔案。載入輔助程式測試時停用 bytecode，發行 ZIP 亦須排除快取。
- T1 的原生角色與訂閱登入驗收使用真實 App／CLI，結果寫入 `docs/multi-agent/compatibility.md`，原始資料放 `.runtime/t1/`。離線測試不替代宿主實驗。

## 驗證

- 在專案根目錄執行 `python -X utf8 -m unittest discover -s tests -v`。

## 子層 DOX 索引
