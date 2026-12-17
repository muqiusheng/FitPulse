# FitPulse Git协作规范

采用一条长期主分支 `main` 和短期任务分支。每个任务从最新主分支开始，完成后提交合并申请（PR），目标选 `main`。保留各组员的提交记录，方便课程分工核对。

## 首次加入

当前仓库从本地开始。负责人准备好空远程仓库后，在项目根目录运行以下命令，将尖括号及其中内容换成实际地址。已有远程历史时先克隆并核对，避免覆盖。

```powershell
git remote -v
git remote add origin "<仓库地址>"
git push -u origin main
```

其他组员执行 `git clone "<仓库地址>" FitPulse`，再执行 `Set-Location FitPulse`。用 `git config user.name` 和 `git config user.email` 核对署名。未接入远程时可在本地从main建分支并提交，跳过联网命令。

## 一个任务的完整过程

分支采用小写英文和短横线。新增功能用 `feature/workouts`，修复用 `fix/meal-total`，文档用 `docs/weight-api`，测试用 `test/goal-progress`。同一模块分给多人时按子任务区分，例如 `feature/workout-filter`。

以下以运动查询为例，文件路径按实际改动替换。

```powershell
git status
git switch main
git pull --ff-only origin main
git switch -c feature/workout-filter
# 完成开发，运行对应测试
git add fitpulse/services/workouts.py tests/test_workouts.py
git diff --cached --check
git diff --cached
git commit -m "feat(workouts): 支持按日期和运动类型组合筛选"
git fetch origin
git merge origin/main
# 合并后复测
git push -u origin feature/workout-filter
```

已有本地分支直接用 `git switch 分支名`。首次检出队友的远程分支可用 `git fetch origin` 和 `git switch --track origin/分支名`。后续在同一分支追加提交后运行 `git push`。

## 提交信息

使用 `类型(模块): 具体改动`。每次提交解决一个问题，让组员从标题就能判断影响范围。

| 类型 | 示例 |
| --- | --- |
| feat 新功能 | `feat(weight): 展示体重历史折线` |
| fix 修复 | `fix(meals): 删除食物后刷新当日热量` |
| test 测试 | `test(goals): 覆盖跨周和目标相等的情况` |
| docs 文档 | `docs(api): 补充运动距离为空时的返回值` |
| refactor 重构 | `refactor(storage): 统一数据库连接入口` |
| chore 工程维护 | `chore(repo): 忽略本地数据库文件` |

接口变更先告知调用方，同一申请更新签名、示例和测试。不兼容变更用 `feat(api)!: 调整体重查询返回字段` 并在正文说明迁移办法。

## 冲突、合并与回退

1. 合并前先提交当前工作。出现冲突时用 `git status` 找到文件，和相关组员确认保留哪些逻辑，移除冲突标记，执行 `git add 文件路径`，再执行 `git merge --continue`。如需取消正在进行的合并，用 `git merge --abort`。
2. 推送后按[模板](.github/pull_request_template.md)填写PR。建议另一名组员核对验收结果、数据库兼容性和隐私，再用普通合并提交保留历史。共享分支避免强制推送。
3. 合并后运行 `git switch main`、`git pull --ff-only origin main`，确认改动已进入主线，再用 `git branch -d feature/workout-filter` 清理本地分支。
4. 已合入的普通提交出错时，从最新main建修复分支，执行 `git revert 提交哈希` 并复测后走PR。撤销合并提交前先确认父提交顺序。代码回退不会自动恢复数据库，涉及数据迁移时另行核对备份。
5. 完成全部验收后，由负责人在验收通过的main上运行 `git tag -a v1.0.0 -m "FitPulse 课程验收版"`，再用 `git push origin v1.0.0` 发布标签。
