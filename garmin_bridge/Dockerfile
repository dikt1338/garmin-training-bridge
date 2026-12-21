ARG BUILD_FROM=python:3.13-slim-bookworm
FROM ${BUILD_FROM}
LABEL io.hass.name="Garmin Training Bridge" io.hass.description="Garmin workout import and training export" io.hass.version="0.4.1" io.hass.type="addon" io.hass.arch="amd64|aarch64"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN groupadd -g 10001 bridge && useradd -u 10001 -g 10001 -d /data -s /usr/sbin/nologin bridge
COPY app.py bridge.py calendar_bridge.py ui.py release4.py security.py bootstrap.py bridge.js ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Europe/Berlin
EXPOSE 8099
ENTRYPOINT ["python", "/app/bootstrap.py"]
CMD ["python", "/app/app.py"]
