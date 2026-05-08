#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
批量执行命令脚本
功能：读取服务器列表配置文件，通过SSH批量执行命令，输出每台服务器的执行结果。
用法：python batch_run.py [命令] [选项]

示例：
  python batch_run.py "df -h"                          # 批量查看磁盘空间
  python batch_run.py "uptime"                         # 批量查看运行时间
  python batch_run.py "systemctl status nginx" --hosts web-*  # 指定主机
  python batch_run.py --list                           # 列出所有配置的服务器
"""

import os
import re
import sys
import argparse
import subprocess
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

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


# 线程安全的打印锁
print_lock = Lock()


def load_config(config_path="config.yaml"):
    """加载配置文件"""
    if not os.path.exists(config_path):
        return {'batch_run': {'server_list': './servers.txt', 'ssh_port': 22,
                               'ssh_user': 'root', 'timeout': 30}}

    with open(config_path, 'r', encoding='utf-8') as f:
        content = f.read()

    if HAS_YAML:
        return yaml.safe_load(content)
    else:
        # 简易解析
        config = {'batch_run': {}}
        for line in content.split('\n'):
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            if ':' in stripped and not stripped.startswith('-'):
                parts = stripped.split(':', 1)
                key = parts[0].strip()
                val = parts[1].strip().strip('"').strip("'")
                if val:
                    try:
                        val = float(val) if '.' in val else int(val)
                    except ValueError:
                        pass
                    config['batch_run'][key] = val
        return config


def parse_server_list(file_path):
    """
    解析服务器列表文件。

    文件格式（空格/Tab分隔）：
        主机名  IP地址  [SSH端口]  [SSH用户]

    Args:
        file_path: 服务器列表文件路径

    Returns:
        list of dict: [{'hostname': ..., 'ip': ..., 'port': 22, 'user': 'root'}, ...]
    """
    servers = []
    if not os.path.exists(file_path):
        print(f"{Color.RED}[ERROR] 服务器列表文件不存在: {file_path}{Color.RESET}")
        return servers

    with open(file_path, 'r', encoding='utf-8') as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            # 跳过空行和注释
            if not line or line.startswith('#'):
                continue

            parts = line.split()
            if len(parts) < 2:
                print(f"{Color.YELLOW}[WARN] 第{line_num}行格式不正确，跳过: {line}{Color.RESET}")
                continue

            hostname = parts[0]
            ip = parts[1]
            port = int(parts[2]) if len(parts) >= 3 else 22
            user = parts[3] if len(parts) >= 4 else 'root'

            servers.append({
                'hostname': hostname,
                'ip': ip,
                'port': port,
                'user': user,
            })

    return servers


def filter_servers(servers, host_filter=None):
    """
    按主机名过滤服务器列表（支持通配符 *）。

    Args:
        servers: 服务器列表
        host_filter: 过滤表达式，如 "web-*"、"db-master"

    Returns:
        list of dict: 过滤后的服务器列表
    """
    if not host_filter:
        return servers

    # 将通配符表达式转为正则
    pattern = host_filter.replace('*', '.*')
    try:
        regex = re.compile(pattern)
    except re.error:
        print(f"{Color.RED}[ERROR] 主机过滤表达式无效: {host_filter}{Color.RESET}")
        return servers

    return [s for s in servers if regex.match(s['hostname'])]


def ssh_execute(server, command, timeout=30, ssh_key=None):
    """
    通过SSH在远程服务器上执行命令。

    Args:
        server: 服务器信息字典 {'hostname': ..., 'ip': ..., 'port': ..., 'user': ...}
        command: 要执行的命令
        timeout: 超时时间（秒）
        ssh_key: SSH私钥路径（可选）

    Returns:
        dict: {'hostname': ..., 'success': True/False, 'stdout': ..., 'stderr': ..., 'elapsed': ...}
    """
    hostname = server['hostname']
    ip = server['ip']
    port = server['port']
    user = server['user']

    # 构建SSH命令
    ssh_cmd = ['ssh']
    if ssh_key:
        ssh_cmd.extend(['-i', ssh_key])
    ssh_cmd.extend([
        '-o', 'StrictHostKeyChecking=no',       # 不检查主机密钥（运维环境常见）
        '-o', f'ConnectTimeout={min(timeout, 10)}',  # 连接超时
        '-o', 'BatchMode=yes',                   # 禁止交互式密码提示
        '-p', str(port),
        f'{user}@{ip}',
        command,
    ])

    start_time = time.time()
    try:
        result = subprocess.run(
            ssh_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        elapsed = round(time.time() - start_time, 2)
        return {
            'hostname': hostname,
            'ip': ip,
            'success': result.returncode == 0,
            'returncode': result.returncode,
            'stdout': result.stdout.strip(),
            'stderr': result.stderr.strip(),
            'elapsed': elapsed,
        }
    except subprocess.TimeoutExpired:
        elapsed = round(time.time() - start_time, 2)
        return {
            'hostname': hostname,
            'ip': ip,
            'success': False,
            'returncode': -1,
            'stdout': '',
            'stderr': f'命令执行超时（>{timeout}秒）',
            'elapsed': elapsed,
        }
    except FileNotFoundError:
        return {
            'hostname': hostname,
            'ip': ip,
            'success': False,
            'returncode': -1,
            'stdout': '',
            'stderr': 'SSH客户端未找到，请确认已安装OpenSSH',
            'elapsed': 0,
        }
    except Exception as e:
        return {
            'hostname': hostname,
            'ip': ip,
            'success': False,
            'returncode': -1,
            'stdout': '',
            'stderr': str(e),
            'elapsed': 0,
        }


def print_header(title):
    """打印格式化的报告标题"""
    width = 70
    print()
    print(f"{Color.BOLD}{Color.BLUE}{'=' * width}{Color.RESET}")
    print(f"{Color.BOLD}{Color.BLUE}  {title}{Color.RESET}")
    print(f"{Color.BOLD}{Color.BLUE}{'=' * width}{Color.RESET}")


def print_result(result, show_output=True):
    """
    打印单台服务器的执行结果。

    Args:
        result: ssh_execute返回的结果字典
        show_output: 是否显示命令输出（失败时始终显示）
    """
    hostname = result['hostname']
    ip = result['ip']
    success = result['success']
    elapsed = result['elapsed']
    stdout = result['stdout']
    stderr = result['stderr']

    if success:
        status = f"{Color.GREEN}✓ 成功{Color.RESET}"
    else:
        status = f"{Color.RED}✗ 失败 (exit={result['returncode']}){Color.RESET}"

    print(f"\n{Color.BOLD}{Color.CYAN}[{hostname}] {ip}{Color.RESET} - {status} - 耗时 {elapsed}s")

    # 有输出时显示
    if stdout and show_output:
        # 缩进现实输出
        for line in stdout.split('\n'):
            print(f"  {line}")
    elif stdout and not show_output:
        # 只显示前5行
        lines = stdout.split('\n')
        for line in lines[:5]:
            print(f"  {line}")
        if len(lines) > 5:
            print(f"  {Color.YELLOW}... (共 {len(lines)} 行，已截断){Color.RESET}")

    if stderr:
        print(f"  {Color.YELLOW}[STDERR] {stderr}{Color.RESET}")


def run_batch(servers, command, config, ssh_key=None, parallel=True, max_workers=5):
    """
    在多个服务器上批量执行命令。

    Args:
        servers: 服务器列表
        command: 要执行的命令
        config: 配置字典
        ssh_key: SSH私钥路径
        parallel: 是否并行执行
        max_workers: 并行执行时的最大线程数
    """
    br_config = config.get('batch_run', {})
    timeout = br_config.get('timeout', 30)

    print_header(f"批量执行命令 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  命令: {Color.BOLD}{command}{Color.RESET}")
    print(f"  目标服务器: {len(servers)} 台")
    print(f"  执行模式: {'并行' if parallel else '串行'}")

    results = []
    start_time = time.time()

    if parallel and len(servers) > 1:
        # 并行执行
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_server = {
                executor.submit(ssh_execute, server, command, timeout, ssh_key): server
                for server in servers
            }
            for future in as_completed(future_to_server):
                result = future.result()
                with print_lock:
                    results.append(result)
                    print_result(result)
    else:
        # 串行执行
        for server in servers:
            result = ssh_execute(server, command, timeout, ssh_key)
            results.append(result)
            print_result(result)

    total_elapsed = round(time.time() - start_time, 2)

    # ---- 汇总 ----
    print_header("执行汇总")
    success_count = sum(1 for r in results if r['success'])
    fail_count = len(results) - success_count

    print(f"  总服务器数: {len(results)}")
    print(f"  成功: {Color.GREEN}{success_count}{Color.RESET}")
    if fail_count > 0:
        print(f"  失败: {Color.RED}{fail_count}{Color.RESET}")
        print(f"\n  {Color.RED}失败列表:{Color.RESET}")
        for r in results:
            if not r['success']:
                print(f"    {Color.RED}✗ {r['hostname']} ({r['ip']}): {r['stderr']}{Color.RESET}")
    print(f"  总耗时: {total_elapsed}s")
    print()

    return fail_count


def main():
    """主入口：解析命令行参数并执行批量命令"""
    # Windows 控制台 UTF-8 编码支持
    if sys.platform == 'win32':
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description='批量执行命令脚本 - 通过SSH在多台服务器上执行命令',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python batch_run.py "df -h"                           # 检查所有服务器磁盘空间
  python batch_run.py "uptime"                          # 查看所有服务器运行时间
  python batch_run.py "free -m" --hosts "web-*"         # 仅web服务器
  python batch_run.py "systemctl status nginx" --serial # 串行执行
  python batch_run.py --list                            # 列出配置的所有服务器
  python batch_run.py "yum update -y" --hosts "db-*" --timeout 300  # 长时间任务
        """
    )
    parser.add_argument('command', nargs='?',
                        help='要在远程服务器上执行的命令（用引号包裹）')
    parser.add_argument('--config', '-c', default='config.yaml',
                        help='配置文件路径（默认: config.yaml）')
    parser.add_argument('--hosts', '-H', type=str,
                        help='按主机名过滤（支持通配符，如 "web-*"）')
    parser.add_argument('--timeout', '-t', type=int, default=None,
                        help='命令执行超时时间（秒）')
    parser.add_argument('--serial', '-s', action='store_true',
                        help='串行执行（默认并行）')
    parser.add_argument('--workers', '-w', type=int, default=5,
                        help='并行执行的最大线程数（默认: 5）')
    parser.add_argument('--ssh-key', '-k', type=str,
                        help='SSH私钥文件路径')
    parser.add_argument('--list', '-l', action='store_true',
                        help='列出所有配置的服务器并退出')
    parser.add_argument('--no-output', '-q', action='store_true',
                        help='不显示命令输出（仅显示执行状态）')
    args = parser.parse_args()

    config = load_config(args.config)
    br_config = config.get('batch_run', {})

    server_list_path = br_config.get('server_list', './servers.txt')
    servers = parse_server_list(server_list_path)

    if not servers:
        print(f"{Color.RED}[ERROR] 没有可用的服务器，请检查 {server_list_path}{Color.RESET}")
        sys.exit(1)

    # 按主机名过滤
    if args.hosts:
        servers = filter_servers(servers, args.hosts)
        if not servers:
            print(f"{Color.RED}[ERROR] 没有匹配 '{args.hosts}' 的服务器{Color.RESET}")
            sys.exit(1)

    # --list 模式：列出服务器
    if args.list:
        print_header("服务器列表")
        for s in servers:
            print(f"  {s['hostname']:20s} {s['ip']:15s} 端口:{s['port']:<5d} 用户:{s['user']}")
        print(f"\n  共 {len(servers)} 台服务器")
        print()
        sys.exit(0)

    # 检查命令是否提供
    if not args.command:
        parser.print_help()
        print(f"\n{Color.RED}[ERROR] 请提供要执行的命令{Color.RESET}")
        sys.exit(1)

    # 超时时间：命令行 > 配置文件 > 默认值30
    if args.timeout is not None:
        br_config['timeout'] = args.timeout
    config['batch_run'] = br_config

    fail_count = run_batch(
        servers=servers,
        command=args.command,
        config=config,
        ssh_key=args.ssh_key,
        parallel=not args.serial,
        max_workers=args.workers,
    )

    sys.exit(0 if fail_count == 0 else 1)


if __name__ == '__main__':
    main()
