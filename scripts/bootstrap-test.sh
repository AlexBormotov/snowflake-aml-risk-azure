#!/usr/bin/env bash
# WU-10 live check (make bootstrap-test, after make bootstrap): the auto-destroy workflow deletes a group tagged
# managed_by = aml-session with a past expires_at within 15 minutes, leaves a group with a past expires_at but no
# managed_by tag alone (negative control), and the monthly budget is $12.
set -euo pipefail

tf_output() { terraform -chdir=infra/bootstrap output -raw "$1"; }
fail() { echo "FAIL: $*" >&2; exit 1; }

location=$(tf_output location)
budget=$(tf_output budget_name)
expired=$(date -u -d '-1 hour' +%Y-%m-%dT%H:%M:%SZ)
run_id=$(date -u +%Y%m%d%H%M%S)
doomed="aml-bootstrap-test-doomed-$run_id"
spared="aml-bootstrap-test-spared-$run_id"

# Neither group may outlive the check, whatever its outcome.
cleanup() {
  for group in "$doomed" "$spared"; do
    az group delete --name "$group" --yes --no-wait >/dev/null 2>&1 || true
  done
}
trap cleanup EXIT

az group create --name "$doomed" --location "$location" --tags managed_by=aml-session expires_at="$expired" >/dev/null
az group create --name "$spared" --location "$location" --tags expires_at="$expired" >/dev/null
echo "created $doomed and $spared with expires_at=$expired"

deadline=$((SECONDS + 15 * 60))
until [ "$(az group exists --name "$doomed")" = false ]; do
  ((SECONDS < deadline)) || fail "$doomed still exists after 15 minutes"
  sleep 30
done
echo "deleted by the workflow after $((SECONDS / 60)) min"

[ "$(az group exists --name "$spared")" = true ] || fail "$spared has no managed_by tag but was deleted"

amount=$(az consumption budget show --budget-name "$budget" --query amount --output tsv)
[ "${amount%%.*}" = 12 ] || fail "budget $budget is $amount, expected 12"
echo "ok: budget $budget is \$$amount"
