# 快速开始指南

5 分钟内上手运维自动化工具箱。

## 1. 环境检查

```bash
python --version    # 需要 Python 3.6+
```

## 2. 首次运行（无需任何配置）

```bash
cd ops-toolbox

# 服务器健康检查（查看本机状态）
python check_health.py

# 日志分析（使用内置样例日志）
python log_analyzer.py

# 查看可管理的服务器列表
python batch_run.py --list
```

三条命令即可看到完整的运行效果。

## 3. 各脚本一分钟上手

### 健康检查 — 3 秒了解服务器状态

```bash
python check_health.py                    # 检查本机
python check_health.py --ports 80,443     # 只检查指定端口
```

看懂输出：绿色 = 正常，黄色 = 需要关注，红色 = 严重问题。

### 日志分析 — 快速定位问题

```bash
python log_analyzer.py                          # 分析样例日志
python log_analyzer.py --file /var/log/nginx/access.log  # 分析你的日志
```

重点关注底部的"异常检测"部分 — 404 过多 = 扫描，5xx 过多 = 服务挂了。

### 备份 — 一键安全

```bash
# Linux / macOS
./backup.sh -s /var/log -s /etc/nginx -d ./backups

# Windows / 无 Bash 环境
python backup.py -s C:\MyApp\logs -d D:\backups

# 不确定？先模拟运行看看
python backup.py --dry-run
```

### 批量执行 — 一台操作所有服务器

```bash
# 先看看有哪些服务器
python batch_run.py --list

# 批量查看磁盘空间
python batch_run.py "df -h"

# 只操作 web 服务器
python batch_run.py "systemctl restart nginx" --hosts "web-*"
```

## 4. 下一步：自定义配置

编辑 `config.yaml` 调整阈值：

```yaml
health_check:
  cpu:
    warning: 80    # 改为 80% 才报警
```

编辑 `servers.txt` 添加你的服务器：

```
my-web-01    10.0.0.5    22    root
my-db-01     10.0.0.6    22    root
```

## 5. 常见问题

**Q: 没有安装 PyYAML 能用吗？**
A: 能。所有脚本内置简易 YAML 解析器，自动降级。

**Q: Windows 下 backup.sh 怎么运行？**
A: 直接用 `python backup.py`，功能完全一样。

**Q: 健康检查内存/磁盘显示负数？**
A: 已修复（v1.1）。如果还遇到，请升级到最新版。

**Q: 批量执行需要什么条件？**
A: 本机和目标服务器都要有 SSH。Windows 需要安装 OpenSSH 客户端。

---

详细文档见 [README.md](README.md)。
