# Contributing / 参与贡献

[中文](#中文) · [English](#english)

## 中文

感谢你帮助改进 SmartDohub。这个项目优先接受边界清晰、可离线验证、不包含用户数据的改动。

### 提交 Issue

- Bug 请提供复现步骤、预期结果、实际结果和运行环境。
- 功能建议请说明它解决的创作工作流问题，而不只是新增一个页面或按钮。
- 日志、截图和 fixture 必须删除 Cookie、Token、账号标识、个人路径及未公开内容。

### 提交 Pull Request

1. 从 `main` 创建短期功能分支。
2. 保持改动聚焦，不混入无关重构或格式化。
3. 为行为变化增加或更新离线测试。
4. 运行以下基础检查：

```powershell
python -m compileall app.py server tools
python -m unittest discover -s tests -p "test_*.py" -v
npm ci
npm run build
```

5. 在 PR 中说明行为变化、测试结果、数据兼容性和仍需真实平台验证的部分。

请勿提交 `data/`、`scripts/` 中的运行内容、浏览器配置、凭据或个人文章。

## English

Thank you for improving SmartDohub. The project favors focused changes that can be verified offline and contain no user data.

### Opening an issue

- Bug reports should include reproduction steps, expected behavior, actual behavior, and environment details.
- Feature requests should describe the creator-workflow problem they solve, not only the desired screen or button.
- Remove cookies, tokens, account identifiers, personal paths, and unpublished content from logs, screenshots, and fixtures.

### Opening a pull request

1. Create a short-lived branch from `main`.
2. Keep the change focused and avoid unrelated refactors or formatting churn.
3. Add or update deterministic offline tests for behavioral changes.
4. Run the baseline checks shown in the Chinese section above.
5. Describe behavior changes, test results, data compatibility, and any real-platform validation still required.

Never commit runtime content from `data/` or `scripts/`, browser profiles, credentials, or personal articles.
