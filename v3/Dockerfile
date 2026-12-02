# syntax=docker/dockerfile:1.7
#
# 药尘光 V3.0 — 科研 API + Worker 运行时镜像
#
# 与根目录 Dockerfile 的区别：根目录镜像服务 Legacy Streamlit（Python 3.11 +
# requirements.txt + streamlit run app.py）。本镜像服务 V3 的 headless 科研核心
# （Python 3.12 + v3/requirements.txt + uvicorn + worker + 预构建 React 前端）。
#
# 科研栈为 v3/requirements.txt 的冻结版本；升级依赖必须同时更新该文件，
# 否则离线复算会因实现哈希变化而失败。

# ---------- 阶段 1：构建前端（仅产物进入运行时镜像） ----------
FROM node:22-alpine AS web

WORKDIR /web
# 先复制清单以复用层缓存：源码变更不应重新安装依赖
COPY v3/frontend/package.json v3/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY v3/frontend/ ./
# build = tsc --noEmit && vite build；类型错误会使构建失败而不是静默产出坏包
RUN npm run build


# ---------- 阶段 2：运行时 ----------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    YCG_WORKSPACE=/data/workspace

# git 用于克隆固定版本的 Pharm-Lab；其余为 RDKit / 绘图运行库。
# 不固定 apt 版本：Debian 点版本会滚动并从快照中消失，固定会让构建在几周后
# 永久失败。基础镜像本身已由 python:3.12-slim 这个 tag 固定到主/次版本。
# hadolint ignore=DL3008
RUN apt-get update && apt-get install -y --no-install-recommends \
        git ca-certificates libxrender1 libsm6 libxext6 libfontconfig1 libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 依赖先装，最大化层缓存命中
COPY v3/requirements.txt ./v3/requirements.txt
RUN pip install --no-cache-dir -r v3/requirements.txt

# 源码（含 v3/patches 与 v3/bootstrap.py）
COPY v3/ ./v3/
COPY utils/ ./utils/
COPY data/ ./data/

# 引导固定版本 Pharm-Lab 并应用 UI 解耦补丁。
# bootstrap 校验 CORE_HASHES 与基线 SHA，失败即构建失败——这是有意的：
# 静默使用被改动的科研引擎比构建失败更危险。
RUN python -m v3.bootstrap

# 前端产物
COPY --from=web /web/dist ./v3/frontend/dist

# 非 root 运行；/data 供科研项目、SQLite 与归档使用
RUN useradd --create-home --uid 10001 ycg \
    && mkdir -p /data/workspace \
    && chown -R ycg:ycg /app /data
USER ycg

EXPOSE 8000

# 服务默认绑定回环；容器内需 0.0.0.0 才能被端口映射访问。
# TrustedHostMiddleware 只放行 127.0.0.1/localhost/[::1]，因此对外暴露必须先
# 反向代理并改写 Host，或在部署时显式调整允许列表。此处保持默认拒绝，不削弱校验。
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/routes', timeout=3).status==200 else 1)"

CMD ["python", "-m", "uvicorn", "v3.api:app", "--host", "127.0.0.1", "--port", "8000"]
