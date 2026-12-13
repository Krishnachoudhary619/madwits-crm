FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/nginx.conf
COPY http.conf https.conf /etc/nginx/templates/
COPY docker-entrypoint.sh /docker-entrypoint-crm.sh
RUN chmod +x /docker-entrypoint-crm.sh \
    && apk add --no-cache wget
EXPOSE 80 443
HEALTHCHECK --interval=15s --timeout=5s --retries=10 --start-period=10s \
    CMD wget -qO- http://127.0.0.1/nginx-health || exit 1
ENTRYPOINT ["/docker-entrypoint-crm.sh"]
