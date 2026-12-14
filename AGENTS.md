# AGENTS.md

本文件是所有 coding agent（Claude Code、Codex、DeepSeek Harness、Antigravity 等）的项目级入口。
开始任何生成任务前，先阅读 `docs/ai-testgen/WORKFLOW.md`。

## 项目

- 接口自动化框架：pytest + httpx + Pydantic v2 + Schemathesis 4。
- 核心代码在 `api/`、`test_cases/api/`、`scripts/`。
- AI 生成流水线在 `ai_testgen/`，通过 `python -m ai_testgen` 调用。
- 产物**按项目隔离**：

```text
work/api-testgen/<project>/<run-id>/
  inputs/00-prd.md
  spec/01-operations.json
  spec/01-operations-summary.md
  points/02-test-points.yaml
  points/02-test-points.validation.md
  cases/03-generated/
  validation/04-validation.md
  state.json
  manifest.md

test_cases/api/generated/<project>/   # publish 后的最终生成用例
```

## 硬规则

1. **不要跳过阶段审批。** 每个阶段都必须等人工执行 `approve` 后才能进入下一阶段。
2. **不要修改 `state.json` 来绕过门禁。** 审批只能通过 `python -m ai_testgen approve` 完成。
3. **Swagger/OpenAPI 必须用 CLI 解析。** 禁止模型自己记忆或编造接口、operationId、字段、状态码。
4. **只能引用 `spec/01-operations.json` 中存在的 operationId。**
5. **非 GET/HEAD/OPTIONS 接口的测试点必须 `destructive: true`。**
6. **生成物先写入 `work/api-testgen/<project>/<run-id>/`**；审核通过并 `publish` 后才能进入 `test_cases/api/generated/<project>/`。
7. **禁止在生成代码中硬编码真实 token、密码、Cookie。**
8. **禁止开启写操作生产执行。** 不要指向生产环境，不要默认设置 `API_ALLOW_WRITE_OPERATIONS=true` 或 `API_ENABLE_STATEFUL=true`。
9. **测试运行时禁止调用大模型。**
10. **每个阶段完成后必须停止**，输出摘要并等待人工审核，不要自动执行下一阶段。

## 流水线命令

所有命令在项目根目录执行：

```powershell
# 1. 初始化项目 run（导入 Swagger 与 PRD）
python -m ai_testgen init --project order-api --swagger <url-or-file> --prd <prd-file> --run-id <run-id>

# 2. 解析 OpenAPI，产出接口目录
python -m ai_testgen spec --project order-api --run-id <run-id>

# 查看当前阶段与下一步（agent 每次开始前先执行）
python -m ai_testgen status --project order-api --run-id <run-id>
python -m ai_testgen status --project order-api --run-id <run-id> --json

# 3. 人工审核后批准
python -m ai_testgen approve --stage spec --project order-api --run-id <run-id> --note "审核通过"

# 4. agent 按 prompts/02-test-points.md 生成 points/02-test-points.yaml 后，校验测试点
python -m ai_testgen points --project order-api --run-id <run-id>

# 5. 人工审核后批准
python -m ai_testgen approve --stage points --project order-api --run-id <run-id> --note "审核通过"

# 6. 渲染 pytest 草稿
python -m ai_testgen render --project order-api --run-id <run-id>

# 7. 评审/补充断言后校验
python -m ai_testgen validate --project order-api --run-id <run-id>

# 8. 人工审核后批准并发布到 test_cases/api/generated/order-api/
python -m ai_testgen approve --stage cases --project order-api --run-id <run-id> --note "审核通过"
python -m ai_testgen publish --project order-api --run-id <run-id>
```

被退回时使用：

```powershell
python -m ai_testgen reject --stage <spec|points|cases> --project order-api --run-id <run-id> --note "原因"
```

## 阶段与产物

产物都位于 `work/api-testgen/<project>/<run-id>/` 下：

| 阶段 | 产物 | 人工审核重点 |
| --- | --- | --- |
| `init` | `inputs/00-prd.md`、`state.json`、`manifest.md` | PRD 转换是否正确 |
| `spec` | `spec/01-operations.json`、`spec/01-operations-summary.md` | 接口清单、写操作、鉴权方案 |
| `points` | `points/02-test-points.yaml`、`points/02-test-points.validation.md` | 需求映射、请求字段、预期结果、destructive |
| `cases` | `cases/03-generated/*.py`、`cases/03-generated/traceability.md`、`validation/04-validation.md` | 代码、断言、测试数据、敏感信息 |
| `publish` | `test_cases/api/generated/<project>/` | 最终发布内容 |

## 对应 Prompt

- 测试点生成：`prompts/02-test-points.md`
- 生成代码评审与断言补充：`prompts/03-case-review.md`

## agent 行为约定

- 开始前先执行 `python -m ai_testgen status --json` 确认当前项目、当前阶段与产物目录。
- 只写当前阶段允许的文件；不要改 `api/` 核心代码，除非用户明确要求。
- 当前阶段输出完成后，停止并报告：
  1. 写了哪些文件；
  2. 校验命令结果；
  3. 需要人工重点检查的 3–5 个点；
  4. 等待人工审核。
- 未获得人工的 `approve` 前，不要执行 `render`、`validate`、`publish`。
- 不要使用 `--force`、不要手动编辑 `state.json`、不要绕过校验失败。

## 安全

- 不把 `.env`、`secrets.yaml`、真实 token、Cookie 写进生成物。
- PRD 中如含敏感信息，先确认公司允许使用的模型/agent 环境。
- 生成的用例默认带 `generated` 标记，仅在 `RUN_GENERATED_TESTS=true` 时执行。
