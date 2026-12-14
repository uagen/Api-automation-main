# CLAUDE.md

本项目使用跨 agent 的统一规范，请先阅读：

- `AGENTS.md`
- `docs/ai-testgen/WORKFLOW.md`

开始 AI 测试生成任务前，先执行：

```powershell
python -m ai_testgen status --json
```

严格遵守 `AGENTS.md` 中的审批门禁与安全规则；每个阶段完成后停止并等待人工审核。
