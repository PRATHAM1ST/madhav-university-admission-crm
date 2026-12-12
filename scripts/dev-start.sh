#!/usr/bin/env bash
set -euo pipefail
cd /home/frappe/frappe-bench
git config --global --add safe.directory /workspace
export PATH="/home/frappe/.nvm/versions/node/v22.23.4/bin:$PATH"
if [ ! -f /workspace/university_communications/public/admissions/manifest.json ]; then
  frontend_dir=$(mktemp -d)
  cp -r /workspace/frontend/src /workspace/frontend/package*.json /workspace/frontend/*.config.js "$frontend_dir/"
  npm --prefix "$frontend_dir" ci --no-audit --no-fund
  UC_FRONTEND_OUT=/workspace/university_communications/public/admissions npm --prefix "$frontend_dir" run build
fi
printf '%s\n' frappe > sites/apps.txt
if [ ! -f apps/crm/crm/__init__.py ]; then
  bench get-app --branch v1.92.0 https://github.com/frappe/crm.git
fi
./env/bin/pip install --quiet --no-deps -e /workspace
if [ ! -e apps/university_communications ]; then ln -s /workspace apps/university_communications; fi
printf '%s\n' frappe crm university_communications > sites/apps.txt
if [ -f apps/frappe_whatsapp/frappe_whatsapp/__init__.py ]; then
  printf '%s\n' frappe_whatsapp >> sites/apps.txt
fi
bench set-config -g db_host db
bench set-config -g redis_cache redis://redis:6379/0
bench set-config -g redis_queue redis://redis:6379/1
bench set-config -g redis_socketio redis://redis:6379/2
bench set-config -g socketio_port 9000
bench set-config -g webserver_host http://127.0.0.1
bench set-config -g webserver_port 8000
bench set-config -g developer_mode 1
bench set-config -g default_site admissions.localhost
if [ ! -f sites/admissions.localhost/site_config.json ]; then
  bench new-site admissions.localhost --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$ADMIN_PASSWORD" --mariadb-user-host-login-scope='%' --no-mariadb-socket
fi
bench --site admissions.localhost install-app crm
bench --site admissions.localhost install-app university_communications
bench --site admissions.localhost set-config mute_emails 1
bench --site admissions.localhost set-config uc_demo_enabled 1
if [ "${UC_INSTALL_FRAPPE_WHATSAPP:-0}" = 1 ]; then
  bash /workspace/scripts/install-frappe-whatsapp.sh admissions.localhost
fi
bench --site admissions.localhost set-config uc_realtime_port "${UC_REALTIME_PORT:-9000}" --parse
bench --site admissions.localhost set-config allow_tests 1
bench --site admissions.localhost migrate
bench --site admissions.localhost execute university_communications.seed.seed_demo
bench use admissions.localhost
mkdir -p sites/assets
ln -sfn /workspace/university_communications/public sites/assets/university_communications
bench --site admissions.localhost enable-scheduler
bench worker --queue short,default > logs/uc-worker.log 2>&1 &
worker_pid=$!
bench schedule > logs/uc-scheduler.log 2>&1 &
scheduler_pid=$!
node apps/frappe/socketio.js > logs/uc-realtime.log 2>&1 &
realtime_pid=$!
trap 'kill "$worker_pid" "$scheduler_pid" "$realtime_pid" 2>/dev/null || true' EXIT
bench serve --port 8000 --noreload
