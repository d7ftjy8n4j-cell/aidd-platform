# P0 与第二阶段验收归档

本分支保存两次交付的说明、恢复程序、原包逐文件 SHA-256 清单以及原始 Git 提交对象。清单中的原始科研快照和含快照的离线包保存在项目交付包内。恢复程序应从对应完整离线包运行。公开开发分支包含各次验收的完整 Git 文件树。GitHub 写入时生成了新的提交元数据，原作者、提交时间、父提交和树保存在 commits/ 中。

在已拉取 research/prometheus-p0 和 research/prometheus-phase2 的 aidd-platform 克隆中，按 P0、第二阶段的顺序运行下列命令。文件参数使用本归档的实际路径。

```sh
git hash-object -t commit -w /path/to/delivery/commits/c7d67bf111fa61c32d06da38371bbbaea882cf88.commit
git hash-object -t commit -w /path/to/delivery/commits/95eb8ecfe44af3749befd0f5b72b72dc8b17e910.commit
git log -2 --oneline 95eb8ecfe44af3749befd0f5b72b72dc8b17e910
```

在已拉取 research/prometheus-core 的 pharm-lab 克隆中运行：

```sh
git hash-object -t commit -w /path/to/delivery/commits/f77108b558713c62c1fa42f6bd9219abd6098232.commit
git show --stat f77108b558713c62c1fa42f6bd9219abd6098232
```
