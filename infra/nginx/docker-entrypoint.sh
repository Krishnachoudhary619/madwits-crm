#!/bin/sh
set -eu

mkdir -p /etc/nginx/conf.d
rm -f /etc/nginx/conf.d/default.conf

if [ -f /etc/nginx/certs/fullchain.pem ] && [ -f /etc/nginx/certs/privkey.pem ]; then
  cp /etc/nginx/templates/https.conf /etc/nginx/conf.d/crm.conf
else
  cp /etc/nginx/templates/http.conf /etc/nginx/conf.d/crm.conf
fi

exec nginx -g "daemon off;"
