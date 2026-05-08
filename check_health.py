#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
服务器健康检查脚本
功能：检查CPU、内存、磁盘、端口存活、系统负载，并生成格式化报告。
用法：python check_health.py [--config config.yaml]
"""

import os
import sys
import socket
import argparse
import subprocess
from datetime import datetime

# 尝试加载 yaml 配置，如果没有 PyYAML 则使用 JSON 兜底
try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False
    import json


# ---- ANSI 颜色码 ----
class Color:
    """终端颜色定义，用于格式化输出"""
    RED = '\033[91m'
    YELLOW = '\033[93m'
    GREEN = '\033[92m'
    BLUE = '\033[94m'
    BOLD = '\033[1m'
    RESET = '\033[0m'


def load_config(config_path="config.yaml"):
    """
    加载YAML或JSON配置文件，返回配置字典。
    YAML优先；没有PyYAML时自动降级为JSON解析（兼容简单YAML）。
    """
    if not os.path.exists(config_path):
        print(f"{Color.YELLOW}[WARN] 配置文件 {config_path} 不存在，使用默认值{Color.RESET}")
        return _default_config()

    with open(config_path, 'r', encoding='utf-8') as f:
        content = f.read()

    if HAS_YAML:
        return yaml.safe_load(content)
    else:
        # 简单兼容：把YAML转为JSON格式再解析
        return _parse_simple_yaml(content)


def _parse_simple_yaml(content):
    """简易YAML解析器，仅支持本项目的配置格式（纯兜底方案）"""
    result = {}
    current_section = None
    current_sub = None
    for line in content.split('\n'):
        # 跳过注释和空行
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue

        # 顶级section
        if not line.startswith(' ') and ':' in stripped and not stripped.startswith('-'):
            key = stripped.split(':')[0].strip()
            if key:
                current_section = key
                result[current_section] = {}
                current_sub = None
            continue

        # 列表项
        if stripped.startswith('- '):
            val = stripped[2:].strip().strip('"').strip("'")
            if current_section:
                if current_sub:
                    if current_sub not in result[current_section]:
                        result[current_section][current_sub] = []
                    result[current_section][current_sub].append(val)
                else:
                    result[current_section].setdefault('_list', [])
                    result[current_section]['_list'].append(val)
            continue

        # 二级键值
        if line.startswith('  ') and ':' in stripped and not stripped.startswith('-'):
            parts = stripped.split(':', 1)
            key = parts[0].strip()
            val = parts[1].strip().strip('"').strip("'") if len(parts) > 1 else ''
            # 尝试转换数值
            if val == '':
                current_sub = key
                if current_section:
                    result[current_section][key] = {}
            else:
                current_sub = None
                if current_section:
                    try:
                        val = float(val) if '.' in val else int(val)
                    except ValueError:
                        pass
                    result[current_section][key] = val
    return result


def _default_config():
    """返回默认配置"""
    return {
        'health_check': {
            'cpu': {'warning': 70, 'critical': 90},
            'memory': {'warning': 75, 'critical': 90},
            'disk': {'warning': 80, 'critical': 95},
            'load': {'warning_ratio': 0.8, 'critical_ratio': 1.0},
        },
        'ports': [22, 80, 443, 3306],
    }


def get_cpu_usage():
    """
    获取CPU使用率（%）。
    通过读取 /proc/stat 计算瞬时CPU使用率，两次采样间隔0.5秒。
    """
    if sys.platform == 'win32':
        try:
            result = subprocess.run(
                ['wmic', 'cpu', 'get', 'loadpercentage'],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.strip().split('\n')[1:]:
                line = line.strip()
                if line and line.isdigit():
                    return float(line)
        except Exception:
            pass
        return 0.0

    def _read_cpu():
        with open('/proc/stat', 'r') as f:
            for line in f:
                if line.startswith('cpu '):
                    parts = list(map(int, line.split()[1:]))
                    return sum(parts), parts[3]  # total, idle
        return 0, 0

    total1, idle1 = _read_cpu()
    import time
    time.sleep(0.5)
    total2, idle2 = _read_cpu()

    total_diff = total2 - total1
    idle_diff = idle2 - idle1

    if total_diff == 0:
        return 0.0
    return round((1 - idle_diff / total_diff) * 100, 1)


def get_memory_usage():
    """
    获取内存使用率（%）。
    Linux读取 /proc/meminfo，Windows使用 wmic。
    """
    if sys.platform == 'win32':
        try:
            result = subprocess.run(
                ['wmic', 'OS', 'get', 'TotalVisibleMemorySize,FreePhysicalMemory'],
                capture_output=True, text=True, timeout=5
            )
            # wmic 输出有空行分隔，需过滤空行
            lines = [l.strip() for l in result.stdout.strip().split('\n') if l.strip()]
            if len(lines) < 2:
                return 0.0
            # wmic 输出列按字母序排列，解析表头确定列位置
            headers = lines[0].split()
            data = lines[1].split()
            if len(headers) >= 2 and len(data) >= 2:
                col_map = {}
                for i, h in enumerate(headers):
                    if i < len(data) and data[i].isdigit():
                        col_map[h] = int(data[i])
                total = col_map.get('TotalVisibleMemorySize', 0)
                free = col_map.get('FreePhysicalMemory', 0)
                if total > 0:
                    return round((1 - free / total) * 100, 1)
        except Exception:
            pass
        return 0.0

    with open('/proc/meminfo', 'r') as f:
        mem = {}
        for line in f:
            parts = line.split(':')
            if len(parts) >= 2:
                key = parts[0].strip()
                val = int(parts[1].strip().split()[0])
                mem[key] = val

    total = mem.get('MemTotal', 1)
    available = mem.get('MemAvailable', mem.get('MemFree', 0))
    used = total - available
    return round(used / total * 100, 1)


def get_disk_usage():
    """
    获取所有挂载点的磁盘使用率。
    返回列表：[{'mount': '/', 'total_gb': 50.0, 'used_gb': 30.0, 'percent': 60.0}, ...]
    """
    disks = []
    if sys.platform == 'win32':
        try:
            result = subprocess.run(
                ['wmic', 'logicaldisk', 'where', 'drivetype=3',
                 'get', 'deviceid,size,freespace'],
                capture_output=True, text=True, timeout=5
            )
            lines = result.stdout.strip().split('\n')
            if len(lines) < 2:
                return disks
            # wmic 输出列按字母序排列，解析表头确定列位置
            headers = lines[0].strip().split()
            col_idx = {h: i for i, h in enumerate(headers)}
            dev_idx = col_idx.get('DeviceID', 0)
            size_idx = col_idx.get('Size', 2)
            free_idx = col_idx.get('FreeSpace', 1)

            for line in lines[1:]:
                parts = line.split()
                if len(parts) >= 3:
                    try:
                        device = parts[dev_idx]
                        size = int(parts[size_idx]) / (1024 ** 3)
                        free = int(parts[free_idx]) / (1024 ** 3)
                        used = size - free
                        percent = round(used / size * 100, 1) if size > 0 else 0
                        disks.append({
                            'mount': device,
                            'total_gb': round(size, 1),
                            'used_gb': round(used, 1),
                            'percent': percent
                        })
                    except (ValueError, ZeroDivisionError, IndexError):
                        continue
            return disks
        except Exception:
            return disks

    # Linux: 通过 df 命令获取
    try:
        result = subprocess.run(
            ['df', '-B1', '--type=ext4', '--type=xfs', '--type=btrfs'],
            capture_output=True, text=True, timeout=5
        )
    except Exception:
        return disks

    for line in result.stdout.strip().split('\n')[1:]:
        parts = line.split()
        if len(parts) >= 6:
            mount = parts[5]
            try:
                total = int(parts[1]) / (1024 ** 3)
                used = int(parts[2]) / (1024 ** 3)
                percent_str = parts[4].rstrip('%')
                percent = float(percent_str)
                disks.append({
                    'mount': mount,
                    'total_gb': round(total, 1),
                    'used_gb': round(used, 1),
                    'percent': percent
                })
            except (ValueError, ZeroDivisionError):
                continue
    return disks


def get_load_average():
    """
    获取系统负载（1分钟、5分钟、15分钟）。
    同时返回CPU核心数，用于计算负载比例。
    """
    cpu_count = os.cpu_count() or 1

    if sys.platform == 'win32':
        # Windows没有真正的load average，用CPU使用率近似
        cpu_usage = get_cpu_usage()
        return {
            'load1': round(cpu_usage / 100 * cpu_count, 2),
            'load5': 0,
            'load15': 0,
            'cpu_count': cpu_count,
            'is_windows': True
        }

    try:
        with open('/proc/loadavg', 'r') as f:
            parts = f.read().strip().split()
            return {
                'load1': float(parts[0]),
                'load5': float(parts[1]),
                'load15': float(parts[2]),
                'cpu_count': cpu_count,
                'is_windows': False
            }
    except Exception:
        return {'load1': 0, 'load5': 0, 'load15': 0, 'cpu_count': cpu_count, 'is_windows': True}


def check_port(host, port, timeout=2):
    """
    检查指定主机的端口是否存活（TCP连接测试）。
    返回 True 表示端口可达，False 表示不可达。
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        sock.close()
        return result == 0
    except Exception:
        return False


def colorize(value, warning, critical, suffix='%'):
    """
    根据值与阈值的对比，返回带颜色的字符串。
    - 正常：绿色
    - 告警：黄色
    - 严重：红色
    """
    if value >= critical:
        return f"{Color.RED}{Color.BOLD}{value}{suffix}{Color.RESET}"
    elif value >= warning:
        return f"{Color.YELLOW}{value}{suffix}{Color.RESET}"
    else:
        return f"{Color.GREEN}{value}{suffix}{Color.RESET}"


def print_header(title):
    """打印格式化的报告标题"""
    width = 60
    print()
    print(f"{Color.BOLD}{Color.BLUE}{'=' * width}{Color.RESET}")
    print(f"{Color.BOLD}{Color.BLUE}  {title}{Color.RESET}")
    print(f"{Color.BOLD}{Color.BLUE}{'=' * width}{Color.RESET}")


def print_section(title):
    """打印报告小节标题"""
    print(f"\n{Color.BOLD}--- {title} ---{Color.RESET}")


def run_health_check(config):
    """
    执行完整的健康检查流程，生成格式化报告。

    Args:
        config: 配置字典，包含阈值和端口列表
    """
    hc = config.get('health_check', {})
    cpu_cfg = hc.get('cpu', {'warning': 70, 'critical': 90})
    mem_cfg = hc.get('memory', {'warning': 75, 'critical': 90})
    disk_cfg = hc.get('disk', {'warning': 80, 'critical': 95})
    load_cfg = hc.get('load', {'warning_ratio': 0.8, 'critical_ratio': 1.0})
    ports_to_check = config.get('ports', [22, 80, 443, 3306])

    print_header(f"服务器健康检查报告 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # ---- 1. CPU 使用率 ----
    print_section("CPU 使用率")
    cpu_usage = get_cpu_usage()
    print(f"  CPU 当前使用率: {colorize(cpu_usage, cpu_cfg['warning'], cpu_cfg['critical'])}")
    if cpu_usage >= cpu_cfg['critical']:
        print(f"  {Color.RED}  [CRIT] 严重告警：CPU使用率超过 {cpu_cfg['critical']}%！请立即排查！{Color.RESET}")
    elif cpu_usage >= cpu_cfg['warning']:
        print(f"  {Color.YELLOW}  [WARN] 告警：CPU使用率超过 {cpu_cfg['warning']}%，建议关注{Color.RESET}")

    # ---- 2. 内存使用率 ----
    print_section("内存使用率")
    mem_usage = get_memory_usage()
    print(f"  内存当前使用率: {colorize(mem_usage, mem_cfg['warning'], mem_cfg['critical'])}")
    if mem_usage >= mem_cfg['critical']:
        print(f"  {Color.RED}  [CRIT] 严重告警：内存使用率超过 {mem_cfg['critical']}%！{Color.RESET}")
    elif mem_usage >= mem_cfg['warning']:
        print(f"  {Color.YELLOW}  [WARN] 告警：内存使用率超过 {mem_cfg['warning']}%，建议关注{Color.RESET}")

    # ---- 3. 磁盘使用率 ----
    print_section("磁盘使用率")
    disks = get_disk_usage()
    if not disks:
        print(f"  {Color.YELLOW}  未能获取磁盘信息{Color.RESET}")
    for disk in disks:
        pct = disk['percent']
        status = colorize(pct, disk_cfg['warning'], disk_cfg['critical'])
        print(f"  挂载点 {disk['mount']:20s}  "
              f"总: {disk['total_gb']:>6.1f}G  "
              f"已用: {disk['used_gb']:>6.1f}G  "
              f"使用率: {status}")
        if pct >= disk_cfg['critical']:
            print(f"  {Color.RED}  [CRIT] 严重告警：磁盘 {disk['mount']} 使用率超过 {disk_cfg['critical']}%！{Color.RESET}")
        elif pct >= disk_cfg['warning']:
            print(f"  {Color.YELLOW}  [WARN] 告警：磁盘 {disk['mount']} 使用率超过 {disk_cfg['warning']}%{Color.RESET}")

    # ---- 4. 系统负载 ----
    print_section("系统负载")
    load = get_load_average()
    cpu_count = load['cpu_count']
    warn_threshold = cpu_count * load_cfg['warning_ratio']
    crit_threshold = cpu_count * load_cfg['critical_ratio']

    if load.get('is_windows'):
        print(f"  {Color.YELLOW}  当前为Windows环境，负载数据用CPU使用率近似{Color.RESET}")

    load1_val = load['load1']
    ratio = round(load1_val / cpu_count, 2)
    load_status = colorize(load1_val, warn_threshold, crit_threshold, suffix='')
    print(f"  1分钟负载: {load_status}  (CPU核数: {cpu_count}, 负载比: {ratio})")
    print(f"  5分钟负载: {load['load5']}")
    print(f"  15分钟负载: {load['load15']}")

    if load1_val >= crit_threshold:
        print(f"  {Color.RED}  [CRIT] 严重告警：系统负载过高！{Color.RESET}")
    elif load1_val >= warn_threshold:
        print(f"  {Color.YELLOW}  [WARN] 告警：系统负载偏高，建议排查{Color.RESET}")

    # ---- 5. 端口存活检查 ----
    print_section("端口存活检查 (本机)")
    for port in ports_to_check:
        alive = check_port('127.0.0.1', port)
        if alive:
            print(f"  端口 {port:>5d}: {Color.GREEN}● 存活{Color.RESET}")
        else:
            print(f"  端口 {port:>5d}: {Color.RED}✖ 不可达{Color.RESET}")

    # ---- 6. 汇总 ----
    print_header("检查完成")
    issues = []
    if cpu_usage >= cpu_cfg['critical']:
        issues.append(f"CPU使用率严重超标 ({cpu_usage}%)")
    if cpu_usage >= cpu_cfg['warning']:
        issues.append(f"CPU使用率告警 ({cpu_usage}%)")
    if mem_usage >= mem_cfg['critical']:
        issues.append(f"内存使用率严重超标 ({mem_usage}%)")
    if mem_usage >= mem_cfg['warning']:
        issues.append(f"内存使用率告警 ({mem_usage}%)")
    for disk in disks:
        if disk['percent'] >= disk_cfg['critical']:
            issues.append(f"磁盘 {disk['mount']} 严重超标 ({disk['percent']}%)")
        elif disk['percent'] >= disk_cfg['warning']:
            issues.append(f"磁盘 {disk['mount']} 告警 ({disk['percent']}%)")
    if load1_val >= crit_threshold:
        issues.append(f"系统负载严重超标 (load: {load1_val})")

    if issues:
        print(f"\n{Color.RED}{Color.BOLD}发现 {len(issues)} 个问题：{Color.RESET}")
        for issue in issues:
            print(f"  {Color.RED}• {issue}{Color.RESET}")
    else:
        print(f"\n{Color.GREEN}{Color.BOLD}✓ 所有检查项正常{Color.RESET}")

    print()
    return len(issues)


def main():
    """主入口：解析命令行参数并执行健康检查"""
    parser = argparse.ArgumentParser(
        description='服务器健康检查脚本 - 检查CPU、内存、磁盘、负载、端口',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python check_health.py                      # 使用默认配置和config.yaml
  python check_health.py --config myconf.yaml  # 指定配置文件
  python check_health.py --ports 80,443,8080  # 指定检查端口（覆盖配置文件）
        """
    )
    parser.add_argument('--config', '-c', default='config.yaml',
                        help='配置文件路径（默认: config.yaml）')
    parser.add_argument('--ports', '-p', type=str,
                        help='要检查的端口列表，逗号分隔（如: 22,80,443）')
    args = parser.parse_args()

    config = load_config(args.config)

    # 命令行端口参数覆盖配置文件
    if args.ports:
        try:
            config['ports'] = [int(p.strip()) for p in args.ports.split(',')]
        except ValueError:
            print(f"{Color.RED}[ERROR] 端口格式错误，示例: 22,80,443{Color.RESET}")
            sys.exit(1)

    # Windows兼容性处理：UTF-8控制台 + 提示
    if sys.platform == 'win32':
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass
        print(f"{Color.YELLOW}[INFO] 检测到Windows环境，部分指标使用wmic获取{Color.RESET}")

    issue_count = run_health_check(config)
    sys.exit(0 if issue_count == 0 else 1)


if __name__ == '__main__':
    main()
