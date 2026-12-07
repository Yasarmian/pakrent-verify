# PakRent Verify - production image (Gunicorn + WhiteNoise). Documents go to private S3-compatible storage.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production
RUN apt-get update && apt-get install -y --no-install-recommends gettext postgresql-client \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# Build-time placeholders only, so collectstatic/compilemessages can import settings. Never used at runtime.
RUN DJANGO_SECRET_KEY=build-only FIELD_ENCRYPTION_KEY=q7xC1vO4rN0b8Hc7Gz2QeYp7Zc3mJ9a4Wl6uF2sT1dE= \
    HASH_PEPPER=build-only AUDIT_CHECKPOINT_KEY=build-only JWT_SIGNING_KEY=build-only-0123456789abcdef \
    ALLOW_LOCAL_PRIVATE_STORAGE=true DATABASE_URL=postgres://build:build@localhost/build \
    python manage.py collectstatic --noinput && python manage.py compilemessages -l ur
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health/')" || exit 1
CMD ["sh", "scripts/start.sh"]
