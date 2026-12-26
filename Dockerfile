FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY probe.py .
COPY r2log r2log
COPY web/dist web/dist

# Everything private lives in one volume: history, sign-in and settings
RUN useradd --uid 1000 --create-home r2log && install -d -o r2log -g r2log -m 700 /data
USER r2log
VOLUME /data
ENV R2LOG_HOME=/data R2LOG_BIND=0.0.0.0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8722
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8722/healthz', timeout=4)"]
ENTRYPOINT ["python", "-m", "r2log"]
