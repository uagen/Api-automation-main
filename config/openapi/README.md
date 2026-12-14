# OpenAPI 文档目录

把 Swagger/OpenAPI 文件放在这里，例如：

```text
config/openapi/api.yaml
```

然后：

1. 校验文档：

   ```powershell
   .\.venv\Scripts\python.exe scripts\validate_spec.py config\openapi\api.yaml
   ```

2. 在 `.env` 中配置：

   ```dotenv
   API_OPENAPI_PATH=config/openapi/api.yaml
   API_BASE_URL=https://api-dev.example.com
   ```

3. 可选：生成 Pydantic 模型：

   ```powershell
   .\.venv\Scripts\python.exe scripts\generate_models.py `
     config\openapi\api.yaml `
     api\schemas\generated.py
   ```

也可以不使用本地文件，直接在 `.env` 中配置 `API_OPENAPI_URL`。
