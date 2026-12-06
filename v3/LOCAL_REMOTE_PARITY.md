# LOCAL_REMOTE_PARITY.md · 本地与远端源码一致性

采集时间：2026-12-06（Asia/Shanghai）
仓库：`https://github.com/d7ftjy8n4j-cell/aidd-platform`

## 1. 结论

远端 `master` 与本地 V3 主线**不一致**，且这不是文档笔误：

| 事实 | master（远端） | v3/round6-baseline（本地/远端分支） |
|---|---|---|
| SHA（核查时） | `2cd3d44d9d0d258759cae2f5cfd09a24921d57ee` | `5c069a8b6fcef1b3e4e42bde9dbf73062ce73645` |
| `v3/` 文件数 | 174 | 266 |
| `v3/tests/test_*.py` | 17 | 63 |
| 十三条研究路线的实现 | 缺 14 个模块，跑不起来 | 全部在位 |

`2cd3d44` 的提交信息是「docs: sync the README that tracks the V3 branch」——
**只有 README 被同步，代码没有**。这是 CI 只跑 307 项、而 README 写 875 项的直接原因：
CI 在 master 上 checkout，collect 到的是残缺的测试集，不是测试变少了。

## 2. 已被报告「远端缺失」的 14 个文件，逐项状态

全部为 `v3/` 下的模块。核查方式：

```
git cat-file -e origin/v3/round6-baseline:v3/<file>   # 远端分支
git ls-files --error-unmatch v3/<file>                # 本地索引
git check-ignore -q v3/<file>                         # 是否被 .gitignore 排除
```

| 文件 | 本地实现 | 远端 master | 远端 V3 分支 | .gitignore 排除 |
|---|---|---|---|---|
| `gnn.py` | 有 | 无 | 有 | 否 |
| `generate.py` | 有 | 无 | 有 | 否 |
| `md.py` | 有 | 无 | 有 | 否 |
| `free_energy.py` | 有 | 无 | 有 | 否 |
| `entities.py` | 有 | 无 | 有 | 否 |
| `resolve.py` | 有 | 无 | 有 | 否 |
| `dataservices.py` | 有 | 无 | 有 | 否 |
| `omics_geo.py` | 有 | 无 | 有 | 否 |
| `eln.py` | 有 | 无 | 有 | 否 |
| `semantic.py` | 有 | 无 | 有 | 否 |
| `rag_index.py` | 有 | 无 | 有 | 否 |
| `paper_outputs.py` | 有 | 无 | 有 | 否 |
| `e2e_demo.py` | 有 | 无 | 有 | 否 |
| `eval_retrieval.py` | 有 | 无 | 有 | 否 |

文档同理：`v3/CARDS.md`、`v3/GAPS.md`、`v3/docs/{GATES,E2E-DEMO,COMPETITION,RAG-EVAL}.md`
在 master 上均不存在，在 V3 分支上均存在。

**没有任何研究成果被 `.gitignore` 错误排除。** 被忽略的只有：
`.pytest_cache/`、各 `__pycache__/`、`v3/frontend/node_modules/`、`v3/frontend/dist/`、
`v3/vendor/`（由 `v3.bootstrap` 按固定 SHA 克隆并校验，不入库）、
`v3/local/`（本地工作区状态：`studio.sqlite`、`llm-ledger.jsonl`、离线数据包、上传文件）。
`v3/local/` 不入库是正确决定——它含有用户上传与本地模型缓存。

## 3. 未推送提交（核查时 29 个，均为真实功能提交）

```
b0444c8 docs: rewrite the README so it matches what the repository can do
bc04a29 docs(v3): write the competition material with its refusals in the body
d24acb2 feat(v3): gate the MM-GBSA number behind a convergence test
79f9614 feat(v3): export an experiment as ycg.eln/1, and say no device is attached
97a651c feat(v3): compare two docking engines, and record why one cannot run
8f27f2a feat(v3): fetch GEO series, and refuse to guess the groups
b220b85 docs(v3): record the replayed archive and the new deterministic count
197605d feat(v3): measure the retrieval claim instead of describing it
070bf8b feat(v3): resolve identifiers against live sources, and make two claims true
03b2806 test(v3): mark the one live-network test so verification is repeatable
4c326b1 feat(v3): give the dose-response fit an interval and a reason to fail
c764e73 feat(v3): make PLIP actually run, and draw what it reports
9ec0719 feat(v3): give the archive a reader — index, member endpoints, outputs centre
c927a4a feat(v3): land the GNN, generation, agent and outputs rounds; fix batch correction
7636086 docs(v3): reconcile the route ledger and harden the worker-drain test
a1bf2cb feat(v3): export a KNIME column schema with every archive
2fd732f feat(v3): draw the two-set target Venn from archived sets, not from the overlap
daf9859 feat(v3): index uploaded papers locally with BM25 and merge duplicates
493574a feat(v3): split the workspace into four centres and expose a system self-check
a8650f0 fix(v3): resolve Open Babel once, for every route, and cover six routes offline
5794b40 docs(v3): record the ensemble-spread round in the changelog
9570373 feat(v3): report ensemble spread as disagreement, not as a confidence interval
acb6749 feat(v3): ship offline data packs and make Office exports byte-stable
03b0e10 feat(v3): show the SHAP attribution in the screening result view
6ca7409 feat(v3): explain the frozen model with permutation SHAP
7419199 feat(v3): report clusters, common core, pharmacophores and chemical space
0066dcb feat(v3): add the batch docking route with explicit box and chain
2c8de75 feat(v3): publish dataset and model cards with every trained model
fdd9c36 checkpoint(v3): protect round-5..6 working tree before P0 continuation
```

远端 `master` 有 1 个提交不在分支里：`2cd3d44`（只改 README）。

## 4. 本轮同步动作

1. 密钥扫描：`git diff origin/master..HEAD` 匹配 `sk-*`、`api_key=`、密码字面量、
   `BEGIN ... PRIVATE KEY` → 0 命中。
2. 提交 1 `16d6596`：修复假设门禁的「提示了却走不通」的出路。
3. 提交 2 `5c069a8`：给归档报告加渲染器版本，复算按归档自己的版本比对。
4. `git push -u origin v3/round6-baseline` → 远端分支 `b0444c8..5c069a8`。
5. 提交 3 `08fa46a`（AUC 定义统一，见 §6）**尚未推送**：GitHub 连接中断
   （`Failed to connect to github.com:443`）。

master 未被改动，未做强制推送，未重写历史。

## 5. 推送后的状态

- `origin/v3/round6-baseline` = `5c069a8`，266 个 `v3/` 文件，14 个模块与 4 份文档齐全。
- `origin/master` 仍为 `2cd3d44`，仍是残缺树。
- CI 只在 `push/pull_request → master` 触发，因此**推分支不会跑 CI**。
  要让 CI 反映真实代码，需要二选一（均待授权）：
  1. 开 PR：`v3/round6-baseline → master`，让 CI 在该 PR 上运行；
  2. 直接把 master 快进到 `v3/round6-baseline`。
- 分支保护仍未启用（仓库设置项，属需授权变更）。

## 6. 本地测试口径（2026-12-06 实跑）

```
python -m pytest v3/tests -q -m "not network"
→ 883 passed, 5 skipped, 1 failed, 9 deselected  (317 s)
  失败项：test_egfr_rf_figure_auc_equals_the_model_card_metric
```

失败已定位并修复（提交 `08fa46a`）：图为梯形法 AUC，模型卡为 sklearn 秩法 AUC，
278 个测试分子中有 3 个分数并列，两种定义差 4.5e-5，同一份交付里出现两个数值。
修复后 `test_figures_model.py` 13 passed，并新增并列分数的回归用例。
修复后未重跑全量（见 §7 阻塞），因此**本轮不宣称「全绿」**。

## 7. 阻塞与未做

| 项 | 状态 | 说明 |
|---|---|---|
| 全量测试重跑 | 未做 | 用户本轮指示「先同步，不复算」 |
| 历史归档离线复算 | 本地不可完整复现 | 本机 sklearn 1.7.2 ≠ 锁定 1.8.0，`egfr_validation` 在「原模型与冻结版本不一致」处止步；CI 用锁定环境才不会止步于此 |
| CI 实跑 | 未触发 | 需 PR 或 master 变更 |
| `08fa46a` 推送 | 阻塞 | GitHub 连接中断，恢复后重试 |

## 8. 复核方式

```
git ls-remote --heads origin
git ls-tree -r origin/v3/round6-baseline v3 --name-only | wc -l     # 266
git ls-tree -r origin/master v3 --name-only | wc -l                 # 174
git log --oneline origin/master..origin/v3/round6-baseline | wc -l
```
