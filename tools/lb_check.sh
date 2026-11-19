#!/usr/bin/env bash
# Проверка балансировки: пакеты событий отправляются через балансировщик,
# подсчитывается, какой экземпляр обработал каждый пакет.
# Использование: tools/lb_check.sh <журнал> <число пакетов> [адрес]
set -euo pipefail
journal=$1; batches=$2; url=${3:-http://127.0.0.1:8080}
size=20
ok=0; fail=0; declare -A by_node
for ((i = 0; i < batches; i++)); do
    body=$(sed -n "$((i * size + 1)),$(((i + 1) * size))p" "$journal" \
           | jq -s -c .)
    code=$(curl -s -o /tmp/lb_resp.json -w '%{http_code}' \
           -H 'Content-Type: application/json' -d "$body" "$url/events")
    if [[ $code == 202 ]]; then
        ok=$((ok + 1))
        node=$(jq -r .node /tmp/lb_resp.json)
        by_node[$node]=$(( ${by_node[$node]:-0} + 1 ))
    else
        fail=$((fail + 1))
    fi
done
echo "пакетов: $batches, успешно: $ok, ошибок: $fail"
for n in "${!by_node[@]}"; do echo "  $n: ${by_node[$n]}"; done | sort
