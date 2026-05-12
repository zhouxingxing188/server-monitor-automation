#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键备份脚本 (Python版)
功能：备份指定目录为tar.gz压缩包，自动清理旧备份，输出备份日志。
用法：python backup.py [选项]

Windows下可直接运行，无需WSL/Git Bash。
"""

import os
import sys
import re
import argparse
import tarfile
import logging
import hashlib
from datetime import datetime, timedelta
from pathlib import Path


# 尝试加载 yaml 配置
try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


# ---- 配置加载 ----

def load_config(config_path="config.yaml"):
    """加载YAML配置文件，返回配置字典"""
    if not os.path.exists(config_path):
        return _default_config()

    with open(config_path, 'r', encoding='utf-8') as f:
        if HAS_YAML:
            return yaml.safe_load(f)
        content = f.read()

    # 简易YAML解析（不依赖PyYAML）
    result = {}
    current_section = None
    current_sub = None
    for line in content.split('\n'):
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue

        if not line.startswith(' ') and ':' in stripped and not stripped.startswith('-'):
            key = stripped.split(':')[0].strip()
            if key:
                current_section = key
                result[current_section] = {}
                current_sub = None
            continue

        if stripped.startswith('- '):
            val = stripped[2:].strip().strip('"').strip("'")
            if current_section:
                if current_sub:
                    if current_sub not in result[current_section]:
                        result[current_section][current_sub] = []
                    result[current_section][current_sub].append(val)
                else:
                    result[current_section].setdefault('source_dirs', [])
                    result[current_section]['source_dirs'].append(val)
            continue

        if line.startswith('  ') and ':' in stripped and not stripped.startswith('-'):
            parts = stripped.split(':', 1)
            key = parts[0].strip()
            val = parts[1].strip().strip('"').strip("'") if len(parts) > 1 else ''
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

    # 对backup section做特殊处理：source_dirs可能在backup下
    if 'backup' in result:
        # 确保有source_dirs
        if 'source_dirs' not in result['backup']:
            # 检查是否有单数形式
            pass
    return result


def _default_config():
    """返回默认配置"""
    return {
        'backup': {
            'source_dirs': ['/var/log', '/etc/nginx'],
            'backup_root': './backups',
            'retention_days': 7,
            'log_file': './backups/backup.log',
        }
    }
# ✅ 在这里插入MD5校验函数（完美位置）
def calculate_md5(file_path):
    """计算文件的MD5校验值，支持大文件分块读取，避免内存溢出"""
    md5_hash = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            md5_hash.update(chunk)
    return md5_hash.hexdigest()

# ---- 日志配置 ----

class LogFormatter(logging.Formatter):
    """自定义日志格式，支持ANSI颜色"""

    COLOR_MAP = {
        'INFO': '\033[92m',    # 绿色
        'WARNING': '\033[93m', # 黄色
        'ERROR': '\033[91m',   # 红色
    }
    RESET = '\033[0m'

    def format(self, record):
        """格式化日志记录，添加颜色和时间戳"""
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        level = record.levelname
        color = self.COLOR_MAP.get(level, '')
        msg = record.getMessage()
        formatted = f"[{timestamp}] [{level}] {msg}"
        if color:
            formatted = f"{color}{formatted}{self.RESET}"
        return formatted


def setup_logger(log_file=None, dry_run=False):
    """配置日志系统，同时输出到终端和日志文件"""
    logger = logging.getLogger('backup')
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    # 控制台输出（带颜色）
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(LogFormatter())
    logger.addHandler(console_handler)

    # 文件输出（不带颜色）
    if log_file and not dry_run:
        log_dir = os.path.dirname(log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_formatter = logging.Formatter(
            '%(asctime)s [%(levelname)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)

    return logger


# ---- 备份功能 ----

def create_backup(source_dir, backup_root, date_str, logger, dry_run=False):
    """
    备份指定目录为tar.gz压缩包。

    Args:
        source_dir: 源目录路径
        backup_root: 备份根目录
        date_str: 日期字符串（用于命名）
        logger: 日志记录器
        dry_run: 模拟运行模式

    Returns:
        bool: 成功返回True，失败返回False
    """
    # 生成安全的目录名（将路径分隔符替换为下划线）
    safe_name = source_dir.replace('\\', '/').lstrip('/').replace('/', '_')
    if not safe_name:
        safe_name = 'root'

    archive_name = f"{safe_name}_{date_str}.tar.gz"
    target_dir = os.path.join(backup_root, date_str)
    archive_path = os.path.join(target_dir, archive_name)

    # 检查源目录是否存在
    if not os.path.isdir(source_dir):
        logger.warning(f"源目录不存在，跳过: {source_dir}")
        return False

    if dry_run:
        logger.info(f"[DRY-RUN] 将备份: {source_dir} -> {archive_path}")
        return True

    # 创建目标目录
    os.makedirs(target_dir, exist_ok=True)

    logger.info(f"正在备份: {source_dir} -> {archive_path}")

    try:
        with tarfile.open(archive_path, 'w:gz') as tar:
#            tar.add(source_dir, arcname=os.path.basename(source_dir))
# 处理文件名，去掉开头的点，避免生成._开头的隐藏文件
            arcname = os.path.basename(source_dir).lstrip('.')
            tar.add(source_dir, arcname=arcname)

        # 获取备份文件大小
        size_bytes = os.path.getsize(archive_path)
        size_str = _format_size(size_bytes)
        logger.info(f"备份完成: {archive_path} (大小: {size_str})")
        # 生成MD5校验文件
        md5_value = calculate_md5(archive_path)
        md5_file = f"{archive_path}.md5"
        with open(md5_file, "w", encoding="utf-8") as f:
            f.write(f"{md5_value}  {os.path.basename(archive_path)}")
        logger.info(f"生成MD5校验文件：{md5_file}")

        return True
    except Exception as e:
        logger.error(f"备份失败: {source_dir} - {e}")
        return False


def cleanup_old_backups(backup_root, retention_days, logger, dry_run=False):
    """
    清理超过保留天数的旧备份目录。

    Args:
        backup_root: 备份根目录
        retention_days: 保留天数
        logger: 日志记录器
        dry_run: 模拟运行模式
    """
    if not os.path.isdir(backup_root):
        logger.info(f"备份目录不存在，无需清理: {backup_root}")
        return

    logger.info(f"正在清理 {retention_days} 天前的旧备份...")

    cutoff_time = datetime.now() - timedelta(days=retention_days)
    deleted_count = 0

    try:
        for entry in os.listdir(backup_root):
            entry_path = os.path.join(backup_root, entry)
            if not os.path.isdir(entry_path):
                continue

            # 检查目录修改时间
            mtime = datetime.fromtimestamp(os.path.getmtime(entry_path))
            if mtime < cutoff_time:
                if dry_run:
                    logger.info(f"[DRY-RUN] 将删除: {entry_path}")
                else:
                    logger.info(f"删除旧备份: {entry_path}")
                    _remove_dir(entry_path)
                deleted_count += 1
    except Exception as e:
        logger.error(f"清理旧备份时出错: {e}")
        return

    if deleted_count == 0:
        logger.info("没有需要清理的旧备份")
    else:
        logger.info(f"清理完成，删除了 {deleted_count} 个旧备份目录")


def _remove_dir(path):
    """递归删除目录"""
    import shutil
    shutil.rmtree(path, ignore_errors=True)


def _format_size(size_bytes):
    """格式化文件大小（Bytes -> 人类可读）"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024:
            return f"{size_bytes:.1f}{unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f}PB"


def print_banner(logger):
    """打印脚本横幅"""
    print()
    print(f"\033[1m\033[94m{'=' * 60}\033[0m")
    print(f"\033[1m\033[94m  一键备份脚本 (Python版)\033[0m")
    print(f"\033[1m\033[94m  运行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\033[0m")
    print(f"\033[1m\033[94m{'=' * 60}\033[0m")
    print()


# ---- 主流程 ----

def run_backup(source_dirs, backup_root, retention_days, log_file, dry_run=False):
    """
    执行完整的备份流程。

    Args:
        source_dirs: 源目录列表
        backup_root: 备份根目录
        retention_days: 保留天数
        log_file: 日志文件路径
        dry_run: 模拟运行模式

    Returns:
        int: 失败数量
    """
    logger = setup_logger(log_file, dry_run)

    print_banner(logger)

    date_str = datetime.now().strftime('%Y%m%d_%H%M%S')

    logger.info(f"备份根目录: {backup_root}")
    logger.info(f"保留天数: {retention_days} 天")
    logger.info(f"备份日期: {date_str}")
    logger.info(f"源目录数量: {len(source_dirs)}")
    if dry_run:
        logger.warning("*** 模拟运行模式，不会实际创建/删除文件 ***")

    # 创建备份根目录
    if not dry_run:
        os.makedirs(backup_root, exist_ok=True)

    # 备份每个源目录
    success_count = 0
    fail_count = 0
    for src in source_dirs:
        if create_backup(src, backup_root, date_str, logger, dry_run):
            success_count += 1
        else:
            fail_count += 1

    # 清理旧备份
    cleanup_old_backups(backup_root, retention_days, logger, dry_run)

    # 输出汇总
    print()
    print(f"\033[1m\033[94m{'=' * 60}\033[0m")
    print(f"\033[1m\033[94m  备份汇总\033[0m")
    print(f"\033[1m\033[94m{'=' * 60}\033[0m")
    print(f"  成功: \033[92m{success_count}\033[0m 个")
    if fail_count > 0:
        print(f"  失败: \033[91m{fail_count}\033[0m 个")
    print(f"  备份位置: {os.path.join(backup_root, date_str)}/")
    if not dry_run and log_file:
        print(f"  日志文件: {log_file}")
    print()

    return fail_count


def main():
    """主入口：解析命令行参数并执行备份"""
    # Windows 控制台 UTF-8 编码支持
    if sys.platform == 'win32':
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description='一键备份脚本 - 压缩备份目录并自动清理旧备份',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python backup.py                                      # 使用默认配置
  python backup.py -s /var/log -s /etc/nginx             # 指定备份源目录
  python backup.py -d /mnt/backups -r 30                 # 自定义备份目录和保留期
  python backup.py --dry-run                             # 预览将要执行的操作

Windows示例:
  python backup.py -s C:\\MyApp\\logs -s C:\\MyApp\\config  # 备份Windows目录
  python backup.py -s "C:\\Program Files\\MyApp\\data" -d D:\\backups
        """
    )
    parser.add_argument('-s', '--source', action='append', dest='source_dirs',
                        help='要备份的源目录（可多次指定，覆盖默认值）')
    parser.add_argument('-d', '--backup-dir', default=None,
                        help='备份文件存放目录（默认: ./backups）')
    parser.add_argument('-r', '--retention', type=int, default=None,
                        help='备份保留天数（默认: 7天）')
    parser.add_argument('-c', '--config', default='config.yaml',
                        help='配置文件路径（默认: config.yaml）')
    parser.add_argument('-l', '--log-file', default=None,
                        help='日志文件路径')
    parser.add_argument('--dry-run', action='store_true',
                        help='模拟运行，显示将要执行的操作但不实际执行')

    args = parser.parse_args()

    # 加载配置文件
    config = load_config(args.config)
    backup_config = config.get('backup', {})

    # 命令行参数覆盖配置文件，配置文件覆盖默认值
    source_dirs = args.source_dirs or backup_config.get('source_dirs', ['/var/log', '/etc/nginx'])
    backup_root = args.backup_dir or backup_config.get('backup_root', './backups')
    retention_days = args.retention or backup_config.get('retention_days', 7)
    log_file = args.log_file or backup_config.get('log_file', './backups/backup.log')

    fail_count = run_backup(
        source_dirs=source_dirs,
        backup_root=backup_root,
        retention_days=retention_days,
        log_file=log_file,
        dry_run=args.dry_run,
    )

    sys.exit(0 if fail_count == 0 else 1)


if __name__ == '__main__':
    #支持校验文件备份完整性
    if len(sys.argv) == 3 and sys.argv[1] == "verify":
        backup_file = sys.argv[2]
        md5_file = f"{backup_file}.md5"
        if not os.path.exists(md5_file):
            print(f"错误：校验文件 {md5_file} 不存在")
            sys.exit(1)

        with open(md5_file, "r",encoding="utf-8") as f:
            saved_md5 = f.read().split()[0]

        current_md5 = calculate_md5(backup_file)

        if current_md5 == saved_md5:
            print(f"校验通过！文件 {backup_file} 完整无损")
            sys.exit(0)
        else:
            print(f"校验失败！ 文件 {backup_file} 已损坏或被篡改")
        sys.exit(1)

    main()
