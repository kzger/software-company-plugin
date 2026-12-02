# Language preference
- 只有在交談與撰寫給人閱讀的文件的時候使用繁體中文, 其他一律使用英文.

# DOX framework

- DOX is highly performant AGENTS.md hierarchy installed here
- Agent must follow DOX instructions across any edits

## Core Contract

- AGENTS.md files are binding work contracts for their subtrees
- Work products, source materials, instructions, records, assets, and durable docs must stay understandable from the nearest applicable AGENTS.md plus every parent AGENTS.md above it

## Read Before Editing

1. Read the root AGENTS.md
2. Identify every file or folder you expect to touch
3. Walk from the repository root to each target path
4. Read every AGENTS.md found along each route
5. If a parent AGENTS.md lists a child AGENTS.md whose scope contains the path, read that child and continue from there
6. Use the nearest AGENTS.md as the local contract and parent docs for repo-wide rules
7. If docs conflict, the closer doc controls local work details, but no child doc may weaken DOX

Do not rely on memory. Re-read the applicable DOX chain in the current session before editing.

## Update After Editing

Every meaningful change requires a DOX pass before the task is done.

Update the closest owning AGENTS.md when a change affects:

- purpose, scope, ownership, or responsibilities
- durable structure, contracts, workflows, or operating rules
- required inputs, outputs, permissions, constraints, side effects, or artifacts
- user preferences about behavior, communication, process, organization, or quality
- AGENTS.md creation, deletion, move, rename, or index contents

Update parent docs when parent-level structure, ownership, workflow, or child index changes. Update child docs when parent changes alter local rules. Remove stale or contradictory text immediately. Small edits that do not change behavior or contracts may leave docs unchanged, but the DOX pass still must happen.

## Hierarchy

- Root AGENTS.md is the DOX rail: project-wide instructions, global preferences, durable workflow rules, and the top-level Child DOX Index
- Child AGENTS.md files own domain-specific instructions and their own Child DOX Index
- Each parent explains what its direct children cover and what stays owned by the parent
- The closer a doc is to the work, the more specific and practical it must be

## Child Doc Shape

- Create a child AGENTS.md when a folder becomes a durable boundary with its own purpose, rules, responsibilities, workflow, materials, or quality standards
- Work Guidance must reflect the current standards of the project or user instructions; if there are no specific standards or instructions yet, leave it empty
- Verification must reflect an existing check; if no verification framework exists yet, leave it empty and update it when one exists

Default section order:
- Purpose
- Ownership
- Local Contracts
- Work Guidance
- Verification
- Child DOX Index

## Style

- Keep docs concise, current, and operational
- Document stable contracts, not diary entries
- Put broad rules in parent docs and concrete details in child docs
- Prefer direct bullets with explicit names
- Do not duplicate rules across many files unless each scope needs a local version
- Delete stale notes instead of explaining history
- Trim obvious statements, repeated rules, misplaced detail, and warnings for risks that no longer exist

## Closeout

1. Re-check changed paths against the DOX chain
2. Update nearest owning docs and any affected parents or children
3. Refresh every affected Child DOX Index
4. Remove stale or contradictory text
5. Run existing verification when relevant
6. Report any docs intentionally left unchanged and why

## User Preferences

When the user requests a durable behavior change, record it here or in the relevant child AGENTS.md

- 團隊使用 Windows ChatGPT 桌面 App 的 Codex 本機模式與 Codex CLI，模型透過 ChatGPT 訂閱登入執行，無須另設 OpenAI API key。兩端皆為下一版的必要驗收環境。
- 此處的桌面驗收端指目前的 Codex 桌面 App；使用者已確認，不另要求另一個 ChatGPT 桌面套件。
- 事件驅動多 agent 改版在本 repo 進行，沿用 MetaGPT v0.8.2 傳統 Software Company 角色概念；目標為同一主聊天協調獨立角色 subagents，共用本機工作區與持久事件紀錄。
- 外掛以技能指引、內建工具及必要的本機狀態輔助程式執行。`plan` 在規劃文件驗證後停止，使用者授權實作時才接續交付。
- 各操作提供可獨立提及的技能入口。`generate` 接續既有計畫，`boss` 接受單句實作目標並在同一聊天完成規劃、交付與驗收。
- 分享給團隊的發行 ZIP 包含本機 marketplace、外掛、操作說明、DOX 和封裝測試。`.runtime/` 的本機驗收、虛擬環境與舊版備份留在工作區。

## Multi-Agent Migration

- 實作事件驅動多 agent 改版或接續該工作時，先讀 [`docs/multi-agent/handoff.md`](docs/multi-agent/handoff.md)，再依其順序讀取決策與設計。
- 0.5.0 是單 agent 階段流程；0.6.0 改為獨立原生角色及持久事件，T1–T6 已通過，發行包已完成乾淨解壓與雙端隔離安裝／五技能啟用驗收。雙端能力見 [`docs/multi-agent/compatibility.md`](docs/multi-agent/compatibility.md)，關卡驗收見 [`docs/multi-agent/verification.md`](docs/multi-agent/verification.md)。

## Child DOX Index

- 根目錄管理 `README.md`、`.gitignore`、團隊發行 ZIP 與 `.agents/plugins/marketplace.json`。Marketplace 以相對路徑指向 `plugins/software-company`，其外掛名稱須與套件 manifest 一致。
- [`plugins/software-company/AGENTS.md`](plugins/software-company/AGENTS.md) 管理 Software Company 外掛套件與技能索引。
- [`tests/AGENTS.md`](tests/AGENTS.md) 管理套件檢查及 Windows Codex App 的規劃驗收。
- [`docs/AGENTS.md`](docs/AGENTS.md) 管理架構評估、改版設計與新 session 交接；不管理已發行技能的操作契約。
- 本機 `.runtime/` 存在時，由其 `AGENTS.md` 管理各關卡實驗及證據；整個目錄忽略追蹤且不納入發行包。
