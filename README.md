# 🖥️ Host Health Check

Linux 主机健康自检工具 — 模块化、可配置、开箱即用。

一行命令生成 Markdown 格式的系统健康报告，覆盖硬件、网络、服务、端口、运行时环境等 14 个检测模块。

## ✨ 特性

- **模块化设计** — 按需启用/禁用，不装的不查
- **零依赖** — 纯 Python 3.10+ 标准库即可运行（`pyyaml` 可选，用于配置文件）
- **通用适配** — 适用于任何 Linux 主机（Ubuntu/Debian/CentOS/Arch/...）
- **AI 助手支持** — 内置 Hermes / OpenClaw / OpenViking / Chrome Bridge 等 AI 工具检测模块
- **Markdown 输出** — 直接复制到聊天/文档/Issue，也可输出 JSON
- **自定义检查** — 支持添加任意 shell 命令作为检查项

## 🚀 快速开始

```bash
# 克隆
git clone https://github.com/52pojie01/host-health-check.git
cd host-health-check

# 直接运行（使用默认配置）
python3 check.py

# 指定配置
python3 check.py -c config.yaml

# 输出到文件
python3 check.py -o report.md

# JSON 格式
python3 check.py --json

# 只跑指定模块
python3 check.py --only system hardware network
```

## 📦 检测模块

| 模块 | 键名 | 说明 | 默认 |
|------|------|------|------|
| 系统信息 | `system` | 主机名、内核、发行版、启动时间 | ✅ 启用 |
| 硬件资源 | `hardware` | CPU、内存、Swap、磁盘、OOM | ✅ 启用 |
| 网络连通 | `network` | IP、Ping、DNS | ✅ 启用 |
| 系统服务 | `services` | systemd 服务状态 | ✅ 启用 |
| 关键进程 | `processes` | 进程存活检查、僵尸进程 | ✅ 启用 |
| 端口监听 | `ports` | 关键端口是否在监听 | ✅ 启用 |
| 运行时环境 | `runtime` | Python/Node/Git/Docker 版本 | ✅ 启用 |
| Hermes | `hermes` | AI 助手 Gateway/配置/Skills/日志 | ❌ 禁用 |
| OpenClaw | `openclaw` | AI 助手 Gateway/配置/Cron | ❌ 禁用 |
| OpenViking | `openviking` | 记忆系统 API/Embedding/向量 | ❌ 禁用 |
| 代理工具 | `proxy` | Clash/Karing API 状态 | ❌ 禁用 |
| Chrome | `chrome_bridge` | Xvfb/Chrome/CDP/OpenCLI | ❌ 禁用 |
| Samba | `samba` | 文件共享服务 | ❌ 禁用 |
| 自定义 | `custom` | 任意 shell 命令检查 | ❌ 禁用 |

## ⚙️ 配置

编辑 `config.yaml` 启用/禁用模块：

```yaml
# 启用 OpenClaw 检测
openclaw:
  enabled: true
  gateway_port: 18789

# 添加自定义端口
ports:
  enabled: true
  list:
    22: SSH
    80: HTTP
    3306: MySQL
    6379: Redis

# 添加自定义检查
custom:
  enabled: true
  checks:
    - name: "Redis 连通"
      cmd: "redis-cli ping"
      expect: "PONG"
    - name: "Nginx 配置"
      cmd: "nginx -t 2>&1"
      expect: "successful"
    - name: "SSL 证书"
      cmd: "openssl x509 -enddate -noout -in /etc/ssl/cert.pem 2>/dev/null"
```

## 📋 输出示例

```markdown
## 💻 硬件资源

| 检查项 | 状态 | 备注 |
|--------|------|------|
| CPU | ✅ | Intel Core i5-4460, 4核 |
| 系统负载 | ✅ | 0.52 0.48 0.45 |
| 内存 | ✅ | 总计 14Gi / 已用 2.7Gi / 可用 12Gi |
| 磁盘 / | ✅ | 109G 总 / 42G 已用 (41%) |

## 📊 汇总

| 严重度 | 数量 | 说明 |
|--------|------|------|
| ❌ 需修复 | 1 | 需要人工干预 |
| ⚠️ 已知/待观察 | 2 | 不影响运行 |
| ✅ 正常 | 25 | 运行正常 |
```

## 🔧 自定义检查

`config.yaml` 的 `custom.checks` 支持任意 shell 命令：

```yaml
custom:
  enabled: true
  checks:
    - name: "检查名"
      cmd: "shell 命令"
      expect: "期望包含的字符串"  # 可选，不填则只检查返回码
      timeout: 10                  # 可选，默认 10 秒
```

## 📄 License

MIT
