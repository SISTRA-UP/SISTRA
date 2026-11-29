# Imagen de producción de SISTRA para Dokploy (Build Type: Dockerfile).
# Alternativa a Nixpacks: construye siempre igual, sin depender de su versión.

FROM python:3.13-slim

# Misma versión de uv que usa el equipo en local.
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# Primero solo las dependencias: si no cambian, Docker reutiliza esta capa.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .

# collectstatic carga settings.py, que exige estas variables. Son valores de
# relleno solo para este paso: no se conecta a la base ni quedan en la imagen.
RUN DJANGO_SECRET_KEY=solo-para-collectstatic \
    POSTGRES_DB=x POSTGRES_USER=x POSTGRES_PASSWORD=x \
    python manage.py collectstatic --noinput

EXPOSE 8000

# Aplica las migraciones pendientes y arranca gunicorn.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2 --access-logfile -"]
