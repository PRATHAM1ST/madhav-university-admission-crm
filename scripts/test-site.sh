#!/usr/bin/env bash
set -euo pipefail
cd /home/frappe/frappe-bench
if [ ! -f sites/test-admissions.localhost/site_config.json ]; then
  bench new-site test-admissions.localhost --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$ADMIN_PASSWORD" --mariadb-user-host-login-scope='%' --no-mariadb-socket
  bench --site test-admissions.localhost install-app crm
  bench --site test-admissions.localhost install-app university_communications
fi
bench --site test-admissions.localhost set-config allow_tests 1
bench --site test-admissions.localhost set-config mute_emails 1
bench --site test-admissions.localhost set-config uc_demo_enabled 1 --parse
bench --site test-admissions.localhost disable-scheduler
bench --site test-admissions.localhost migrate
test_output=$(mktemp)
trap 'rm -f -- "$test_output"' EXIT
bench --site test-admissions.localhost run-tests --app university_communications --skip-test-records 2>&1 | tee "$test_output"
# Pinned Bench can exit zero after unittest reports a failure.
grep -Eq '^Ran [1-9][0-9]* tests?' "$test_output"
grep -Eq '^OK( \(.*\))?$' "$test_output"
if grep -Eq '^FAILED([[:space:]]|$)' "$test_output"; then exit 1; fi
