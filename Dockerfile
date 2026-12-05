FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    DATA_DIR=/app/data

WORKDIR /app

COPY db.py scrapers.py monitor.py app.py ./
COPY static ./static

RUN mkdir -p /app/data

EXPOSE 8080

CMD ["python", "app.py"]
