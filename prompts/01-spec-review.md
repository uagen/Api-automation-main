# Prompt: 接口目录审核

`python -m ai_testgen spec` 已生成接口目录。当前任务只做只读审核，不写任何文件。

## 输入

先执行：

```powershell
python -m ai_testgen status --json
```

从返回的 `project` 和 `run_id` 找到运行目录 `work/api-testgen/<project>/<run-id>/`，读取：

- `spec/01-operations.json`
- `spec/01-operations-summary.md`

## 审核清单

- 接口总数、路径、方法、标签是否合理
- 非 GET/HEAD/OPTIONS 接口是否都标记为 `destructive: true`
- `security_schemes` 是否识别出鉴权方式
- 是否存在 `has_operation_id: false` 的接口（缺少 operationId，后续引用稳定性会下降）
- 是否存在 `$ref` 未解析（catalog 中出现 `_unresolved`）
- 是否有明显不应该暴露给测试的接口
- `servers` 是否与目标环境一致

## 输出

只输出审核报告，不修改文件，不执行 approve：

1. 接口统计；
2. 发现的问题与建议；
3. 需要人工确认的 3–5 个点；
4. 建议：通过 / 退回并说明原因。
