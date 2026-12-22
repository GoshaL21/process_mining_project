FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first: this layer is rebuilt only when requirements.txt changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as an unprivileged user. .cache (parsed logs, LLM names) is the only
# directory the app writes to; compose mounts a volume there.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p .cache \
    && chown app:app .cache
USER app

EXPOSE 8000

# One worker only: uploaded datasets are kept in the memory of the process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
