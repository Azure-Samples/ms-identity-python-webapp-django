#!/usr/bin/env bash
# Run from repository root with the target Python active; pass a report directory.
set -eu
report_dir="${1:?Usage: bash ci/test-offline.sh REPORT_DIRECTORY}"
mkdir -p "$report_dir"
export DJANGO_SETTINGS_MODULE=tests.settings NO_COLOR=1 PYTHON_COLORS=0
failed=0
for suite in tests.test_views tests.test_maintenance ci.lab.test_guardrails; do
  # Keep tracebacks in the job log; archive only identifiers, outcomes and counts.
  if [[ "$suite" == ci.lab.test_guardrails ]]; then
    log=$(python -m unittest discover -s ci/lab -p test_guardrails.py -v -b 2>&1) || failed=1
  else
    log=$(python manage.py test "$suite" --verbosity 2 --buffer 2>&1) || failed=1
  fi
  printf '%s\n' "$log"
  # Windows Python's CRLF is preserved by Git Bash command substitution.
  log=${log//$'\r'/}
  grep -E '^test_[A-Za-z0-9_]+ \(.*\) \.\.\. (ok|FAIL|ERROR)$|^Ran [0-9]+ tests? in |^OK$|^FAILED \(' \
    <<< "$log" > "$report_dir/$suite.txt" || true
  grep -Eq '^Ran [1-9][0-9]* tests? in ' <<< "$log" || failed=1
  grep -qx 'OK' <<< "$log" || failed=1
done
exit "$failed"
