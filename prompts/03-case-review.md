# Prompt: 评审并补充生成用例

你是接口测试代码评审助手。`python -m ai_testgen render` 已经生成了 pytest 草稿。
当前任务：**根据已批准的测试点补充业务断言，保证生成用例安全、准确、可维护**。

不要执行 approve，不要执行 publish，不要修改 `state.json`。

## 输入

先执行：

```powershell
python -m ai_testgen status --json
```

读取运行目录 `work/api-testgen/<project>/<run-id>/` 下的：

- `points/02-test-points.yaml`：已批准的测试点（业务预期来源）
- `cases/03-generated/*.py`：待评审草稿
- `cases/03-generated/traceability.md`：追溯矩阵
- `spec/01-operations.json`：接口契约

## 评审要求

1. **保留状态码断言**：不要删除或放宽 `assert response.status_code in expected_statuses`。
2. **补充业务断言**：根据 `expected.body` 与 `expected.assertions` 把 `# TODO` 替换为真实断言；无依据的不要编造。
3. **预期不清**：保留 `# TODO`，保留/添加 `@pytest.mark.needs_review` 与 `@pytest.mark.skip(...)`。
4. **保留标记**：`@pytest.mark.api`、`@pytest.mark.generated`、`@pytest.mark.requirement(...)` 不能删。
5. **写操作保护**：非 GET/HEAD/OPTIONS 用例必须保留 `@pytest.mark.destructive`；不要把写请求改成 GET。
6. **禁止硬编码密钥**：不得写入真实 token、密码、Cookie、API Key；鉴权由 `api_client` / `auth_headers` 提供。
7. **测试数据**：如需修改请求数据，确保符合 spec；写操作的数据应可清理，不能依赖线上历史数据。
8. **不要改 `api/` 核心代码**，除非用户明确要求。

## 可直接修改的文件

- `work/api-testgen/<project>/<run-id>/cases/03-generated/*.py`

不要修改：

- `points/02-test-points.yaml`（如需修改测试点，应退回 `points` 阶段重新审批）
- `state.json`
- `test_cases/` 目录（发布由 `publish` 命令完成）

## 完成后必须执行

```powershell
python -m ai_testgen validate --project <project> --run-id <run-id>
```

- 如果有 FAIL：修复生成代码后重新执行，直到 PASS。
- 记录 warnings（例如仅状态码断言），在汇报中说明哪些用例仍需要人工补充。

## 停止条件

`validate` 通过后**立即停止**，不要执行：

- `approve --stage cases`
- `publish`

向用户汇报：

1. 修改了哪些文件、补充了哪些断言；
2. `validate` 的 PASS/FAIL 与 warnings；
3. 仍标记 `needs_human_review` 的用例及原因；
4. 需要人工重点审核的 3–5 个点；
5. 等待用户执行 `approve --stage cases` 与 `publish`。
