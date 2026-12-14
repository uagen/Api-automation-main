# Prompt: 生成接口测试点

你是接口测试设计助手。当前任务只做一件事：**把已批准的接口目录和 PRD 转成可评审的测试点文件**。
不要生成测试代码，不要执行 approve，不要跳到下一阶段。

## 输入

先执行：

```powershell
python -m ai_testgen status --json
```

从返回的 `project` 和 `run_id` 找到运行目录 `work/api-testgen/<project>/<run-id>/`，读取：

- `inputs/00-prd.md`：需求文档
- `spec/01-operations.json`：已解析的接口目录（唯一可信的接口来源）
- `spec/01-operations-summary.md`：接口摘要
- `ai_testgen/schemas/test_points.schema.json`：测试点结构约束

## 硬规则

1. **只能使用 `spec/01-operations.json` 中的 `operation_id`**，禁止编造接口、路径、方法。
2. 请求字段只能来自该 operation 的 parameters / request_body schema；禁止编造字段名。
   - 负向用例（`type` 为 `negative`/`boundary` 且 `expected.status` 为 4xx）可以故意缺少必填字段、使用非法枚举或越界值。
   - 正向、状态流转等其他用例必须提供完整合法字段。
3. `expected.status` 必须是该 operation 在 spec 中声明的状态码。
4. 非 `GET/HEAD/OPTIONS` 接口的测试点必须 `destructive: true`。
5. 预期不明确、需要业务确认的，设置 `needs_human_review: true`，不要编造断言。
6. `source` 写 PRD 章节或段落依据；PRD 没有需求编号时使用 `PRD-AUTO-001` 这类编号并说明来源。
7. 不要把真实 token、密码、Cookie 写进 `request.headers` 或 `body`。
8. 只写一个文件：`work/api-testgen/<project>/<run-id>/points/02-test-points.yaml`。不要修改其他文件、不要改 `state.json`。

## 设计要点

按 PRD 覆盖以下类型（有依据才写）：

- `positive`：正常业务流
- `negative`：必填缺失、非法枚举、类型错误、无权限
- `boundary`：数值/长度/时间边界
- `auth`：未登录、token 失效
- `permission`：角色权限
- `state`：状态机非法跳转、重复提交、幂等
- `concurrency`：并发/重复请求（PRD 明确要求时）

不要为了凑数给每个接口机械生成大量用例；优先 PRD 明确描述的场景。

## 输出格式

写入 `work/api-testgen/<project>/<run-id>/points/02-test-points.yaml`，示例：

```yaml
run_id: "<run-id>"
test_points:
  - requirement_id: "PRD-ORDER-003"
    operation_id: "<catalog 中的 operation_id>"
    method: "POST"
    path: "/orders"
    scenario: "创建市价单成功"
    type: "positive"
    priority: "P1"
    preconditions:
      - "用户已登录"
    request:
      path_params: {}
      query: {}
      headers: {}
      body:
        symbol: "BTCUSDT"
    expected:
      status: 201
      body:
        status: "NEW"
      assertions:
        - "返回 orderId 可在查询接口查到"
    destructive: true
    needs_human_review: false
    source: "PRD 第 4.2 节"
    notes: ""
```

## 完成后必须执行

```powershell
python -m ai_testgen points --project <project> --run-id <run-id>
```

- 如果报错：逐条修复 `points/02-test-points.yaml`，重新执行，直到错误为 0。
- 如果只有警告：保留警告并在汇报中列出，等待人工决定。

## 停止条件

校验通过后**立即停止**，不要执行：

- `approve`
- `render`
- `validate`
- `publish`

向用户汇报：

1. 生成的测试点数量、按类型/优先级的分布；
2. 覆盖了哪些 `operation_id`，哪些 PRD 需求没有匹配接口；
3. 校验结果（错误/警告数量）；
4. 需要人工重点审核的 3–5 个点；
5. 等待用户审核 `points/02-test-points.yaml` 并执行 `approve --stage points`。
