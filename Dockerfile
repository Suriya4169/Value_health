FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ARG GIT_SHA=dev
ENV GIT_SHA=$GIT_SHA PYTHONPATH=/app/src
CMD ["uvicorn", "claimchecker.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
