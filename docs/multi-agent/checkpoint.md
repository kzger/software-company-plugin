# 實作與發行檢查點

更新：2026-12-02。

## 目前狀態

- T1–T5 已通過。T5 最終獨立 QA 為 PASS、Reviewer 為 APPROVE_T5，均無 finding。
- App 八案例與 CLI 九個有效分項完成；兩個 CLI 歷史 failed run 保留。沒有仍待續行的原生業務回合，不重派歷史 open intent。
- T6 0.6.0 已完成，獨立 QA PASS／Reviewer APPROVE_T6；隔離 App 服務與 CLI 安裝、五技能啟用、43 檔 ZIP 乾淨解壓及 94 項測試均通過。
- 使用者授權完成 T6，不須為例行可逆操作反覆確認；不能以 API key 或單 agent 模擬角色替代必要能力。

## 來源與驗收差異

- T5 受測 27 檔 package aggregate：`72676262fd9ff1bc90708cc22f9566815693b16aef0c630d083370da1918733f`。
- 0.6.0 release package aggregate：`f18e3f7e6c3a66b119378007989c4bbd06a1abc0df909606b306e3f445a8a8ef`。
- 差異僅 plugin manifest 版本／顯示資訊、package AGENTS 狀態、QA 引用欄位文字澄清三檔；runtime、protocol、registry、schema 與所有技能逐檔 hash 不變。
- 原生角色協定已明定 code 在 input_versions／報告 source；QA artifact_refs 只有本次 tests 與 test-report。不能由 dispatcher 補寫業務 JSON。
- 修改任何行為後必須重新驗證受影響能力，不能直接沿用本次 T5。

## 完成狀態與證據

1. 讀 root AGENTS → docs/AGENTS → handoff → decision／design；改 package／tests 再讀其 DOX。
2. 核對本機 `.runtime/t6/engineer/release-delta.json`、`installation-summary.json` 及最後 ZIP manifest／解壓測試。
3. `.runtime/t6/qa/final.json`、`reviewer/final.json` 均通過；最終完成文字同步後重包只做機械 hash／白名單核對，不改測試 payload。
4. 正式本機發行包為 repository 根目錄 `software-company-0.6.0.zip`，舊 ZIP 保留；未擅自提交、推送或清除使用者既有改動。

本機 `.runtime/t5/` 保留 App／CLI 原始收據、恢復證據與最終報告，`.runtime/t6/` 保留封裝及安裝資料；兩者均忽略追蹤且不納入 ZIP。精確原生身分與歷史操作只查該本機證據，不在團隊發行文件重複私人執行資料。

## 恢復規則

- 日後在原主聊天續行原 run，先查 helper status／inspect_attempt；不確定角色必須確認停止後才重派。
- completed 案例不重跑；failed 不復活。查不到 handle、逾時或主程序退出本身不是角色停止證據。
- 用量／工具／權限暫停的合法恢復需同 root、原輸入／來源不變及明確使用者授權，保留所有計數與歷史。
- 已完成的原生 agent 用 followup_task 接續；新業務角色以最小完整可信 context 啟動，避免複製整段歷史。未執行的檢查不得宣稱通過。
