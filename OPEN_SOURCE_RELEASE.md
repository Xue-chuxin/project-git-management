# GitHub 开源发布清单

1. 确认 README.md 内容准确。
2. 确认 LICENSE 中的版权名称是否要从 `duomu` 改成个人名或组织名。
3. 运行测试：

```bash
python3 -m unittest discover -s tests -v
```

4. 初始化并提交：

```bash
git init -b main
git add -A
git commit -m "feat: open source project git management skill"
```

5. 在 GitHub 创建 public 仓库：`project-git-management`。
6. 推送：

```bash
git remote add origin git@github.com:<owner>/project-git-management.git
git push -u origin main
```
