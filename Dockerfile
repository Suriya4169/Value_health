# App container: FastAPI (backend/) + Streamlit (frontend/). The database runs in its own container (docker-compose.yml).
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ai ./ai
COPY database ./database
COPY data ./data
COPY backend ./backend
COPY frontend ./frontend
COPY evaluation ./evaluation
COPY policy ./policy
COPY docker/start.sh ./docker/start.sh
ARG GIT_SHA=dev
ENV GIT_SHA=$GIT_SHA PYTHONPATH=/app PYTHONUNBUFFERED=1
EXPOSE 8000 8501
HEALTHCHECK --interval=15s --timeout=5s --start-period=120s \
  CMD python -c "import httpx,sys; sys.exit(httpx.get('http://localhost:8000/health').status_code != 200)"
CMD ["sh", "docker/start.sh"]
