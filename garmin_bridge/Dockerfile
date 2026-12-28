FROM python:3.15-slim-bookworm@sha256:d774b04182cb28e408cc2857045ca7de23fcd4e813e901ea7c7038c0f43c8017
LABEL io.hass.name="Garmin Training Bridge" io.hass.description="Garmin workout import and training export" io.hass.version="0.4.1" io.hass.type="addon" io.hass.arch="amd64|aarch64"
WORKDIR /app
COPY requirements.lock.txt .
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.lock.txt \
    && python -m pip check \
    && python -m pip uninstall -y setuptools wheel pip \
    && rm -rf /usr/local/lib/python3.13/ensurepip
RUN groupadd -g 10001 bridge && useradd -u 10001 -g 10001 -d /data -s /usr/sbin/nologin bridge
COPY app.py bridge.py calendar_bridge.py ui.py release4.py security.py bootstrap.py bridge.js ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Europe/Berlin
EXPOSE 8099
ENTRYPOINT ["python", "/app/bootstrap.py"]
CMD ["python", "/app/app.py"]
