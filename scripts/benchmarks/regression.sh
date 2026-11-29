#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.."
out=$(realpath -m -- "${1:?Diretório de evidências novo}")
fixture=$(realpath -- "${2:?Public de uma fixture sintética}")
mkdir "$out"
failed=0
record() {
    name=$1
    shift
    if "$@" > "$out/$name.txt" 2>&1; then
        printf '%s PASSOU\n' "$name" | tee -a "$out/status.txt"
    else
        printf '%s FALHOU\n' "$name" | tee -a "$out/status.txt"
        failed=1
    fi
}
trap 'docker ps --format "{{.Names}} {{.Status}}" > "$out/final-ativos.txt"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
docker ps --format '{{.Names}} {{.Status}}' > "$out/initial-ativos.txt"
record F01_01_1 timeout -k 5s 60s env PYTHONPATH="$PWD/media-manager" python3 -m unittest discover -s tests -p test_recovery.py
record F04_2 timeout -k 5s 90s env PYTHONPATH="$PWD/media-manager:$PWD/tests" python3 -m unittest     test_abr.AdaptiveRecoveryTests.test_profile_capping_and_all_segment_options     test_abr.AdaptiveRecoveryTests.test_incomplete_layout_never_public     test_abr.AdaptiveRecoveryTests.test_rename_and_sql_discontinuities_then_idempotent_recovery     test_abr.AdaptiveRecoveryTests.test_changed_or_missing_child_quarantines_complete_tree
# Renderiza Compose a partir do exemplo benigno, com endereços de publicação em loopback.
record F02_compose timeout -k 4s 20s docker compose --env-file .env.example -p minicdn-regression-047 config --quiet
record F03_TLS_edge timeout -k 20s 245s bash tests/run-phase04-6-1-edge.sh "$fixture" "$out/https"
if [[ -s "$out/https/requests.json" ]]; then
    record F03_TLS_join python3 tests/edge_performance_summary.py "$out/https"
fi
if [[ -n "${EXPERIMENT_NODE:-}" ]]; then
    script="$PWD/tests/portal-unit.mjs"
    if [[ "$EXPERIMENT_NODE" == *.exe ]]; then script=$(wslpath -w "$script"); fi
    record F04_portal timeout -k 5s 30s "$EXPERIMENT_NODE" "$script"
fi
exit "$failed"
