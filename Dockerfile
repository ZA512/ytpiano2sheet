FROM python:3.13-slim

ARG APP_UID=1000
ARG APP_GID=1000
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 YTPIANO2SHEET_DATA=/data

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid "$APP_GID" piano \
    && useradd --uid "$APP_UID" --gid "$APP_GID" --create-home piano \
    && install -d -o piano -g piano /data

WORKDIR /app
COPY web/requirements.txt web/requirements.txt
RUN pip install --no-cache-dir -r web/requirements.txt numpy opencv-python-headless mido yt-dlp
COPY ytpiano2sheet.py color_tracks.py LICENSE ./
COPY web/ web/
COPY firefox-extension/ firefox-extension/

USER piano
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--timeout", "180", "web.app:create_app()"]
