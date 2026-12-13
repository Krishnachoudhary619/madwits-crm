FROM postgres:16-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip ca-certificates tzdata \
    && pip3 install --break-system-packages --no-cache-dir boto3 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY run_backup.py scheduler.py ./
ENV PYTHONUNBUFFERED=1 \
    TZ=Asia/Kolkata
HEALTHCHECK --interval=30s --timeout=5s --retries=5 --start-period=20s \
    CMD python3 -c "import os,sys; sys.exit(0 if os.path.exists('/proc/1') else 1)"
CMD ["python3", "/app/scheduler.py"]
