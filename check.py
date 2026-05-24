#!/usr/bin/env python3
"""
主机健康自检工具 (Host Health Check)
通用化版本 — 适用于任何 Linux 主机，模块可配置

用法:
  python3 check.py                    # 使用默认 config.yaml
  python3 check.py -c my_config.yaml  # 指定配置文件
  python3 check.py -o report.md       # 输出到文件
  python3 check.py --json             # JSON 格式输出
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# ============================================================
# 工具函数
# ============================================================

def run(cmd: str, timeout: int = 10) -> tuple[str, int]:
    """执行 shell 命令，返回 (stdout, returncode)"""
    try:
        r = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, timeout=timeout
        )
        return r.stdout.strip(), r.returncode
    except subprocess.TimeoutExpired:
        return "(超时)", -1
    except Exception as e:
        return f"(错误: {e})", -1


def run_ok(cmd: str, timeout: int = 10) -> bool:
    """执行命令，返回是否成功"""
    _, rc = run(cmd, timeout)
    return rc == 0


def check_port(port: int) -> bool:
    """检查端口是否在监听"""
    out, _ = run(f"ss -tlnp | grep ':{port} '")
    return bool(out)


def load_config(path: str) -> dict:
    """加载 YAML 配置"""
    try:
        import yaml
        with open(path) as f:
            return yaml.safe_load(f) or {}
    except ImportError:
        # 回退：尝试用 json 解析（不支持 yaml）
        print("⚠️  未安装 pyyaml，使用默认配置。运行: pip install pyyaml", file=sys.stderr)
        return {}


# ============================================================
# 检测模块
# ============================================================

def check_system() -> list[dict]:
    """系统信息"""
    rows = []
    rows.append({"item": "主机名", "status": "✅", "note": run("hostname")[0]})
    
    out, _ = run("cat /etc/os-release | grep PRETTY_NAME | cut -d'\"' -f2")
    rows.append({"item": "发行版", "status": "✅", "note": out or "未知"})
    
    rows.append({"item": "内核", "status": "✅", "note": run("uname -r")[0]})
    rows.append({"item": "架构", "status": "✅", "note": run("uname -m")[0]})
    
    out, _ = run("uptime -p")
    rows.append({"item": "运行时间", "status": "✅", "note": out})
    
    return rows


def check_hardware() -> list[dict]:
    """硬件资源"""
    rows = []
    
    # CPU
    out, _ = run("lscpu | grep '型号名称\\|Model name' | awk '{$1=\"\"; print}' | xargs")
    cpu_model = re.sub(r'\s+', ' ', out).strip() if out else "未知"
    cores = run("nproc")[0]
    rows.append({"item": "CPU", "status": "✅", "note": f"{cpu_model}, {cores}核"})
    
    # 负载
    out, _ = run("cat /proc/loadavg")
    load1 = float(out.split()[0]) if out else 0
    cores_int = int(cores) if cores.isdigit() else 1
    load_status = "✅" if load1 < cores_int else ("⚠️" if load1 < cores_int * 2 else "❌")
    rows.append({"item": "系统负载", "status": load_status, "note": out})
    
    # 内存（兼容中英文 locale）
    out, _ = run("free -h | grep -iE 'Mem|内存'")
    if out:
        parts = out.split()
        try:
            total, used, avail = parts[1], parts[2], parts[6] if len(parts) > 6 else "?"
            rows.append({"item": "内存", "status": "✅", "note": f"总计 {total} / 已用 {used} / 可用 {avail}"})
        except IndexError:
            rows.append({"item": "内存", "status": "✅", "note": out})
    
    # Swap（兼容中英文 locale）
    out, _ = run("free -h | grep -iE 'Swap|交换'")
    if out:
        parts = out.split()
        try:
            total, used = parts[1], parts[2]
            swap_status = "✅" if used in ("0B", "0") else "⚠️"
            rows.append({"item": "Swap", "status": swap_status, "note": f"总计 {total} / 已用 {used}"})
        except IndexError:
            pass
    
    # OOM
    out, rc = run("dmesg 2>/dev/null | grep -ci 'out of memory'")
    oom_count = int(out) if out.isdigit() else 0
    rows.append({"item": "OOM 记录", "status": "✅" if oom_count == 0 else "⚠️", "note": f"{oom_count} 次" if oom_count else "无"})
    
    # 磁盘
    out, _ = run("df -h / | tail -1")
    if out:
        parts = out.split()
        try:
            size, used, pct = parts[1], parts[2], parts[4]
            mount = parts[5]
            pct_int = int(pct.rstrip('%'))
            disk_status = "✅" if pct_int < 80 else ("⚠️" if pct_int < 90 else "❌")
            rows.append({"item": f"磁盘 {mount}", "status": disk_status, "note": f"{size} 总 / {used} 已用 ({pct})"})
        except (IndexError, ValueError):
            pass
    
    # 额外挂载点（过滤伪文件系统）
    out, _ = run("df -h --output=target,size,used,pcent -x tmpfs -x devtmpfs -x squashfs -x efivarfs 2>/dev/null | tail -n +2")
    if out:
        for line in out.strip().split('\n'):
            parts = line.split()
            if len(parts) >= 4 and parts[0] != '/':
                mount, size, used, pct = parts[0], parts[1], parts[2], parts[3]
                try:
                    pct_int = int(pct.rstrip('%'))
                except ValueError:
                    continue
                disk_status = "✅" if pct_int < 80 else ("⚠️" if pct_int < 90 else "❌")
                rows.append({"item": f"磁盘 {mount}", "status": disk_status, "note": f"{size} 总 / {used} 已用 ({pct})"})
    
    # inode
    out, _ = run("df -i / | tail -1")
    if out:
        parts = out.split()
        pct = parts[4] if len(parts) > 4 else "?"
        pct_int = int(pct.rstrip('%')) if pct.endswith('%') else 0
        inode_status = "✅" if pct_int < 80 else "⚠️"
        rows.append({"item": "inode /", "status": inode_status, "note": f"已用 {pct}"})
    
    return rows


def check_network(cfg: dict) -> list[dict]:
    """网络连通性"""
    rows = []
    
    # 本地 IP
    out, _ = run("ip -4 addr show | grep 'inet ' | grep -v '127.0.0.1' | head -1 | awk '{print $2}'")
    rows.append({"item": "本地 IP", "status": "✅", "note": out or "未检测到"})
    
    # Ping 测试
    targets = cfg.get("ping_targets", ["8.8.8.8"])
    for target in targets:
        ok = run_ok(f"ping -c1 -W2 {target}")
        rows.append({"item": f"Ping {target}", "status": "✅" if ok else "❌", "note": "可达" if ok else "不可达"})
    
    # DNS
    dns_test = cfg.get("dns_test", "baidu.com")
    out, rc = run(f"nslookup {dns_test} 2>&1 | grep -c 'Address:'")
    addr_count = int(out) if out.isdigit() else 0
    rows.append({"item": f"DNS ({dns_test})", "status": "✅" if addr_count >= 2 else "❌", "note": "解析正常" if addr_count >= 2 else "解析失败"})
    
    return rows


def check_services(cfg: dict) -> list[dict]:
    """systemd 服务"""
    rows = []
    
    # 失败的服务
    out, _ = run("systemctl --failed --no-legend 2>/dev/null | head -5")
    if out:
        failed_count = len(out.strip().split('\n'))
        rows.append({"item": "失败的服务", "status": "❌", "note": f"{failed_count} 个: {out.split(chr(10))[0].strip()}"})
    else:
        rows.append({"item": "失败的服务", "status": "✅", "note": "无"})
    
    # 用户配置的服务
    for svc in (cfg.get("list") or []):
        name = svc.get("name", "?")
        unit = svc.get("unit", "")
        if not unit:
            continue
        ok = run_ok(f"systemctl is-active {unit} 2>/dev/null")
        rows.append({"item": name, "status": "✅" if ok else "❌", "note": "运行中" if ok else "未运行"})
    
    return rows


def check_processes(cfg: dict) -> list[dict]:
    """关键进程"""
    rows = []
    
    for proc in (cfg.get("list") or []):
        name = proc.get("name", "")
        desc = proc.get("desc", name)
        if not name:
            continue
        out, _ = run(f"pgrep -c {name} 2>/dev/null")
        count = int(out) if out.isdigit() else 0
        rows.append({"item": desc, "status": "✅" if count > 0 else "❌", "note": f"{count} 个进程" if count else "未运行"})
    
    # 僵尸进程
    if cfg.get("check_zombie", True):
        out, _ = run("ps aux | awk '$8 ~ /Z/' | wc -l")
        count = int(out) if out.isdigit() else 0
        rows.append({"item": "僵尸进程", "status": "✅" if count == 0 else "⚠️", "note": f"{count} 个" if count else "无"})
    
    return rows


def check_ports(cfg: dict) -> list[dict]:
    """端口监听"""
    rows = []
    for port, desc in (cfg.get("list") or {}).items():
        ok = check_port(int(port))
        rows.append({"item": f"端口 {port} ({desc})", "status": "✅" if ok else "❌", "note": "监听中" if ok else "未监听"})
    return rows


def check_runtime(cfg: dict) -> list[dict]:
    """运行时环境"""
    rows = []
    checks = [
        ("check_python", "Python", "python3 --version"),
        ("check_node", "Node.js", "node -v"),
        ("check_git", "Git", "git --version"),
        ("check_go", "Go", "go version"),
        ("check_java", "Java", "java -version 2>&1 | head -1"),
    ]
    for key, name, cmd in checks:
        if cfg.get(key, False):
            out, rc = run(cmd)
            rows.append({"item": name, "status": "✅" if rc == 0 else "❌", "note": out if rc == 0 else "未安装"})
    
    if cfg.get("check_docker", True):
        out, rc = run("docker --version 2>&1")
        if rc == 0:
            containers, _ = run("docker ps -q | wc -l")
            rows.append({"item": "Docker", "status": "✅", "note": f"{out}, {containers.strip()} 容器"})
        else:
            rows.append({"item": "Docker", "status": "⚠️", "note": "未安装"})
    
    return rows


def check_hermes(cfg: dict) -> list[dict]:
    """Hermes Agent"""
    rows = []
    
    # 版本
    out, rc = run("hermes --version 2>&1")
    rows.append({"item": "Hermes 版本", "status": "✅" if rc == 0 else "❌", "note": out.split('\n')[0] if rc == 0 else "未安装"})
    
    if cfg.get("check_gateway", True):
        out, _ = run("pgrep -fa 'hermes.*gateway' | head -1 | awk '{print $1}'")
        rows.append({"item": "Hermes Gateway", "status": "✅" if out else "❌", "note": f"PID {out}" if out else "未运行"})
    
    if cfg.get("check_config", True):
        config_path = os.path.expanduser("~/.hermes/config.yaml")
        if os.path.exists(config_path):
            ok = run_ok('python3 -c "import yaml,os; yaml.safe_load(open(os.path.expanduser(\'~/.hermes/config.yaml\')))"')
            rows.append({"item": "Hermes 配置", "status": "✅" if ok else "❌", "note": "合法" if ok else "格式错误"})
        else:
            rows.append({"item": "Hermes 配置", "status": "⚠️", "note": "文件不存在"})
    
    if cfg.get("check_skills", True):
        out, _ = run("find ~/.hermes/skills/ -name 'SKILL.md' 2>/dev/null | wc -l")
        rows.append({"item": "Hermes Skills", "status": "✅", "note": f"{out} 个"})
    
    if cfg.get("check_logs", True):
        out, _ = run("wc -l ~/.hermes/logs/agent.log 2>/dev/null | awk '{print $1}'")
        rows.append({"item": "agent.log", "status": "✅", "note": f"{out} 行" if out else "无日志"})
    
    return rows


def check_openclaw(cfg: dict) -> list[dict]:
    """OpenClaw"""
    rows = []
    
    out, rc = run("openclaw --version 2>&1")
    rows.append({"item": "OpenClaw 版本", "status": "✅" if rc == 0 else "❌", "note": out.split('\n')[0] if rc == 0 else "未安装"})
    
    if cfg.get("check_gateway", True):
        out, _ = run("pgrep -fa 'openclaw.*index.js' | head -1 | awk '{print $1}'")
        rows.append({"item": "OpenClaw Gateway", "status": "✅" if out else "❌", "note": f"PID {out}" if out else "未运行"})
        
        port = cfg.get("gateway_port", 18789)
        out, _ = run(f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 3 http://127.0.0.1:{port}/")
        rows.append({"item": f"OpenClaw HTTP :{port}", "status": "✅" if out == "200" else "❌", "note": f"HTTP {out}"})
    
    if cfg.get("check_config", True):
        ok = run_ok("python3 -m json.tool ~/.openclaw/openclaw.json >/dev/null 2>&1")
        rows.append({"item": "openclaw.json", "status": "✅" if ok else "❌", "note": "合法" if ok else "格式错误"})
    
    if cfg.get("check_cron", True):
        out, _ = run("cat ~/.openclaw/cron/jobs.json 2>/dev/null | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))'")
        rows.append({"item": "OpenClaw Cron", "status": "✅", "note": f"{out} 个任务" if out.isdigit() else "无"})
    
    return rows


def check_openviking(cfg: dict) -> list[dict]:
    """OpenViking 记忆系统"""
    rows = []
    
    api_port = cfg.get("api_port", 1933)
    out, _ = run(f"curl -s --max-time 3 http://127.0.0.1:{api_port}/health")
    if out:
        try:
            data = json.loads(out)
            healthy = data.get("healthy", False)
            version = data.get("version", "?")
            rows.append({"item": "OpenViking API", "status": "✅" if healthy else "❌", "note": f"v{version}"})
        except json.JSONDecodeError:
            rows.append({"item": "OpenViking API", "status": "❌", "note": "响应异常"})
    else:
        rows.append({"item": "OpenViking API", "status": "❌", "note": "无响应"})
    
    emb_port = cfg.get("embedding_port", 1934)
    out, _ = run(f"curl -s --max-time 3 http://127.0.0.1:{emb_port}/health")
    rows.append({"item": "Embedding 服务", "status": "✅" if out else "❌", "note": "正常" if out else "无响应"})
    
    out, _ = run("ov status 2>&1 | grep -i 'vector count' | awk '{print $NF}'")
    vector_count = out.strip() if out else "?"
    rows.append({"item": "向量数量", "status": "✅" if vector_count not in ("?", "0") else "⚠️", "note": vector_count})
    
    return rows


def check_proxy(cfg: dict) -> list[dict]:
    """代理工具"""
    rows = []
    
    host = cfg.get("clash_api_host", "127.0.0.1")
    port = cfg.get("clash_api_port", 3057)
    
    out, _ = run(f"curl -s --max-time 3 http://{host}:{port} 2>&1")
    api_ok = bool(out) and "Unauthorized" in out  # Clash API 返回 Unauthorized 表示正常
    rows.append({"item": f"Clash API :{port}", "status": "✅" if api_ok else "❌", "note": "正常" if api_ok else "无响应"})
    
    return rows


def check_chrome_bridge(cfg: dict) -> list[dict]:
    """Chrome / OpenCLI"""
    rows = []
    
    out, _ = run("pgrep -c Xvfb 2>/dev/null")
    xvfb_count = int(out) if out.isdigit() else 0
    rows.append({"item": "Xvfb", "status": "✅" if xvfb_count > 0 else "❌", "note": f"{xvfb_count} 进程" if xvfb_count else "未运行"})
    
    out, _ = run("pgrep -c chrome 2>/dev/null")
    chrome_count = int(out) if out.isdigit() else 0
    rows.append({"item": "Chrome", "status": "✅" if chrome_count > 0 else "❌", "note": f"{chrome_count} 进程" if chrome_count else "未运行"})
    
    cdp_port = cfg.get("cdp_port", 9222)
    out, _ = run(f"curl -s --max-time 3 http://127.0.0.1:{cdp_port}/json/version")
    rows.append({"item": f"CDP :{cdp_port}", "status": "✅" if out else "❌", "note": "可连接" if out else "不通"})
    
    if cfg.get("opencli_daemon", True):
        out, _ = run("opencli daemon status 2>&1 | head -1")
        rows.append({"item": "OpenCLI Daemon", "status": "✅" if "running" in out.lower() else "❌", "note": out})
    
    return rows


def check_samba(cfg: dict) -> list[dict]:
    """Samba 文件共享"""
    rows = []
    
    ok = run_ok("systemctl is-active smbd 2>/dev/null")
    rows.append({"item": "Samba smbd", "status": "✅" if ok else "❌", "note": "运行中" if ok else "未运行"})
    
    if cfg.get("check_shares", True):
        out, _ = run("testparm -s 2>/dev/null | grep '^\\[' | grep -v 'global' | head -10")
        shares = out.replace('[', '').replace(']', '') if out else "无"
        rows.append({"item": "共享目录", "status": "✅" if out else "⚠️", "note": shares})
    
    return rows


def check_custom(cfg: dict) -> list[dict]:
    """用户自定义检查"""
    rows = []
    for item in cfg.get("checks", []):
        name = item.get("name", "自定义")
        cmd = item.get("cmd", "")
        expect = item.get("expect", "")
        if not cmd:
            continue
        out, rc = run(cmd, timeout=item.get("timeout", 10))
        if expect:
            ok = expect in out
            rows.append({"item": name, "status": "✅" if ok else "❌", "note": out[:80]})
        else:
            rows.append({"item": name, "status": "✅" if rc == 0 else "❌", "note": out[:80]})
    return rows


# ============================================================
# 报告生成
# ============================================================

def render_markdown(sections: dict[str, list[dict]], title: str = "主机健康检测报告") -> str:
    """渲染 Markdown 报告"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    hostname = run("hostname")[0]
    
    lines = []
    lines.append(f"# 🖥️ {title}")
    lines.append(f"")
    lines.append(f"**主机:** {hostname} | **时间:** {now}")
    lines.append(f"")
    
    all_rows = []
    
    for section_name, rows in sections.items():
        if not rows:
            continue
        lines.append(f"## {section_name}")
        lines.append(f"")
        lines.append(f"| 检查项 | 状态 | 备注 |")
        lines.append(f"|--------|------|------|")
        for r in rows:
            lines.append(f"| {r['item']} | {r['status']} | {r['note']} |")
            all_rows.append(r)
        lines.append(f"")
    
    # 汇总
    ok_count = sum(1 for r in all_rows if r['status'] == '✅')
    warn_count = sum(1 for r in all_rows if r['status'] == '⚠️')
    err_count = sum(1 for r in all_rows if r['status'] == '❌')
    
    lines.append(f"## 📊 汇总")
    lines.append(f"")
    lines.append(f"| 严重度 | 数量 | 说明 |")
    lines.append(f"|--------|------|------|")
    lines.append(f"| ❌ 需修复 | {err_count} | 需要人工干预 |")
    lines.append(f"| ⚠️ 已知/待观察 | {warn_count} | 不影响运行，建议关注 |")
    lines.append(f"| ✅ 正常 | {ok_count} | 运行正常 |")
    lines.append(f"")
    
    return '\n'.join(lines)


# ============================================================
# 主流程
# ============================================================

MODULE_MAP = {
    "system": ("🖥️ 系统信息", check_system),
    "hardware": ("💻 硬件资源", check_hardware),
    "network": ("🌐 网络连通", check_network),
    "services": ("⚙️ 系统服务", check_services),
    "processes": ("📋 关键进程", check_processes),
    "ports": ("🔌 端口监听", check_ports),
    "runtime": ("🔧 运行时环境", check_runtime),
    "hermes": ("🤖 Hermes Agent", check_hermes),
    "openclaw": ("🐾 OpenClaw", check_openclaw),
    "openviking": ("🧠 OpenViking", check_openviking),
    "proxy": ("🔗 代理工具", check_proxy),
    "chrome_bridge": ("🌐 Chrome/OpenCLI", check_chrome_bridge),
    "samba": ("📁 Samba 共享", check_samba),
    "custom": ("📝 自定义检查", check_custom),
}


def main():
    parser = argparse.ArgumentParser(description="主机健康自检工具")
    parser.add_argument("-c", "--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("-o", "--output", default="", help="输出文件路径（默认 stdout）")
    parser.add_argument("--json", action="store_true", help="JSON 格式输出")
    parser.add_argument("--only", nargs="+", help="只运行指定模块（如 system hardware network）")
    args = parser.parse_args()
    
    # 加载配置
    config_path = args.config
    if not os.path.exists(config_path):
        # 尝试脚本同目录
        script_dir = Path(__file__).parent
        config_path = str(script_dir / "config.yaml")
    
    cfg = load_config(config_path) if os.path.exists(config_path) else {}
    
    # 执行检测
    sections = {}
    for module_key, (section_name, check_fn) in MODULE_MAP.items():
        # 检查是否只运行指定模块
        if args.only and module_key not in args.only:
            continue
        
        module_cfg = cfg.get(module_key, {})
        if isinstance(module_cfg, dict) and not module_cfg.get("enabled", False):
            if not args.only:  # --only 时忽略 enabled 设置
                continue
        
        try:
            # 基础模块不需要配置，其他模块传入配置
            if module_key in ("system", "hardware"):
                rows = check_fn()
            else:
                rows = check_fn(module_cfg if isinstance(module_cfg, dict) else {})
            sections[section_name] = rows
        except Exception as e:
            sections[section_name] = [{"item": f"{section_name} 模块", "status": "❌", "note": f"执行出错: {e}"}]
    
    # 输出
    if args.json:
        result = json.dumps(sections, ensure_ascii=False, indent=2)
    else:
        result = render_markdown(sections)
    
    if args.output:
        with open(args.output, 'w') as f:
            f.write(result)
        print(f"✅ 报告已写入: {args.output}", file=sys.stderr)
    else:
        print(result)


if __name__ == "__main__":
    main()
