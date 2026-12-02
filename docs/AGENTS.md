# Purpose

- 保存供人與後續 agent 使用的架構決策、實作規格及交接文件。

# Ownership

- 本層管理 `multi-agent/` 的改版規劃。執行中的技能契約由 `plugins/software-company/` 管理。

# Local Contracts

- 區分已驗證的現況、採用的設計與尚待驗證的假設。規劃文件不能作為已實作或已通過測試的證據。
- 人閱讀的說明使用繁體中文；協定識別字、欄位、程式範例及命令使用英文。
- 需求、事件與任務識別字保持穩定，讓交接與驗收可以引用。

# Work Guidance

- 新 session 接續多 agent 改版時，從 `multi-agent/handoff.md` 開始；修改規格時同步檢查決策、設計與任務清單的一致性。
- `multi-agent/compatibility.md` 保存 T1 已測版本、認證方法、原生角色身分與關卡狀態；本機原始證據留在 `.runtime/t1/`。
- `multi-agent/verification.md` 保存 T2 起各關卡的實際驗證、快照識別與限制；不把歷史快照的通過沿用為新版驗收。
- `multi-agent/checkpoint.md` 保存上下文精簡與長時間驗收的執行檢查點，包括未完成 native dispatch、原 run／attempt、背景 CLI 與下一步；續行先核對當前狀態再動作。

# Verification

- 根目錄既有封裝檢查：`python -X utf8 -m unittest discover -s tests -v`。此命令不驗證文件中的未實作能力。

# Child DOX Index

- 本層直接管理 `multi-agent/`，目前無子層 AGENTS.md。
