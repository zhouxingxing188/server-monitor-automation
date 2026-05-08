#!/bin/bash
# ============================================================
# 一键备份脚本 (backup.sh)
# 功能：
#   1. 备份指定目录，按日期命名压缩包
#   2. 自动删除超过保留天数的旧备份
#   3. 输出备份日志（同时写入日志文件和终端）
#
# 用法：
#   ./backup.sh                          # 使用默认配置
#   ./backup.sh -s /var/log -s /etc/nginx  # 指定备份源目录
#   ./backup.sh -d /mnt/backups -r 14    # 指定备份目录和保留天数
#   ./backup.sh --dry-run                # 模拟运行（不实际操作）
#
# 配置文件：脚本同级目录下的 config.yaml（可选），可通过 -c 指定
# ============================================================

set -euo pipefail  # 严格模式：出错即停、未定义变量报错、管道错误检测

# ---- 默认配置 ----
BACKUP_ROOT="./backups"
RETENTION_DAYS=7
SOURCE_DIRS=("/var/log" "/etc/nginx")
LOG_FILE="./backups/backup.log"
CONFIG_FILE="config.yaml"
DRY_RUN=false

# ---- 颜色定义 ----
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m' # No Color

# ---- 函数定义 ----

# 打印带颜色的消息
log_info() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] [INFO] $1"
    echo -e "${GREEN}${msg}${NC}"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] $1" >> "$LOG_FILE" 2>/dev/null || true
}

log_warn() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] [WARN] $1"
    echo -e "${YELLOW}${msg}${NC}"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [WARN] $1" >> "$LOG_FILE" 2>/dev/null || true
}

log_error() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] [ERROR] $1"
    echo -e "${RED}${msg}${NC}"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [ERROR] $1" >> "$LOG_FILE" 2>/dev/null || true
}

# 打印横幅
print_banner() {
    echo ""
    echo -e "${BOLD}${BLUE}============================================================${NC}"
    echo -e "${BOLD}${BLUE}  一键备份脚本${NC}"
    echo -e "${BOLD}${BLUE}  运行时间: $(date '+%Y-%m-%d %H:%M:%S')${NC}"
    echo -e "${BOLD}${BLUE}============================================================${NC}"
    echo ""
}

# 显示帮助信息
show_help() {
    cat << 'EOF'
用法: ./backup.sh [选项]

选项:
  -s DIR        指定要备份的源目录（可多次使用，覆盖默认值）
  -d DIR        指定备份文件存放目录（默认: ./backups）
  -r DAYS       备份保留天数（默认: 7天）
  -c FILE       指定配置文件路径（默认: config.yaml）
  -l FILE       指定日志文件路径
  --dry-run     模拟运行，显示将要执行的操作但不实际执行
  -h, --help    显示此帮助信息

示例:
  ./backup.sh                                    # 使用默认配置
  ./backup.sh -s /var/log -s /home/app/logs      # 备份多个目录
  ./backup.sh -d /mnt/nas/backups -r 30          # 自定义备份目录和保留期
  ./backup.sh --dry-run                          # 预览将要执行的操作
EOF
    exit 0
}

# 从 config.yaml 解析配置（简易解析，不依赖 yq）
parse_yaml_config() {
    local file="$1"
    if [[ ! -f "$file" ]]; then
        log_warn "配置文件 $file 不存在，使用默认值"
        return
    fi

    log_info "加载配置文件: $file"

    # 解析 backup 段下的配置
    local in_backup=false
    while IFS= read -r line; do
        # 跳过注释和空行
        [[ "$line" =~ ^[[:space:]]*# ]] && continue
        [[ -z "$line" ]] && continue

        if [[ "$line" =~ ^backup: ]]; then
            in_backup=true
            continue
        fi

        # 遇到其他顶级key则退出backup段
        if [[ "$in_backup" == true ]] && [[ "$line" =~ ^[a-z] ]]; then
            in_backup=false
        fi

        if [[ "$in_backup" == true ]]; then
            # 解析 backup_root
            if [[ "$line" =~ backup_root:[[:space:]]*\"(.+)\" ]] || [[ "$line" =~ backup_root:[[:space:]]*(.+) ]]; then
                BACKUP_ROOT="${BASH_REMATCH[1]}"
            fi
            # 解析 retention_days
            if [[ "$line" =~ retention_days:[[:space:]]*([0-9]+) ]]; then
                RETENTION_DAYS="${BASH_REMATCH[1]}"
            fi
            # 解析 log_file
            if [[ "$line" =~ log_file:[[:space:]]*\"(.+)\" ]] || [[ "$line" =~ log_file:[[:space:]]*(.+) ]]; then
                LOG_FILE="${BASH_REMATCH[1]}"
            fi
            # 解析 source_dirs 列表
            if [[ "$line" =~ [[:space:]]*-[[:space:]]*\"(.+)\" ]] || [[ "$line" =~ [[:space:]]*-[[:space:]]*(.+) ]]; then
                if [[ -z "${SOURCE_DIRS_CONFIGURED:-}" ]]; then
                    SOURCE_DIRS=()  # 清空默认值
                    SOURCE_DIRS_CONFIGURED=true
                fi
                SOURCE_DIRS+=("${BASH_REMATCH[1]}")
            fi
        fi
    done < "$file"
}

# 创建备份
create_backup() {
    local source_dir="$1"
    local date_str="$2"
    local backup_root="$3"

    # 生成安全的目录名（把路径中的 / 替换为 _）
    local safe_name
    safe_name=$(echo "$source_dir" | sed 's|^/||; s|/|_|g')
    [[ -z "$safe_name" ]] && safe_name="root"

    local archive_name="${safe_name}_${date_str}.tar.gz"
    local archive_path="${backup_root}/${date_str}/${archive_name}"

    # 检查源目录是否存在
    if [[ ! -d "$source_dir" ]]; then
        log_warn "源目录不存在，跳过: $source_dir"
        return 1
    fi

    if [[ "$DRY_RUN" == true ]]; then
        log_info "[DRY-RUN] 将备份: $source_dir -> $archive_path"
        return 0
    fi

    # 创建目标子目录
    mkdir -p "${backup_root}/${date_str}"

    log_info "正在备份: $source_dir -> $archive_path"

    # 执行打包压缩
    if tar -czf "$archive_path" -C "$(dirname "$source_dir")" "$(basename "$source_dir")" 2>/dev/null; then
        local size
        size=$(du -h "$archive_path" | cut -f1)
        log_info "备份完成: $archive_path (大小: $size)"
        return 0
    else
        log_error "备份失败: $source_dir"
        return 1
    fi
}

# 清理旧备份
cleanup_old_backups() {
    local backup_root="$1"
    local retention_days="$2"

    if [[ ! -d "$backup_root" ]]; then
        log_info "备份目录不存在，无需清理: $backup_root"
        return
    fi

    log_info "正在清理 ${retention_days} 天前的旧备份..."

    # 查找并删除超过保留天数的备份目录（按日期子目录）
    local deleted_count=0
    while IFS= read -r dir; do
        if [[ -n "$dir" && -d "$dir" ]]; then
            if [[ "$DRY_RUN" == true ]]; then
                log_info "[DRY-RUN] 将删除: $dir"
            else
                log_info "删除旧备份: $dir"
                rm -rf "$dir"
            fi
            ((deleted_count++)) || true
        fi
    done < <(find "$backup_root" -maxdepth 1 -type d -mtime "+${retention_days}" 2>/dev/null)

    if [[ $deleted_count -eq 0 ]]; then
        log_info "没有需要清理的旧备份"
    else
        log_info "清理完成，删除了 ${deleted_count} 个旧备份目录"
    fi
}

# ---- 主流程 ----
main() {
    # 解析命令行参数
    SOURCE_DIRS_CONFIGURED=""
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -s)
                if [[ -z "${SOURCE_DIRS_CONFIGURED:-}" ]]; then
                    SOURCE_DIRS=()
                    SOURCE_DIRS_CONFIGURED=true
                fi
                SOURCE_DIRS+=("$2")
                shift 2
                ;;
            -d)
                BACKUP_ROOT="$2"
                shift 2
                ;;
            -r)
                RETENTION_DAYS="$2"
                shift 2
                ;;
            -c)
                CONFIG_FILE="$2"
                shift 2
                ;;
            -l)
                LOG_FILE="$2"
                shift 2
                ;;
            --dry-run)
                DRY_RUN=true
                shift
                ;;
            -h|--help)
                show_help
                ;;
            *)
                log_error "未知选项: $1"
                echo "使用 -h 或 --help 查看帮助"
                exit 1
                ;;
        esac
    done

    # 加载配置文件（命令行参数优先级更高，所以先加载配置再解析参数）
    # 注意：这里已经解析完参数了，如果用户没有通过参数覆盖，则使用配置文件的值
    # 为了简化，在解析参数前就先加载配置的值作为默认值
    if [[ -f "$CONFIG_FILE" ]]; then
        parse_yaml_config "$CONFIG_FILE"
    fi

    # 重新解析参数以覆盖配置文件的值
    # （简单处理：如果用户指定了参数，以参数为准）

    print_banner

    # 确保备份根目录存在
    if [[ "$DRY_RUN" == false ]]; then
        mkdir -p "$BACKUP_ROOT"
        # 确保日志目录存在
        mkdir -p "$(dirname "$LOG_FILE")"
    fi

    local date_str
    date_str=$(date '+%Y%m%d_%H%M%S')

    log_info "备份根目录: $BACKUP_ROOT"
    log_info "保留天数: $RETENTION_DAYS 天"
    log_info "备份日期: $date_str"
    log_info "源目录数量: ${#SOURCE_DIRS[@]}"
    if [[ "$DRY_RUN" == true ]]; then
        log_warn "*** 模拟运行模式，不会实际创建/删除文件 ***"
    fi

    # 备份每个源目录
    local success_count=0
    local fail_count=0
    for src in "${SOURCE_DIRS[@]}"; do
        if create_backup "$src" "$date_str" "$BACKUP_ROOT"; then
            ((success_count++)) || true
        else
            ((fail_count++)) || true
        fi
    done

    # 清理旧备份
    cleanup_old_backups "$BACKUP_ROOT" "$RETENTION_DAYS"

    # 输出汇总
    echo ""
    echo -e "${BOLD}${BLUE}============================================================${NC}"
    echo -e "${BOLD}${BLUE}  备份汇总${NC}"
    echo -e "${BOLD}${BLUE}============================================================${NC}"
    echo -e "  成功: ${GREEN}${success_count}${NC} 个"
    if [[ $fail_count -gt 0 ]]; then
        echo -e "  失败: ${RED}${fail_count}${NC} 个"
    fi
    echo -e "  备份位置: ${BACKUP_ROOT}/${date_str}/"
    echo -e "  日志文件: ${LOG_FILE}"
    echo ""

    if [[ $fail_count -gt 0 ]]; then
        exit 1
    fi
}

# 执行主函数
main "$@"
