FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CAMPUSSLOT_DB=/app/data/campusslot.sqlite3
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 appuser && mkdir -p /app/data && chown appuser:appuser /app/data
COPY campusslot ./campusslot
USER appuser
EXPOSE 8000
CMD ["python","-m","uvicorn","campusslot.main:app","--host","0.0.0.0","--port","8000"]
