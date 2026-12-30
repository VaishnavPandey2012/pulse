FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PULSE_V2_HOME=/data PULSE_V2_CONTAINER=yes
COPY requirements-v2.txt ./
RUN python -m pip install --no-cache-dir -r requirements-v2.txt && mkdir /data && chown 10001:10001 /data
COPY monitor ./monitor
COPY pulse ./pulse
COPY manage.py LICENSE NOTICE ./
USER 10001:10001
EXPOSE 8790
ENTRYPOINT ["python", "-m", "monitor"]
CMD ["web"]
