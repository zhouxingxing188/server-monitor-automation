#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nginx访问日志分析脚本
功能：统计访问量Top10 IP、HTTP状态码分布、请求路径分布，生成分析报告。
用法：python log_analyzer.py [--config config.yaml] [--file access.log]
"""

import os
import re
import argparse
import sys
from collections import Counter, defaultdict
from datetime import datetime

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


# ---- ANSI 颜色码 ----
class Color:
    RED = '\033[91m'
    YELLOW = '\033[93m'
    GREEN = '\033[92m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    BOLD = '\033[1m'
    RESET = '\033[0m'


# Nginx 默认日志格式（combined格式）的正则表达式
# 示例：192.168.1.100 - - [05/May/2026:10:15:30 +0800] "GET /index.html HTTP/1.1" 200 2048 "https://..." "Mozilla/5.0 ..."
LOG_PATTERN = re.compile(
    r'(\S+)\s+\S+\s+\S+\s+\[([^\]]+)\]\s+"([^"]*)"\s+(\d+)\s+(\d+)\s+"([^"]*)"\s+"([^"]*)"'
)

# 简化格式兼容：仅匹配 IP 和状态码
LOG_PATTERN_SIMPLE = re.compile(
    r'(\S+).*?"[^"]*"\s+(\d{3})\s+'
)


def load_config(config_path="config.yaml"):
    """加载配置文件，返回配置字典"""
    if not os.path.exists(config_path):
        return {
            'log_analyzer': {'nginx_log_path': './sample_logs/access.log', 'top_n': 10}
        }

    with open(config_path, 'r', encoding='utf-8') as f:
        content = f.read()

    if HAS_YAML:
        return yaml.safe_load(content)
    else:
        # 简易解析
        config = {}
        for line in content.split('\n'):
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            if ':' in stripped and not stripped.startswith('-'):
                parts = stripped.split(':', 1)
                key = parts[0].strip().strip('"').strip("'")
                val = parts[1].strip().strip('"').strip("'")
                if val:
                    # 只处理顶层简单值
                    try:
                        val = float(val) if '.' in val else int(val)
                    except ValueError:
                        pass
                    config[key] = val
        return {'log_analyzer': config}


def parse_log_file(file_path):
    """
    解析Nginx访问日志文件，提取IP地址和HTTP状态码。

    Args:
        file_path: 日志文件路径

    Returns:
        list of dict: 每行日志解析后的字典 [{'ip': ..., 'status': ..., 'request': ..., ...}, ...]
    """
    entries = []
    if not os.path.exists(file_path):
        print(f"{Color.RED}[ERROR] 日志文件 {file_path} 不存在{Color.RESET}")
        return entries

    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue

            match = LOG_PATTERN.match(line)
            if match:
                ip = match.group(1)
                timestamp = match.group(2)
                request = match.group(3)
                status = int(match.group(4))
                size = int(match.group(5)) if match.group(5) != '-' else 0
                referer = match.group(6)
                user_agent = match.group(7)
                entries.append({
                    'ip': ip,
                    'timestamp': timestamp,
                    'request': request,
                    'status': status,
                    'size': size,
                    'referer': referer,
                    'user_agent': user_agent,
                })
            else:
                # 尝试简化匹配
                match_simple = LOG_PATTERN_SIMPLE.search(line)
                if match_simple:
                    entries.append({
                        'ip': match_simple.group(1),
                        'timestamp': '',
                        'request': '',
                        'status': int(match_simple.group(2)),
                        'size': 0,
                        'referer': '',
                        'user_agent': '',
                    })
    return entries


def analyze_ips(entries, top_n=10):
    """
    统计访问量最高的Top N个IP地址。

    Args:
        entries: 解析后的日志条目列表
        top_n: 返回前N个

    Returns:
        list of tuple: [(ip, count), ...]
    """
    ip_counter = Counter(entry['ip'] for entry in entries)
    return ip_counter.most_common(top_n)


def analyze_status_codes(entries):
    """
    统计HTTP状态码分布。

    Returns:
        dict: {200: 150, 404: 23, 500: 5, ...}
    """
    status_counter = Counter(entry['status'] for entry in entries)
    return dict(sorted(status_counter.items()))


def analyze_request_paths(entries, top_n=10):
    """
    统计请求最多的路径。

    Returns:
        list of tuple: [('/index.html', 45), ...]
    """
    paths = []
    for entry in entries:
        request = entry['request']
        if request:
            # 提取请求路径（去掉方法、HTTP版本）
            parts = request.split()
            if len(parts) >= 2:
                paths.append(parts[1])
            else:
                paths.append(request)
    path_counter = Counter(paths)
    return path_counter.most_common(top_n)


def detect_anomalies(entries):
    """
    检测日志中的异常模式：
    - 大量404请求（可能是扫描攻击）
    - 大量5xx错误（服务端异常）
    - 单个IP请求过多（可能是CC攻击/DDoS）

    Returns:
        list of str: 异常描述列表
    """
    anomalies = []
    total = len(entries)
    if total == 0:
        return anomalies

    status_counts = Counter(e['status'] for e in entries)

    # 检查404比例
    count_404 = status_counts.get(404, 0)
    if count_404 / total > 0.2:
        anomalies.append(
            f"404请求占比 {count_404 / total * 100:.1f}%（{count_404}/{total}），"
            "可能存在扫描探测行为"
        )

    # 检查5xx比例
    count_5xx = sum(v for k, v in status_counts.items() if 500 <= k < 600)
    if count_5xx / total > 0.1:
        anomalies.append(
            f"5xx服务器错误占比 {count_5xx / total * 100:.1f}%（{count_5xx}/{total}），"
            "后端服务可能异常"
        )

    # 检查单IP高频访问
    ip_counts = Counter(e['ip'] for e in entries)
    if ip_counts:
        top_ip, top_count = ip_counts.most_common(1)[0]
        if top_count / total > 0.3:
            anomalies.append(
                f"IP {top_ip} 请求量占比 {top_count / total * 100:.1f}%（{top_count}/{total}），"
                "可能存在单点高频访问或CC攻击"
            )

    return anomalies


def print_header(title):
    """打印格式化的报告标题"""
    width = 60
    print()
    print(f"{Color.BOLD}{Color.BLUE}{'=' * width}{Color.RESET}")
    print(f"{Color.BOLD}{Color.BLUE}  {title}{Color.RESET}")
    print(f"{Color.BOLD}{Color.BLUE}{'=' * width}{Color.RESET}")


def print_bar(value, max_value, width=30, color=Color.CYAN):
    """
    打印ASCII进度条。

    Args:
        value: 当前值
        max_value: 最大值（用于计算比例）
        width: 进度条总宽度（字符数）
        color: 进度条颜色
    """
    if max_value == 0:
        ratio = 0
    else:
        ratio = value / max_value
    filled = int(ratio * width)
    bar = '█' * filled + '░' * (width - filled)
    return f"{color}{bar}{Color.RESET}"


def run_analysis(log_path, top_n=10):
    """
    执行完整的日志分析流程。

    Args:
        log_path: 日志文件路径
        top_n: Top N统计数量
    """
    print_header(f"日志分析报告 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  日志文件: {log_path}")

    entries = parse_log_file(log_path)
    total_requests = len(entries)

    if total_requests == 0:
        print(f"\n{Color.YELLOW}  未解析到任何日志条目，请检查日志格式{Color.RESET}")
        return

    print(f"  总请求数: {Color.BOLD}{total_requests}{Color.RESET}")

    # ---- 1. Top N IP ----
    print(f"\n{Color.BOLD}--- 访问量 Top{top_n} IP ---{Color.RESET}")
    top_ips = analyze_ips(entries, top_n)
    max_ip_count = top_ips[0][1] if top_ips else 1
    rank = 1
    for ip, count in top_ips:
        bar = print_bar(count, max_ip_count, 30)
        # 判断是否为内网IP
        tag = ""
        if ip.startswith('10.') or ip.startswith('192.168.') or ip.startswith('172.'):
            tag = f" {Color.GREEN}(内网){Color.RESET}"
        elif count > total_requests * 0.15:
            tag = f" {Color.YELLOW}(高频){Color.RESET}"
        print(f"  {rank:>2}. {ip:18s} {bar} {count:>5d} 次{tag}")
        rank += 1

    # ---- 2. HTTP状态码分布 ----
    print(f"\n{Color.BOLD}--- HTTP状态码分布 ---{Color.RESET}")
    status_dist = analyze_status_codes(entries)
    max_status_count = max(status_dist.values()) if status_dist else 1
    for status, count in status_dist.items():
        bar = print_bar(count, max_status_count, 25)
        pct = count / total_requests * 100
        # 根据状态码类型着色
        if 200 <= status < 300:
            status_color = Color.GREEN
        elif 300 <= status < 400:
            status_color = Color.CYAN
        elif 400 <= status < 500:
            status_color = Color.YELLOW
        else:
            status_color = Color.RED
        print(f"  {status_color}{status}{Color.RESET}: {bar} {count:>5d} 次 ({pct:5.1f}%)")

    # ---- 3. 请求路径 Top10 ----
    print(f"\n{Color.BOLD}--- 热门请求路径 Top10 ---{Color.RESET}")
    top_paths = analyze_request_paths(entries, top_n)
    max_path_count = top_paths[0][1] if top_paths else 1
    for path, count in top_paths:
        bar = print_bar(count, max_path_count, 25)
        print(f"  {path:40s} {bar} {count:>5d} 次")

    # ---- 4. 异常检测 ----
    print(f"\n{Color.BOLD}--- 异常检测 ---{Color.RESET}")
    anomalies = detect_anomalies(entries)
    if anomalies:
        for anomaly in anomalies:
            print(f"  {Color.RED}⚠ {anomaly}{Color.RESET}")
    else:
        print(f"  {Color.GREEN}✓ 未发现明显异常模式{Color.RESET}")

    print_header("分析完成")
    print()


def main():
    """主入口：解析命令行参数并执行日志分析"""
    # Windows 控制台 UTF-8 编码支持
    if sys.platform == 'win32':
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description='Nginx访问日志分析脚本 - Top IP、状态码、路径统计、异常检测',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python log_analyzer.py                              # 使用配置文件中的日志路径
  python log_analyzer.py --file /var/log/nginx/access.log  # 指定日志文件
  python log_analyzer.py --top 20                     # 统计Top 20
        """
    )
    parser.add_argument('--config', '-c', default='config.yaml',
                        help='配置文件路径（默认: config.yaml）')
    parser.add_argument('--file', '-f', type=str,
                        help='Nginx访问日志文件路径（覆盖配置文件中的路径）')
    parser.add_argument('--top', '-n', type=int, default=10,
                        help='统计前N个IP/路径（默认: 10）')
    args = parser.parse_args()

    config = load_config(args.config)
    la_config = config.get('log_analyzer', {})
    log_path = args.file or la_config.get('nginx_log_path', './sample_logs/access.log')
    top_n = args.top or la_config.get('top_n', 10)

    run_analysis(log_path, top_n)


if __name__ == '__main__':
    main()
