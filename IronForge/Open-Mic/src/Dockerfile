FROM mcr.microsoft.com/playwright/python:v1.61.0-noble
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp/open-mic-home
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt \
    && mkdir -p /data /tmp/open-mic-home \
    && chown -R 10001:10001 /data /tmp/open-mic-home
COPY app.py /app/app.py
ENV DATABASE=/data/voicemails.sqlite3
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"
CMD ["python", "/app/app.py"]
