#!/usr/bin/env bash
set -euo pipefail
site=${1:?Pass the Frappe site name}
cd /home/frappe/frappe-bench
app=apps/frappe_whatsapp
revision=08bc1f6af2e36022d7a5f77641c8ba2ef8c16aaa
if [ ! -d "$app" ]; then
  git clone --no-checkout https://github.com/shridarpatil/frappe_whatsapp.git "$app"
  git -C "$app" checkout --detach "$revision"
fi
if [ "$(git -C "$app" rev-parse HEAD)" != "$revision" ]; then
  echo "Existing frappe_whatsapp checkout differs from the pinned revision $revision." >&2
  exit 1
fi
./env/bin/pip install --quiet -e "$app"
grep -qxF frappe_whatsapp sites/apps.txt || printf '%s\n' frappe_whatsapp >> sites/apps.txt
ln -sfn ../../apps/frappe_whatsapp/frappe_whatsapp/public sites/assets/frappe_whatsapp
bench --site "$site" install-app frappe_whatsapp
