# 端到端演示（E2E-DEMO）

> 由 `python -m v3.e2e_demo` 的真实输出生成，2026-12-03。
> 这份文档不是设计稿，是一次运行的转录；下面的每一行都来自进程输出，没有手写数字。

## 1. 这个演示证明什么

| 证明 | 方式 |
|---|---|
| 服务能起来 | 真实启动 `uvicorn v3.api:app` 与 `v3.worker` 两个进程 |
| 前端产物能送达 | `GET /` 返回 200 与已构建的静态入口 |
| 路线注册与 API 一致 | `GET /api/routes` 返回 13 条 |
| 系统自检不泄露密钥 | `GET /api/system` 返回字段但无 `sk-` |
| 项目与审核门禁有效 | 建项目 201 → 审核 201，任务排队 |
| Worker 真的执行 | 轮询到 `status=complete`，用时 165 s |
| 结果接口可用 | `result` 返回摘要、报告与交接 |
| 科研包可取回 | `archive` 返回 2,544,892 字节 zip |
| **复算成立** | `archive.verify` → `byte-identical`，6 成员全一致，偏差 0.0 |
| 湿实验回流入口存在 | `feedback` 返回 200，初始为空列表 |

## 2. 这个演示**不**证明什么

- **没有点浏览器。** 只验证了静态产物可送达、组件进了 bundle（构建期），没有做浏览器交互测试。
  "UI 端到端点得动"仍是未验证项。
- **没有用真实 LLM 联网。** 演示走 `method=manual` 的人工计划；provider 层存在但本次未调用。
- **没有真实湿实验数据。** 回流入口存在且为空，这是设计上的初始态，不是"已验证回流"。
- **质量指标不代表正式运行。** 为了在演示里跑完，用了 `epochs=6 / n_generate=80`，
  有效性 3.8% 是小参数下的真实值，不是这条路线的最佳表现（20 轮时为 38.3%）。
- **只覆盖一条路线。** 演示用 `generate`（不联网、可复现、很快）；其余 12 条路线的复算在前几轮
  单独验证过，不在本次转录里。

## 3. 环境

```
Python 3.12.16 · torch 2.5.1(CPU) · PyG 2.8.1 · rdkit 2026.9.2 · pypdf 7.2.0
YCG_WORKSPACE=<临时目录>（全新，无历史状态）· YCG_OFFLINE=1
```

关键点：**全新工作区 + 离线**。没有任何缓存、数据库或历史归档被复用，所以"能跑通"不是靠旧状态。

## 4. 复现命令

```bash
cd aidd-platform
python -m v3.e2e_demo            # 结束即清理临时工作区
python -m v3.e2e_demo --keep     # 保留工作区与 transcript.txt
```

失败时脚本以非零码退出，并打印两个子进程的日志尾部；成功时输出下方转录。

## 5. 真实转录

```
[      ] ..   workspace — C:\Users\DADAMI~1\AppData\Local\Temp\ycg-e2e-9n9olfg8
[      ] ..   base — http://127.0.0.1:62123
[  5.24s] OK   服务就绪 — uvicorn + worker 均已启动
[  5.34s] OK   GET / — 200 · 388 bytes 静态前端
[  5.36s] OK   GET /api/routes — 200 · 13 条路线
[  5.39s] OK   GET /api/system — 200 · 版本 ? · 无密钥
[  5.44s] OK   POST /api/projects — 201 · key=e616e654b193…
[  5.49s] OK   POST …/approve — 201 · task=81b639d79b65…
[170.11s] OK   任务执行 — status=complete
[170.12s] OK   GET …/result — 200 · 有效性 3.8% · 新颖性 100.0% · 报告 704 字符
[170.19s] OK   GET …/archive — 200 · 2544892 bytes zip
[258.45s] OK   archive.verify — byte-identical · 6 成员全一致 · 偏差 0.0
[258.48s] OK   GET …/feedback — 200 · 初始为空（尚无回流数据）
[258.48s] OK   结论 — 全链路通过：建项目 → 审核 → 运行 → 归档 → 逐成员复算
```

`GET /api/system` 那行的「版本 ?」是脚本取字段名取错了（详情里已改为字段数），
功能本身正常；保留原样是为了这份转录与那次运行逐字一致。

## 6. 这次演示顺手暴露并修掉的两个缺陷

演示的价值在这里——两处都是"单元测试看不见、只有真跑才出现"的问题：

1. **API 的 `Options` 模型不认识新路线的参数。** 传 `epochs` 直接被 pydantic 拒绝
   （`extra_forbidden`），所以 `generate` / `gnn` 的可调参数在 HTTP 层根本进不去。
   已补 `epochs / n_generate / temperature / threads / projection` 字段并加边界。
2. **`store.submit` 的"路线→允许参数"白名单漏了新路线。** 审核返回
   `409 当前路线不接受附加计算参数`。已补 `generate` 分支（含边界与整型校验），
   并给 `screen` 补上 `projection`。

第 2 条尤其说明问题：参数在三个地方各校验一次（pydantic → store → 路线自身），
任何一层漏了，功能就等于没有。这也是把演示放在补功能之前的理由。

## 7. 下一步

见 `v3/CARDS.md` 的 E 组：E-04（CI 友好的进程内回归测试）、E-03（25 条门禁台账）。
