# 尚待解决的外部条件

0. ~~PDF 解析后端缺失~~ **已解除（2026-12-03）**：内网镜像返回 `versions: none`，改用官方源
   `pip install -i https://pypi.org/simple --no-deps pypdf` 装上 `pypdf 7.2.0`。
   真实 PDF 已实跑：matplotlib 生成的文本 PDF 抽取 125 字符、`T790M`/`C797S` 原样保留；
   无文本层 PDF 被拒绝并提示 OCR；损坏 PDF 现在报 422 而不是 500。

1. 真实湿实验回流验收需要有权使用的原始测量、单位、实验分组和独立重复定义。当前只有数据库存档活性。
2. 历史数据精确 ChEMBL release、第三方 TCMSP 再分发与 Pharm 整体授权需权利人确认。
3. 云端 Provider 的真实计费账号和密钥未配置。本地 Qwen 已验证工具调用。
4. Windows 本机、Docker 与多用户部署尚未实际验收。长期 MD 和自由能估算需要受体、配体参数及验证资源。
