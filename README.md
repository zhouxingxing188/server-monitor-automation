# 服务器运维自动化工具箱

一个面向运维场景的实用工具集，涵盖健康检查、日志分析、自动备份、批量执行等核心运维场景。支持 **Linux** 和 **Windows** 双平台。

## 项目结构

```
ops-toolbox/
├── check_health.py      # 服务器健康检查脚本（Python）
├── log_analyzer.py      # Nginx访问日志分析脚本（Python）
├── backup.sh            # 一键备份Shell脚本（Linux/Bash）
├── backup.py            # 一键备份脚本（Python，Windows兼容）
├── batch_run.py         # 批量SSH执行命令脚本（Python）
├── config.yaml          # 统一配置文件（阈值、路径、策略）
├── servers.txt          # 服务器列表配置
├── sample_logs/
│   └── access.log       # Nginx日志样例（34条用于测试）
├── README.md            # 项目文档
└── QUICKSTART.md        # 快速开始指南
```

## 技术栈

| 组件 | 语言 | 依赖 |
|------|------|------|
| check_health.py | Python 3 | 无（内置库） |
| log_analyzer.py | Python 3 | 无（内置库） |
| backup.sh | Bash 4+ | tar, find |
| backup.py | Python 3 | 无（内置 tarfile） |
| batch_run.py | Python 3 | 无（内置库） |

- **仅使用 Python 内置库** — subprocess, socket, os, re, collections, concurrent.futures, tarfile, logging
- **可选依赖** — PyYAML（`pip install pyyaml`，不安装时自动降级为内置简易解析器）
- **零部署成本** — 拷贝即用，无需联网安装依赖

---

## 环境要求

### Linux
- Python 3.6+
- Bash 4.0+（仅 backup.sh 需要）

### Windows
- Python 3.6+
- backup.sh 需要通过 WSL / Git Bash 运行，或直接使用 `backup.py`（推荐）
- batch_run.py 需要安装 OpenSSH 客户端（Windows 10 1809+ 自带）

---

## 快速开始

### 1. 安装可选依赖（推荐）

```bash
pip install pyyaml
```

### 2. 配置

编辑 `config.yaml` 修改阈值、端口列表、备份路径等参数。所有参数都有合理的默认值，不修改也能直接运行。

编辑 `servers.txt` 添加需要管理的服务器列表。

### 3. 运行

```bash
# 健康检查
python check_health.py

# 日志分析
python log_analyzer.py

# 备份（Linux）
./backup.sh

# 备份（Windows / 无Bash环境）
python backup.py

# 批量执行
python batch_run.py --list
```

---

## 脚本详解

### 一、服务器健康检查 (`check_health.py`)

**功能:**
- CPU 使用率检查（两次采样取差值，更精确）
- 内存使用率检查（Linux: `/proc/meminfo`，Windows: `wmic`）
- 磁盘使用率检查（所有挂载点，Windows/Linux 双平台支持）
- 指定端口 TCP 存活检测
- 系统负载检查（1/5/15分钟，含负载比）
- 异常项 ANSI 颜色标注（绿/黄/红三级告警）
- Windows: 自动检测平台，使用 wmic 获取系统指标，UTF-8 控制台适配

**用法:**

```bash
# 基础用法
python check_health.py

# 指定配置文件
python check_health.py --config my_config.yaml

# 指定检查端口（覆盖配置文件）
python check_health.py --ports 22,80,443,8080,3306

# 在Windows上运行（自动适配）
python check_health.py
```

**输出示例:**

```
============================================================
  服务器健康检查报告 - 2026-05-05 16:59:25
============================================================

--- CPU 使用率 ---
  CPU 当前使用率: 45.0%

--- 内存使用率 ---
  内存当前使用率: 89.3%
  [WARN] 告警：内存使用率超过 75%，建议关注

--- 磁盘使用率 ---
  挂载点 C:           总:  200.0G  已用:  160.9G  使用率: 80.5%
  [WARN] 告警：磁盘 C: 使用率超过 80%
```

**技术要点:**
- Linux下CPU使用率采用两次 `/proc/stat` 采样取差值，间隔0.5秒，避免瞬时抖动
- Windows下使用 `wmic` 命令获取系统指标，通过解析 wmic 表头自动匹配列位置
- 内存使用率 = `(Total - Free) / Total * 100`，KB单位直接计算
- 退出码: 0 = 全部正常，1 = 存在异常项

---

### 二、日志分析脚本 (`log_analyzer.py`)

**功能:**
- 解析 Nginx combined 格式访问日志（兼容简化格式）
- 统计访问量 Top N IP（标注内网/高频标签）
- HTTP 状态码分布统计（按 2xx/3xx/4xx/5xx 着色）
- 热门请求路径 Top N（带ASCII进度条可视化）
- 异常检测：404 占比过高（扫描探测）、5xx 占比过高（服务异常）、单IP 高频访问（CC攻击）

**用法:**

```bash
# 分析默认日志文件（sample_logs/access.log）
python log_analyzer.py

# 指定日志文件
python log_analyzer.py --file /var/log/nginx/access.log

# 统计 Top 20
python log_analyzer.py --top 20
```

**输出示例:**

```
============================================================
  日志分析报告 - 2026-05-05 17:04:42
============================================================
  日志文件: ./sample_logs/access.log
  总请求数: 34

--- 访问量 Top10 IP ---
   1. 10.0.0.55          ██████████████████████████████     8 次 (内网)
   2. 192.168.1.100      ██████████████████░░░░░░░░░░░░     5 次 (内网)
   ...

--- HTTP状态码分布 ---
  200: █████████████████████████    17 次 ( 50.0%)
  404: █████████████████░░░░░░░░    12 次 ( 35.3%)

--- 异常检测 ---
  ⚠ 404请求占比 35.3%（12/34），可能存在扫描探测行为
```

**技术要点:**
- 采用正则表达式解析 combined 日志格式，兼容简化格式作为兜底
- 逐行读取文件（`for line in f`），大文件内存占用可控（只保留 Counter 统计结构）
- 内网 IP 识别：`10.x`, `192.168.x`, `172.16-31.x`
- 单IP 请求占比超过 30% 标记为高频访问

---

### 三、一键备份脚本 (`backup.sh` / `backup.py`)

**两个版本功能完全等价，按环境选择：**

| 特性 | backup.sh | backup.py |
|------|-----------|-----------|
| 运行环境 | Linux / macOS / WSL / Git Bash | 任何有 Python 3 的系统 |
| 压缩格式 | tar.gz | tar.gz（内置tarfile模块） |
| 源目录指定 | `-s` 参数 | `-s` 参数 |
| Dry-run | `--dry-run` | `--dry-run` |
| 日志文件 | 支持 | 支持 |
| 旧备份清理 | 支持（基于 mtime） | 支持（基于 mtime） |

**功能:**
- 备份指定目录，按日期 + 时间戳命名压缩包
- 自动删除超过保留天数的旧备份
- 详细备份日志（同时输出到终端和日志文件）
- Dry-run 模式预览操作
- 支持多源目录

**用法（backup.sh）:**

```bash
chmod +x backup.sh

# 基础用法
./backup.sh

# 指定备份源目录（可多个 -s）
./backup.sh -s /var/log -s /etc/nginx -s /home/app/data

# 自定义备份存储路径和保留天数
./backup.sh -d /mnt/nas/backups -r 30

# 模拟运行（预览操作，不实际执行）
./backup.sh --dry-run

#备份文件完整性校验
python backup.py verify ./backups/xxx.tar.gz
```

**用法（backup.py）:**

```bash
# 基础用法
python backup.py

# 指定备份源目录（可多个 -s）
python backup.py -s /var/log -s /etc/nginx

# Windows 示例
python backup.py -s C:\MyApp\logs -s C:\MyApp\config -d D:\backups

# 模拟运行
python backup.py --dry-run

# 校验备份文件完整性（替换为你的备份文件路径）
python backup.py verify "D:\test_backups\xxx.tar.gz"
```

**Windows 下运行 backup.sh 的方法:**

1. **WSL (推荐):** 安装 WSL2，在 Linux 子系统中直接运行 `./backup.sh`
2. **Git Bash:** 安装 Git for Windows，在 Git Bash 终端中运行 `./backup.sh`
3. **直接使用 backup.py:** 无需额外环境，`python backup.py` 即可

---

### 四、批量执行命令 (`batch_run.py`)

**功能:**
- 读取服务器列表配置文件，解析主机名/IP/端口/用户
- 通过 SSH 批量执行命令（支持并行/串行模式）
- 主机名通配符过滤（如 `web-*` 匹配所有 web 服务器）
- 超时控制和错误处理
- 格式化输出每台服务器的执行结果和汇总

**用法:**

```bash
# 查看所有配置的服务器
python batch_run.py --list

# 批量查看所有服务器的磁盘空间
python batch_run.py "df -h"

# 仅操作 web 服务器（通配符过滤）
python batch_run.py "systemctl status nginx" --hosts "web-*"

# 串行执行（默认并行）
python batch_run.py "yum update -y" --serial

# 指定超时和 SSH 密钥
python batch_run.py "du -sh /var/log" --timeout 60 --ssh-key ~/.ssh/id_rsa

# 不显示命令输出（仅看状态）
python batch_run.py "free -m" --no-output
```

**servers.txt 格式:**

```
# 主机名          IP地址            SSH端口  SSH用户
web-server-01     192.168.1.101    22       root
web-server-02     192.168.1.102    22       root
db-master         192.168.1.201    22       root
```

**技术要点:**
- 使用 `ThreadPoolExecutor` 实现并行执行，`threading.Lock` 保证输出不交错
- 超时控制：`ConnectTimeout` 和 `subprocess.timeout` 双重保护
- SSH 参数：`StrictHostKeyChecking=no` + `BatchMode=yes`（禁止交互式密码提示）
- Windows 需要安装 OpenSSH 客户端（`ssh` 命令可用）

---

## config.yaml 完整配置说明

```yaml
# ============================================================
# 服务器健康检查配置
# ============================================================
health_check:
  cpu:
    warning: 70       # CPU使用率警告阈值（%，超过显示黄色）
    critical: 90      # CPU使用率严重告警阈值（%，超过显示红色）
  memory:
    warning: 75       # 内存使用率警告阈值（%）
    critical: 90      # 内存使用率严重告警阈值（%）
  disk:
    warning: 80       # 磁盘使用率警告阈值（%）
    critical: 95      # 磁盘使用率严重告警阈值（%）
  load:
    warning_ratio: 0.8   # 系统负载警告阈值（CPU核心数的倍数）
    critical_ratio: 1.0  # 系统负载严重告警阈值

# ============================================================
# 端口检查列表
# ============================================================
ports:
  - 22                # SSH
  - 80                # HTTP
  - 443               # HTTPS
  - 3306              # MySQL
  # 可自行添加更多端口

# ============================================================
# 日志分析配置
# ============================================================
log_analyzer:
  nginx_log_path: "./sample_logs/access.log"  # Nginx日志文件路径
  top_n: 10            # 显示访问量最高的前N个IP和路径

# ============================================================
# 备份工具配置
# ============================================================
backup:
  source_dirs:         # 要备份的源目录列表
    - "/var/log"
    - "/etc/nginx"
  backup_root: "./backups"    # 备份文件存放根目录
  retention_days: 7            # 备份保留天数（超过自动删除）
  log_file: "./backups/backup.log"  # 备份日志文件路径

# ============================================================
# 批量执行工具配置
# ============================================================
batch_run:
  server_list: "./servers.txt"  # 服务器列表文件路径
  ssh_port: 22                  # SSH默认端口
  ssh_user: "root"              # SSH默认用户
  timeout: 30                   # 命令执行超时时间（秒）
```

| 配置路径 | 类型 | 默认值 | 说明 |
|----------|------|--------|------|
| `health_check.cpu.warning` | int | 70 | CPU 告警阈值 (%) |
| `health_check.cpu.critical` | int | 90 | CPU 严重告警阈值 (%) |
| `health_check.memory.warning` | int | 75 | 内存告警阈值 (%) |
| `health_check.memory.critical` | int | 90 | 内存严重告警阈值 (%) |
| `health_check.disk.warning` | int | 80 | 磁盘告警阈值 (%) |
| `health_check.disk.critical` | int | 95 | 磁盘严重告警阈值 (%) |
| `health_check.load.warning_ratio` | float | 0.8 | 负载告警（×核心数） |
| `health_check.load.critical_ratio` | float | 1.0 | 负载严重告警（×核心数） |
| `ports` | list | [22,80,443,3306] | 要检测的端口列表 |
| `log_analyzer.nginx_log_path` | string | ./sample_logs/access.log | 日志文件路径 |
| `log_analyzer.top_n` | int | 10 | Top N 统计数量 |
| `backup.source_dirs` | list | [/var/log, /etc/nginx] | 备份源目录列表 |
| `backup.backup_root` | string | ./backups | 备份存放目录 |
| `backup.retention_days` | int | 7 | 备份保留天数 |
| `backup.log_file` | string | ./backups/backup.log | 备份日志路径 |
| `batch_run.server_list` | string | ./servers.txt | 服务器列表文件 |
| `batch_run.ssh_port` | int | 22 | SSH 默认端口 |
| `batch_run.ssh_user` | string | root | SSH 默认用户 |
| `batch_run.timeout` | int | 30 | 命令执行超时 (秒) |

---

## Windows 环境完整部署步骤

### 1. 安装 Python 3

从 [python.org](https://www.python.org/downloads/) 下载并安装 Python 3.6+，安装时勾选 **"Add Python to PATH"**。

验证安装：
```cmd
python --version
```

### 2. 获取项目

```cmd
cd D:\MyClaudeProject\ops-toolbox
```

### 3. （可选）安装 PyYAML

```cmd
pip install pyyaml
```

不安装也能正常运行，所有脚本都内置了简易 YAML 解析器作为降级方案。

### 4. 运行脚本

```cmd
# 健康检查（会自动检测Windows并使用wmic获取指标）
python check_health.py

# 日志分析（使用内置样例日志）
python log_analyzer.py

# 备份（使用Python版）
python backup.py -s sample_logs -d ./backups

# 批量执行（查看服务器列表）
python batch_run.py --list
```

### 5. Windows 特有说明

- **健康检查**: 自动使用 `wmic` 命令获取 CPU、内存、磁盘指标，功能与 Linux 版基本一致
- **负载数据**: Windows 没有 `/proc/loadavg`，使用 CPU 使用率近似计算
- **端口检测**: 与 Linux 完全一致，基于 TCP socket 连接测试
- **控制台编码**: 脚本自动将 stdout 编码设置为 UTF-8，避免中文和特殊字符显示异常
- **备份**: 推荐使用 `backup.py`（Python 内置 tarfile 模块），无需安装额外工具
- **批量执行**: 需要安装 OpenSSH 客户端（Windows 10 1809+ 在"可选功能"中添加）

### 6. 配置 Windows 防火墙（端口检测）

如果端口检测显示全部"不可达"，可能是 Windows 防火墙阻止了 TCP 连接。可以临时关闭防火墙测试，或添加允许规则。

---

## 项目亮点总结

### 1. 纯内置库实现，零部署成本
整个项目只依赖 Python 3 和 Bash，不安装 PyYAML 也能运行。拿到任何一台新服务器都能直接使用，不需要先解决依赖问题。

### 2. 平台兼容性设计
健康检查脚本对 Linux 和 Windows 双平台做了兼容处理。Linux 读取 `/proc` 文件系统获取精确系统指标；Windows 自动降级使用 `wmic` 命令，并通过解析 wmic 表头自动匹配列位置，避免列顺序依赖的 bug。

### 3. 三级告警体系
健康检查采用"正常→告警→严重"三级阈值体系，配合 ANSI 颜色输出（绿/黄/红），使运维人员能一眼识别问题。阈值通过配置文件统一管理。

### 4. 并行执行与线程安全
批量执行脚本使用 `ThreadPoolExecutor` 实现并行 SSH 执行，同时通过 `threading.Lock` 保证输出不交错。支持通配符过滤主机名。

### 5. 日志分析的异常检测
不仅做了常规的 Top N 统计，还加入异常模式检测：404占比过高（扫描探测）、5xx占比过高（服务异常）、单IP高频访问（CC攻击）。

### 6. 备份脚本双版本设计
提供 Bash 和 Python 两个版本，功能完全等价。Python 版使用内置 `tarfile` 模块，Windows 下无需安装任何额外工具即可运行。

### 7. 配置与代码分离
所有可变参数通过 `config.yaml` 管理，代码中不留硬编码。

---

## 面试官可能问的5个问题及答案

### Q1: 你的健康检查脚本中CPU使用率是怎么计算的？为什么这样算？

**答:** 采用两次采样取差值的方法。先读取 `/proc/stat` 第一行的 total 和 idle 值，sleep 0.5秒后再次读取，用 `(1 - idle_diff / total_diff) * 100` 得到瞬时CPU使用率。好处是避免单次读取带来的瞬时抖动，比直接读 `/proc/loadavg` 更能反映CPU的真实繁忙程度。

在 Windows 环境下降级使用 `wmic cpu get loadpercentage` 获取，并通过解析 wmic 表头自动匹配列位置，避免了因 wmic 按字母序排列列而导致的数据错位 bug。

### Q2: 你的批量执行脚本要管理 500 台服务器，怎么优化？

**答:**
1. **连接池复用**: 改用 Paramiko 或 SSH connection pooling 复用连接
2. **分批执行**: 按网络拓扑分组，避免同时500个SSH连接打满本地端口
3. **异步IO**: 将 `subprocess.run` 改为 `asyncio.subprocess`，单机支撑更高并发
4. **结果聚合**: 先写入本地缓存，最后统一汇总输出
5. 更高要求可考虑 Ansible 或 SaltStack

### Q3: 备份脚本中 `set -euo pipefail` 是什么意思？

**答:** Bash 严格模式组合：
- `set -e`: 任何命令返回非0时立即退出
- `set -u`: 引用未定义变量时报错退出
- `set -o pipefail`: 管道中任一命令失败都视为整个管道失败

例如 `tar | wc -l` 即使 tar 失败，没有 pipefail 也会返回 0（成功），导致误判备份成功。

### Q4: 日志分析脚本如何处理大文件（比如10GB的访问日志）？

**答:** 逐行读取 `for line in f`，内存使用量固定不变。IP地址和状态码的基数有限，Counter 只在内存中存储聚合后的统计数据，实际占用在几十MB级别。如果需要更快的分析速度，可以分块多进程处理或使用流式管道。

### Q5: 如果让你把这个项目部署到生产环境，还需要考虑什么？

**答:**
1. **监控对接**: 健康检查结果对接 Prometheus + Grafana，增加 `--output json`
2. **告警通知**: 异常时触发 webhook 通知（企业微信/钉钉/PagerDuty）
3. **权限最小化**: 支持配置不同服务器不同用户，建议 sudo 特定命令
4. **安全加固**: 去掉 `StrictHostKeyChecking=no`，启用 known_hosts 验证
5. **定时调度**: 配置 crontab / Task Scheduler 定时执行
6. **审计日志**: 批量执行记录操作审计日志
