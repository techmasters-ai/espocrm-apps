#!/usr/bin/env bash
# ============================================================
# EspoCRM Docker — Project management CLI
# ============================================================
# Usage:
#   ./manage.sh --start          Build and start all services
#   ./manage.sh --stop           Stop all services
#   ./manage.sh --restart        Restart without rebuild
#   ./manage.sh --rebuild        Rebuild images and restart
#   ./manage.sh --status         Show status and health checks
#   ./manage.sh --logs [service] Stream logs (espocrm, db, watcher, processor, responder, redis)
#   ./manage.sh --blow-away      Destroy everything (containers, volumes, data)
#   ./manage.sh --db-shell       Open MariaDB shell
#   ./manage.sh --db-backup      Backup database to file
#   ./manage.sh --db-restore F   Restore database from backup file
#   ./manage.sh --shell          Open bash shell in EspoCRM container
#   ./manage.sh --clear-cache    Clear EspoCRM cache
#   ./manage.sh --fix-perms      Fix file permissions in EspoCRM container
# ============================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="${SCRIPT_DIR}"
COMPOSE_FILE="${ROOT_DIR}/docker-compose.yml"
EMAIL_LLM_DIR="${ROOT_DIR}/email_llm_service"
EMAIL_LLM_COMPOSE="${EMAIL_LLM_DIR}/docker-compose.yml"

HEALTH_TIMEOUT=120
HEALTH_INTERVAL=3

ESPOCRM_PORT=8081
DB_PORT=3307
DB_NAME=espocrm
DB_USER=espocrm
DB_PASS=espocrm

# ---------------------------------------------------------------------------
# Colors / output helpers
# ---------------------------------------------------------------------------
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

info()    { echo -e "${GREEN}[INFO]${NC} $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC} $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*" >&2; exit 1; }
header()  { echo -e "\n${CYAN}${BOLD}=== $* ===${NC}"; }
divider() { echo -e "\n${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}\n"; }

# ---------------------------------------------------------------------------
# Prerequisites
# ---------------------------------------------------------------------------
require_cmd() {
  command -v "$1" &>/dev/null || error "'$1' is required but not found in PATH."
}

check_prerequisites() {
  require_cmd docker
  require_cmd curl

  if docker compose version &>/dev/null; then
    COMPOSE="docker compose"
  elif command -v docker-compose &>/dev/null; then
    COMPOSE="docker-compose"
  else
    error "Neither 'docker compose' (plugin) nor 'docker-compose' found."
  fi
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
dc() {
  ${COMPOSE} -f "${COMPOSE_FILE}" "$@"
}

dc_email() {
  ${COMPOSE} -f "${EMAIL_LLM_COMPOSE}" --project-directory "${EMAIL_LLM_DIR}" "$@"
}

wait_for_healthy() {
  local url="$1"
  local label="${2:-service}"
  local timeout="${3:-${HEALTH_TIMEOUT}}"
  local elapsed=0

  echo -n "Waiting for ${label}"
  while [[ ${elapsed} -lt ${timeout} ]]; do
    if curl -sf --max-time 5 "${url}" &>/dev/null; then
      echo -e " ${GREEN}ready${NC}"
      return 0
    fi
    echo -n "."
    sleep "${HEALTH_INTERVAL}"
    elapsed=$((elapsed + HEALTH_INTERVAL))
  done
  echo
  error "Timed out after ${timeout}s waiting for ${label}."
}

wait_for_db() {
  local timeout="${1:-${HEALTH_TIMEOUT}}"
  local elapsed=0

  echo -n "Waiting for MariaDB"
  while [[ ${elapsed} -lt ${timeout} ]]; do
    if dc exec -T db healthcheck.sh --connect --innodb_initialized &>/dev/null; then
      echo -e " ${GREEN}ready${NC}"
      return 0
    fi
    echo -n "."
    sleep "${HEALTH_INTERVAL}"
    elapsed=$((elapsed + HEALTH_INTERVAL))
  done
  echo
  error "Timed out after ${timeout}s waiting for MariaDB."
}

# ---------------------------------------------------------------------------
# Service lifecycle commands
# ---------------------------------------------------------------------------
cmd_start() {
  header "Starting EspoCRM stack"
  info "Building and starting all services..."

  dc build
  dc up -d

  divider
  wait_for_db "${HEALTH_TIMEOUT}"
  wait_for_healthy "http://localhost:${ESPOCRM_PORT}" "EspoCRM" "${HEALTH_TIMEOUT}"

  header "Starting Email LLM Service"
  dc_email build
  dc_email up -d

  divider
  info "All services started."
  info "  EspoCRM:          http://localhost:${ESPOCRM_PORT}"
  info "  MariaDB:          localhost:${DB_PORT}"
  info "  Email LLM Service: watcher, processor, responder, redis"
}

cmd_stop() {
  header "Stopping EspoCRM stack"
  dc down --remove-orphans

  header "Stopping Email LLM Service"
  dc_email down --remove-orphans

  info "All services stopped."
}

cmd_restart() {
  header "Restarting EspoCRM stack (no rebuild)"
  dc restart

  divider
  wait_for_db "${HEALTH_TIMEOUT}"
  wait_for_healthy "http://localhost:${ESPOCRM_PORT}" "EspoCRM" "${HEALTH_TIMEOUT}"

  header "Restarting Email LLM Service"
  dc_email restart

  info "All services restarted."
}

cmd_rebuild() {
  header "Rebuilding EspoCRM stack"
  info "Rebuilding images and restarting..."

  dc build --no-cache
  dc up -d --force-recreate

  divider
  wait_for_db "${HEALTH_TIMEOUT}"
  wait_for_healthy "http://localhost:${ESPOCRM_PORT}" "EspoCRM" "${HEALTH_TIMEOUT}"

  header "Rebuilding Email LLM Service"
  dc_email build --no-cache
  dc_email up -d --force-recreate

  divider
  info "All services rebuilt and started."
  info "  EspoCRM:          http://localhost:${ESPOCRM_PORT}"
  info "  MariaDB:          localhost:${DB_PORT}"
  info "  Email LLM Service: watcher, processor, responder, redis"
}

cmd_status() {
  header "Container Status"
  dc ps

  header "Health Checks"

  echo -n "  MariaDB : "
  if dc exec -T db healthcheck.sh --connect --innodb_initialized &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
  else
    echo -e "${RED}UNREACHABLE${NC}"
  fi

  echo -n "  EspoCRM : "
  if curl -sf --max-time 5 "http://localhost:${ESPOCRM_PORT}" &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
  else
    echo -e "${RED}UNREACHABLE${NC}"
  fi

  header "Email LLM Service"
  dc_email ps

  header "Volume Usage"
  docker volume ls --filter "name=espocrm-docker" --format "table {{.Name}}\t{{.Driver}}" 2>/dev/null || true
}

EMAIL_LLM_SERVICES="redis watcher processor responder"

cmd_logs() {
  local service="${1:-}"
  if [[ -n "${service}" ]]; then
    # Check if it's an email_llm_service
    if echo "${EMAIL_LLM_SERVICES}" | grep -qw "${service}"; then
      info "Streaming logs for '${service}' (email_llm_service) (Ctrl+C to stop)..."
      dc_email logs -f "${service}"
    else
      info "Streaming logs for '${service}' (Ctrl+C to stop)..."
      dc logs -f "${service}"
    fi
  else
    info "Streaming all service logs (Ctrl+C to stop)..."
    dc logs -f &
    dc_email logs -f &
    wait
  fi
}

cmd_blow_away() {
  header "DESTROY all EspoCRM services, volumes, and data"
  warn "This will delete ALL Docker volumes (espocrm_data, db_data)."
  warn "This action is IRREVERSIBLE."
  echo

  echo -n -e "${RED}Type 'yes' to confirm: ${NC}"
  read -r confirm
  if [[ "${confirm}" != "yes" ]]; then
    info "Aborted."
    return 0
  fi

  info "Stopping and removing all containers, networks, and volumes..."
  dc down -v --remove-orphans
  dc_email down -v --remove-orphans

  divider
  info "Everything destroyed. Run './manage.sh --start' to rebuild from scratch."
}

# ---------------------------------------------------------------------------
# Database commands
# ---------------------------------------------------------------------------
cmd_db_shell() {
  header "Opening MariaDB shell"
  dc exec db mysql -u"${DB_USER}" -p"${DB_PASS}" "${DB_NAME}"
}

cmd_db_backup() {
  local backup_dir="${ROOT_DIR}/backups"
  local timestamp
  timestamp="$(date +%Y%m%d_%H%M%S)"
  local backup_file="${backup_dir}/espocrm_${timestamp}.sql.gz"

  header "Backing up database"
  mkdir -p "${backup_dir}"

  info "Dumping ${DB_NAME} to ${backup_file}..."
  dc exec -T db mysqldump -u"${DB_USER}" -p"${DB_PASS}" "${DB_NAME}" | gzip > "${backup_file}"

  local size
  size="$(du -h "${backup_file}" | cut -f1)"
  info "Backup complete: ${backup_file} (${size})"
}

cmd_db_restore() {
  local backup_file="${1:-}"
  if [[ -z "${backup_file}" ]]; then
    error "Usage: ./manage.sh --db-restore <backup_file.sql.gz>"
  fi
  if [[ ! -f "${backup_file}" ]]; then
    error "Backup file not found: ${backup_file}"
  fi

  header "Restoring database from ${backup_file}"
  warn "This will OVERWRITE the current database."
  echo -n -e "${RED}Type 'yes' to confirm: ${NC}"
  read -r confirm
  if [[ "${confirm}" != "yes" ]]; then
    info "Aborted."
    return 0
  fi

  info "Restoring..."
  if [[ "${backup_file}" == *.gz ]]; then
    gunzip -c "${backup_file}" | dc exec -T db mysql -u"${DB_USER}" -p"${DB_PASS}" "${DB_NAME}"
  else
    dc exec -T db mysql -u"${DB_USER}" -p"${DB_PASS}" "${DB_NAME}" < "${backup_file}"
  fi

  info "Database restored from ${backup_file}."
}

# ---------------------------------------------------------------------------
# EspoCRM commands
# ---------------------------------------------------------------------------
cmd_shell() {
  header "Opening bash shell in EspoCRM container"
  dc exec espocrm bash
}

cmd_clear_cache() {
  header "Clearing EspoCRM cache"
  dc exec -T espocrm bash -c "rm -rf /var/www/html/data/cache/*"
  info "Cache cleared."
}

cmd_fix_perms() {
  header "Fixing file permissions"
  dc exec -T espocrm bash -c "chown -R www-data:www-data /var/www/html"
  info "Permissions fixed."
}

# ---------------------------------------------------------------------------
# Usage
# ---------------------------------------------------------------------------
usage() {
  cat <<EOF
${BOLD}EspoCRM Docker Management CLI${NC}

${CYAN}Usage:${NC}  ./manage.sh <command> [args]

${CYAN}Service Lifecycle:${NC}
  --start              Build images and start all services
  --stop               Stop all services gracefully (preserves data)
  --restart            Restart without rebuilding images
  --rebuild            Rebuild images from scratch and restart
  --status             Show service status and health checks
  --logs [service]     Stream logs (espocrm, db, watcher, processor, responder, redis)
  --blow-away          Destroy everything: containers, volumes, data (confirms first)

${CYAN}Database:${NC}
  --db-shell           Open interactive MariaDB shell
  --db-backup          Backup database to backups/ directory
  --db-restore <file>  Restore database from a backup file (.sql or .sql.gz)

${CYAN}EspoCRM:${NC}
  --shell              Open bash shell in the EspoCRM container
  --clear-cache        Clear EspoCRM application cache
  --fix-perms          Fix file ownership (www-data) in EspoCRM container

${CYAN}Examples:${NC}
  ./manage.sh --start                  # Build & start
  ./manage.sh --logs espocrm           # Follow EspoCRM logs
  ./manage.sh --db-shell               # Open MariaDB shell
  ./manage.sh --db-backup              # Backup database
  ./manage.sh --db-restore backups/espocrm_20260330.sql.gz
  ./manage.sh --blow-away              # Nuclear reset
EOF
}

# ---------------------------------------------------------------------------
# Main dispatch
# ---------------------------------------------------------------------------
main() {
  check_prerequisites

  case "${1:-}" in
    --help|-h|"")
      usage
      exit 0
      ;;
    --start)          cmd_start ;;
    --stop)           cmd_stop ;;
    --restart)        cmd_restart ;;
    --rebuild)        cmd_rebuild ;;
    --status)         cmd_status ;;
    --logs)           cmd_logs "${2:-}" ;;
    --blow-away)      cmd_blow_away ;;
    --db-shell)       cmd_db_shell ;;
    --db-backup)      cmd_db_backup ;;
    --db-restore)     cmd_db_restore "${2:-}" ;;
    --shell)          cmd_shell ;;
    --clear-cache)    cmd_clear_cache ;;
    --fix-perms)      cmd_fix_perms ;;
    *)
      error "Unknown command: ${1}\nRun './manage.sh --help' for usage."
      ;;
  esac
}

main "$@"
