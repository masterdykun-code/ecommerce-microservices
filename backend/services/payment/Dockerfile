FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY backend/constraints.txt /tmp/constraints.txt
COPY backend/shared/security /tmp/commerce-security
RUN pip install --no-cache-dir -c /tmp/constraints.txt /tmp/commerce-security
COPY backend/services/payment/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -c /tmp/constraints.txt -r requirements.txt

COPY backend/services/payment/app ./app
COPY backend/services/payment/alembic ./alembic
COPY backend/services/payment/alembic.ini ./alembic.ini

RUN useradd --create-home --uid 10001 appuser
USER appuser
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log"]