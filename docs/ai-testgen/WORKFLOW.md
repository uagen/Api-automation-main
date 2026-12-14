# AI 接口测试生成流水线（跨 agent）

本流水线与具体 agent 无关：任何能读文件、写文件、执行 Python 的 coding agent 都可以运行。
Claude Code、Codex、DeepSeek Harness、Antigravity 等只需先阅读 `AGENTS.md` 和本文件。

核心原则：

1. **确定性工作交给 CLI**：解析 OpenAPI、Schema 校验、渲染模板、静态检查、审批状态。
2. **语义工作交给 agent**：理解 PRD、提炼业务场景、生成测试点和断言草稿。
3. **审批门禁由代码强制**：未 `approve` 的下一阶段命令会被 CLI 拒绝，不依赖模型自觉。
4. **产物按项目隔离**：不同项目有独立目录，互不覆盖。

---

## 1. 角色分工

| 工作 | 负责方 |
| --- | --- |
| 解析 Swagger/OpenAPI、生成 operation catalog | `python -m ai_testgen spec` |
| 读取 PRD、映射需求到接口、生成测试点 | Agent（LLM） |
| 校验测试点 Schema、接口、字段、状态码 | `python -m ai_testgen points` |
| 渲染 pytest 草稿 | `python -m ai_testgen render` |
| compile / collect / 密钥扫描 / 断言强度 | `python -m ai_testgen validate` |
| 审核、修改、批准、发布 | 人 |
| 复制到 `test_cases/api/generated/<project>/` | `python -m ai_testgen publish` |

---

## 2. 目录结构（按项目保存产物）

每个项目有独立目录，项目下按 run 和阶段分子目录：

```text
work/api-testgen/
└── <project>/
    └── <run-id>/
        ├── inputs/
        │   └── 00-prd.md
        ├── spec/
        │   ├── 01-operations.json
        │   └── 01-operations-summary.md
        ├── points/
        │   ├── 02-test-points.yaml
        │   └── 02-test-points.validation.md
        ├── cases/
        │   └── 03-generated/
        │       ├── test_<operation>.py
        │       └── traceability.md
        ├── validation/
        │   └── 04-validation.md
        ├── state.json
        └── manifest.md
```

发布后的最终用例：

```text
test_cases/api/generated/
└── <project>/
    ├── __init__.py
    ├── test_<operation>.py
    └── traceability.md
```

`work/` 已被 `.gitignore` 忽略；`test_cases/api/generated/<project>/` 是审核后的最终产物。

---

## 3. 状态机

```text
init
  │
  ▼
[spec] --(spec 命令生成)--> waiting_review --(人 approve)--> ready[points]
  │
  ▼
agent 写 points/02-test-points.yaml
  │
  ▼
points 命令校验 --> waiting_review --(人 approve)--> ready[cases]
  │
  ▼
render 命令生成草稿 --> waiting_review[cases]
  │
  ▼
人/agent 评审修改 --> validate 通过 --(人 approve)--> ready_to_publish
  │
  ▼
publish --> published
```

未审批通过时，下游命令会报错：

```text
[ERROR] 阶段 spec 尚未审核通过；请先执行：
  python -m ai_testgen approve --stage spec --project <project> --run-id <run-id> --note "审核通过"
```

---

## 4. 准备

在项目根目录执行，先确认虚拟环境：

```powershell
.\.venv\Scripts\python.exe -m ai_testgen --help
```

为方便书写，下文统一简写为 `python -m ai_testgen`。请确保 `python` 指向 `.venv`，或替换为 `.\.venv\Scripts\python.exe`。

---

## 5. 阶段 0：init

```powershell
python -m ai_testgen init `
  --project order-api `
  --swagger https://api-dev.example.com/openapi.json `
  --prd docs\PRD-订单.md `
  --run-id order-20261214
```

说明：

- `--project` 必填，用于隔离不同项目的产物；支持中文，但不要包含 `\ / : * ? " < > |`。
- `--run-id` 可选，默认时间戳；只能包含字母、数字、点、下划线和连字符。
- `--swagger` 支持 URL 或本地文件（YAML/JSON）。
- `--prd` 支持 `.md` / `.txt` / `.docx` / `.pdf`；PDF 必须是可提取文本的文档，扫描件请先转 Markdown。
- 产物目录：`work/api-testgen/<project>/<run-id>/`
  - `inputs/00-prd.md`：PRD 转换后的 Markdown
  - `state.json`：阶段与审批状态（**禁止手改**）
  - `manifest.md`：run 摘要与下一步

一个项目可以创建多个 run（例如不同版本 PRD 或不同接口文档），它们分别位于：

```text
work/api-testgen/order-api/order-20261214/
work/api-testgen/order-api/order-20261220/
```

---

## 6. 阶段 1：spec

```powershell
python -m ai_testgen spec --project order-api --run-id order-20261214
```

CLI 会：

1. 下载或读取 OpenAPI；
2. 用 `openapi-spec-validator` 校验；
3. 解析 `$ref`，提取 operation catalog；
4. 写入 `spec/01-operations.json` 与 `spec/01-operations-summary.md`；
5. 状态置为 `waiting_review`。

人工审核重点：

- [ ] 接口数量、路径、方法是否符合预期
- [ ] 写操作（非 GET/HEAD/OPTIONS）是否都被标记为 `destructive`
- [ ] 鉴权方案（securitySchemes）是否识别
- [ ] 是否有缺失的 `operationId`（catalog 中 `has_operation_id=false`）
- [ ] 是否有不该暴露的接口

审核通过：

```powershell
python -m ai_testgen approve --stage spec --project order-api --run-id order-20261214 --note "接口清单确认"
```

审核不通过：

```powershell
python -m ai_testgen reject --stage spec --project order-api --run-id order-20261214 --note "缺少 X 接口"
```

---

## 7. 阶段 2：points

当 `spec` 已批准、状态为 `ready` 时，让 agent 按 `prompts/02-test-points.md` 生成测试点：

```text
请阅读 AGENTS.md、docs/ai-testgen/WORKFLOW.md 和 prompts/02-test-points.md，
根据 work/api-testgen/order-api/order-20261214/ 下的
inputs/00-prd.md、spec/01-operations.json 生成
points/02-test-points.yaml，并运行
python -m ai_testgen points --project order-api --run-id order-20261214 校验。
完成后停止，等待我审核。
```

Agent 写出 `points/02-test-points.yaml` 后，执行：

```powershell
python -m ai_testgen points --project order-api --run-id order-20261214
```

CLI 会：

- 按 `ai_testgen/schemas/test_points.schema.json` 校验结构；
- 校验 `operation_id` 是否存在；
- 校验 method/path 是否与 spec 一致；
- 校验 path 参数、必填 query/header、body 必填与未知字段；
- 负向用例（`negative`/`boundary` 且预期 4xx）允许故意缺少必填字段或传未声明字段，作为 warning；
- 校验预期状态码是否在 spec 中声明；
- 校验写操作是否 `destructive: true`；
- 写入 `points/02-test-points.validation.md`。

所有错误修复后才进入 `waiting_review`。

人工审核重点：

- [ ] 需求编号与 PRD 对应
- [ ] `operation_id` 映射正确
- [ ] 请求参数/请求体合理，不包含编造字段
- [ ] 预期状态码和业务断言是否明确
- [ ] 不明确的预期是否标记 `needs_human_review: true`
- [ ] 写操作是否标记 `destructive: true`
- [ ] 测试数据是否会污染共享环境

审核通过后：

```powershell
python -m ai_testgen approve --stage points --project order-api --run-id order-20261214 --note "测试点确认"
```

如果直接修改了 `points/02-test-points.yaml`，需要重新执行：

```powershell
python -m ai_testgen points --project order-api --run-id order-20261214
# 再 approve
```

---

## 8. 阶段 3：cases

```powershell
python -m ai_testgen render --project order-api --run-id order-20261214
```

CLI 会：

- 读取已批准的 `points/02-test-points.yaml`；
- 按 operation 分组生成 `cases/03-generated/test_<operation>.py`；
- 生成 `cases/03-generated/traceability.md`；
- 状态置为 `waiting_review`。

生成代码特点：

- 使用 `api_client` fixture；
- 调用 `api_client.request(..., raise_for_status=False)`，自行断言状态码；
- 带 `@pytest.mark.api`、`@pytest.mark.generated`、`@pytest.mark.requirement(...)`；
- 写操作带 `@pytest.mark.destructive`；
- `needs_human_review=true` 的用例带 `@pytest.mark.needs_review` 与 `@pytest.mark.skip`；
- 业务断言以 `# TODO` 形式留出，需要人工或 agent 按 PRD 补充。

评审方式：

- 人可以直接修改 `cases/03-generated/*.py`；
- 也可以让 agent 阅读 `prompts/03-case-review.md` 后补充断言；
- 目标：每个用例至少有状态码断言 + 关键业务断言。

校验：

```powershell
python -m ai_testgen validate --project order-api --run-id order-20261214
```

CLI 会：

- `compileall`；
- `pytest --collect-only`；
- 扫描明文密钥；
- 检查断言强度（仅状态码断言给 warning）；
- 复核写操作 `destructive` 标记；
- 写入 `validation/04-validation.md`。

校验通过后人工批准：

```powershell
python -m ai_testgen approve --stage cases --project order-api --run-id order-20261214 --note "代码与断言确认"
```

注意：

- `validate` 必须先通过才能 `approve --stage cases`。
- 如果修改了生成代码，重新运行 `validate`。
- 生成的用例默认带 `generated` 标记，不会被执行；只有设置 `RUN_GENERATED_TESTS=true` 才运行。

---

## 9. 阶段 4：publish

```powershell
python -m ai_testgen publish --project order-api --run-id order-20261214
```

前置条件：

- `spec`、`points`、`cases` 均已 `approve`
- `validation_passed=true`

CLI 会把 `cases/03-generated/*.py` 与 `traceability.md` 复制到：

```text
test_cases/api/generated/order-api/
```

执行生成用例：

```powershell
$env:RUN_GENERATED_TESTS = "true"
.\.venv\Scripts\python.exe -m pytest test_cases\api\generated\order-api -v
```

仍需遵守安全约束：写操作只允许在隔离测试环境运行，且不要默认打开 `API_ALLOW_WRITE_OPERATIONS` / `API_ENABLE_STATEFUL`。

---

## 10. 查看状态

```powershell
python -m ai_testgen status --project order-api --run-id order-20261214
python -m ai_testgen status --project order-api --run-id order-20261214 --json
```

`status --json` 适合 agent 解析。输出包含：

- `project`
- `run_id`
- `current_stage`
- `status`
- `approved`
- `validation_passed`
- `next_action`

也可以省略 `--project` / `--run-id`：

- 不传任何参数：使用 `work/api-testgen/latest.txt` 中记录的最新 `project/run-id`；
- 只传 `--project`：使用该项目下最近一次 run；
- 只传 `--run-id`：在所有项目中查找唯一匹配（重名时需补 `--project`）；
- `--run-id <project>/<run-id>`：完整引用。

---

## 11. 退回与修改

```powershell
python -m ai_testgen reject --stage points --project order-api --run-id order-20261214 --note "映射错误"
```

退回会清除该阶段及后续阶段的审批记录，并重置 `validation_passed`。

修改后重新执行对应阶段命令：

| 退回阶段 | 修改后重新执行 |
| --- | --- |
| `spec` | `python -m ai_testgen spec --project <project> --run-id <run-id>` |
| `points` | `python -m ai_testgen points --project <project> --run-id <run-id>` |
| `cases` | `python -m ai_testgen validate --project <project> --run-id <run-id>` |

---

## 12. 测试点格式

完整 Schema：`ai_testgen/schemas/test_points.schema.json`

示例：

```yaml
run_id: order-20261214
test_points:
  - requirement_id: "PRD-ORDER-003"
    operation_id: "create_order_orders_post"
    method: "POST"
    path: "/orders"
    scenario: "创建市价单成功"
    type: "positive"
    priority: "P1"
    preconditions:
      - "用户已登录"
      - "账户余额充足"
    request:
      path_params: {}
      query: {}
      headers: {}
      body:
        symbol: "BTCUSDT"
        side: "BUY"
        type: "MARKET"
        amount: "0.01"
    expected:
      status: 201
      body:
        orderId: "integer"
        status: "NEW"
      assertions:
        - "返回的 orderId 能在查询接口中查到"
        - "订单状态为 NEW"
    destructive: true
    needs_human_review: false
    source: "PRD 第 4.2 节"
    notes: ""
```

字段说明：

| 字段 | 说明 |
| --- | --- |
| `requirement_id` | PRD 需求编号；PRD 没有编号时由 agent 分配 `PRD-AUTO-001` 等，并在 `source` 写章节 |
| `operation_id` | 必须来自 `spec/01-operations.json` |
| `type` | `positive/negative/boundary/auth/permission/state/concurrency/other` |
| `priority` | `P0/P1/P2/P3` |
| `request.path_params/query/headers/body` | 只能使用 spec 中声明的字段；负向 4xx 用例例外 |
| `expected.status` | 必须是 spec 中声明的状态码 |
| `expected.body/assertions` | 业务预期，渲染为 TODO 注释 |
| `destructive` | 非 GET/HEAD/OPTIONS 必须为 `true` |
| `needs_human_review` | 预期不明确时设为 `true`，生成用例会默认 skip |

---

## 13. agent 通用提示模板

给任何 agent 都可以用这段话启动：

```text
请先阅读项目根目录的 AGENTS.md 和 docs/ai-testgen/WORKFLOW.md。
执行 python -m ai_testgen status --json 查看当前项目与阶段。
只执行当前允许的阶段；完成后停止并报告：
1. 修改/新增了哪些文件；
2. 校验命令和结果；
3. 需要我重点审核的 3-5 个点。
不要执行 approve，不要跳到下一阶段。
```

不同工具的入口：

| 工具 | 入口 |
| --- | --- |
| Claude Code | `CLAUDE.md` → `AGENTS.md` |
| Codex | 根目录 `AGENTS.md` |
| DeepSeek Harness | 根目录 `AGENTS.md`（确认其读取链） |
| Antigravity 2.0 | 根目录 `AGENTS.md` |
| 其他 | 显式要求读取 `AGENTS.md` 与 `docs/ai-testgen/WORKFLOW.md` |

---

## 14. 安全红线

- 禁止把 `API_ALLOW_WRITE_OPERATIONS`、`API_ENABLE_STATEFUL` 默认设为 `true`。
- 禁止指向生产环境。
- 生成物不得包含真实 token、密码、Cookie、API Key。
- PRD 可能含敏感信息，确认模型/agent 环境符合公司数据要求。
- 测试运行时禁止调用大模型。
- `state.json` 只能由 CLI 修改。
- 审批只能由人执行；agent 不得代劳。
