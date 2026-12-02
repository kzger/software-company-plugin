# Software Company 外掛套件

## 用途

- 提供可從 Codex App 或 CLI 安裝的 Software Company 工作流程。

## 責任範圍

- 本層管理 `plugin.json` 的識別、版本、桌面本機執行設定與顯示資訊。根層管理 marketplace。

## 本地契約

- 套件包含技能、角色契約、協定及本機輔助程式，使用 Codex App／CLI 的 ChatGPT 訂閱、工作階段與工作區。
- `plugin.json` 的名稱須與 marketplace 一致。總入口與四個模式入口各在 `skills/` 下提供一份 `SKILL.md`。
- 0.6.0 採事件驅動共享環境與六個獨立原生角色；規劃／實作授權界線由 skills 與 roles 管理。發行封裝與安裝驗收以根目錄發行文件為準。

## 工作指引

- 變更套件識別或封裝時同步檢查 marketplace、README 與套件測試。

## 驗證

- 在根目錄執行 `python -X utf8 -m unittest discover -s tests -v`。

## 子層 DOX 索引

- [技能入口](skills/AGENTS.md) 管理可供 Codex 探索的模式入口與共用流程的索引。
- [角色契約](roles/AGENTS.md) 管理六角色、事件 producer／subscriber 與模式路由。
- [協定結構](schemas/AGENTS.md) 管理 envelope、版本引用與任務 manifest。
- [本機輔助程式](scripts/AGENTS.md) 管理協定驗證；不執行模型。
