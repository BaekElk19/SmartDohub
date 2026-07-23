# SmartDohub 独立迁移清单

## 状态

已完成。`SmartDohub/` 现在可以作为单独目录交付，运行根固定在项目自身目录内；抖音采集依赖、转写 adapter、内容闭环文件、独立启动脚本和脱敏打包脚本都已落入 `SmartDohub/`。

## 已完成改造

1. 路径内聚
   `app.py` 现在以内置 `APP_ROOT` 作为运行根，数据、静态资源、vendor、脚本、预测文件都从 `SmartDohub/` 内部解析。
2. 运行依赖迁入
   抖音 API 已复制到 `vendor/`，转写入口已复制到 `tools/transcribe/whisper/`。
3. 内容闭环文件迁入
   `scripts/*.md`、`predictions/*.md`、`candidates.md`、`benchmark.md`、`STATUS.md`、`WORKFLOW.md`、`rubric_notes.md`、`.cheat-state.json` 已同步到项目根。
4. 独立环境脚本
   新增 `requirements.txt`、`bootstrap.ps1`、`run.ps1`、`package.ps1`。
5. 说明文档更新
   `README.md` 已改成相对运行方式，不再依赖本机绝对路径。

## 当前目录形态

```text
SmartDohub/
  app.py
  adapters.py
  provider_router.py
  requirements.txt
  bootstrap.ps1
  run.ps1
  package.ps1
  vendor/
  tools/transcribe/whisper/
  data/
  scripts/
  predictions/
  dist/
```

## 脱敏规则

打包时默认排除：

- `node_modules/`
- `.venv/`
- `__pycache__/`
- `logs/`
- `data/edge-cookie-profile/`
- `data/wechat_sidecar/.venv/`
- `.codex-server.err.log`
- `.codex-server.out.log`
- `*.pyc`

打包后额外删除：

- `data/llm_config.json`
- `data/cookie_sync_state.json`
- `data/wechat_config.json`
- `data/wechat_sidecar/wechat-download-api/.env`

## 复验命令

静态检查：

```powershell
cd SmartDohub
rg -n "legacy parent-root markers" app.py README.md tools
```

把 `legacy parent-root markers` 替换成你本地约定的旧路径特征；预期无结果。

隔离启动：

```powershell
cd SmartDohub
.\bootstrap.ps1
.\run.ps1
```

接口抽查：

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/authors | ConvertTo-Json -Depth 4
Invoke-RestMethod http://127.0.0.1:8765/api/cheat/dashboard | ConvertTo-Json -Depth 4
Invoke-RestMethod http://127.0.0.1:8765/api/cheat/profiles | ConvertTo-Json -Depth 4
```

脱敏打包：

```powershell
cd SmartDohub
.\package.ps1
```

输出：

```text
SmartDohub/.tmp/SmartDohub-package.zip
```
