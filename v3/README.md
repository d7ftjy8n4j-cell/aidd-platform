# 药尘光 V3.0 · PROJECT PROMETHEUS

本地单用户科研工作站支持甘草与糖尿病交集分析、EGFR 参考分子核查、EGFR 骨架留出建模、PPI 与富集、DAPK1 参考重对接、EGFR 独立测定核验。已完成任务可导入配对实验数据并归档审核记录。

[最新验收总表](ACCEPTANCE.md) · [实验数据回流](PHASE3.md) · [EGFR 独立验证与复算](PHASE4.md)

## 从 GitHub 源码启动

在仓库根目录创建并激活独立的 Python 3.12 虚拟环境，使用 Node.js 22.12 或以上的 22.x 版本。首次准备依赖和固定的 Pharm-Lab 检出需要联网。

```sh
python -m pip install -r v3/requirements.txt
python -m v3.bootstrap
npm ci --prefix v3/frontend
npm run build --prefix v3/frontend
python -m v3.start
```

打开 http://127.0.0.1:8000 。可使用人工拟定计划运行案例。

## 从第二阶段离线交付包启动

解压交付包后，在解压目录运行 `python restore.py`。它在独立的 workstation 目录恢复 V3 Git 提交、Pharm 基线和已构建网页；首次恢复无需联网。若目录已经存在，脚本不会覆盖。然后进入 workstation。除创建隔离环境与安装依赖外，不需要改源码。

Windows PowerShell：

```powershell
cd workstation
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r v3/requirements.txt
.\.venv\Scripts\python.exe -m v3.start
```

Linux：

```bash
cd workstation
python3.12 -m venv .venv
.venv/bin/python -m pip install -r v3/requirements.txt
.venv/bin/python -m v3.start
```

在浏览器打开 http://127.0.0.1:8000 。选择示例问题，生成计划或明确选用人工拟定，检查研究路线、理由和审核人后运行。任务完成可查看报告、来源和下载科研包。科研新算需要实际数据库访问。已有包的离线复算无需联网、模型服务或 API 密钥。重对接复算另需安装同版本 vina 和 obabel 并加入 PATH。运行目录默认 v3/local，可通过 YCG_WORKSPACE 指定。

## 计划生成与本地模型

工作台默认连接 http://127.0.0.1:18081/v1 。可在启动工作台前设置 YCG_LLM_BASE_URL、YCG_LLM_MODEL 和可选的 YCG_LLM_API_KEY；变量只在后端读取。外部 Provider 会收到研究问题；本轮验证使用本地 llama.cpp CPU server 和 Qwen2.5-1.5B-Instruct Q4_K_M，GGUF 来源与摘要见 THIRD_PARTY_NOTICES.md。文件需单独获取。示例命令：

```bash
llama-server -m qwen2.5-1.5b-instruct-q4_k_m.gguf --alias local -t 3 -c 2048 --port 18081 --host 127.0.0.1 --jinja
```

计划接口要求服务端支持 chat/completions 和原生 function tool calls。无工具调用或返回非法参数时会提示失败。人工模式可独立使用。模型可误解问题，研究者需检查原始提案与实际执行路线。

## 复算与开发

在 workstation 根目录，使用已安装依赖的虚拟环境 Python：

```bash
python -m v3.archive ../cases/network.zip
python -m v3.archive ../cases/redock.zip
python -m v3.archive ../cases/gancao-t2d.zip
python -m v3.archive ../cases/egfr-scaffold-rf.zip
python -m v3.demo target new-reference.zip --method manual
```

复算命令直接读取随包原始字节。最后的 demo 命令要求工作台和 Worker 已启动，输出文件名须是新的。demo 会明确使用“自动化工程验收”作为审批标识。

源码开发时可运行 `python -m v3.bootstrap` 准备 Pharm 检出。在 v3/frontend 运行 `npm ci`、`npm run build`。API 和 Worker 可分别用 `python -m uvicorn v3.api:app --host 127.0.0.1` 和 `python -m v3.worker` 启动。用 `python -m pip install pytest` 后运行 `python -m pytest -q v3/tests`。旧 AIDD、Pharm 回归分别按各仓 requirements 在独立环境运行，版本见 BASELINE.md。

ZIP 的 manifest.json 包含文件摘要、软件与计算源码版本；source-index.json 对应 sources 中的原始字节。参考物报告、实验建议及骨架留出报告的原始证据均可从中定位。案例结果保存于 cases；复制、改动和公开展示前请阅读授权说明。
