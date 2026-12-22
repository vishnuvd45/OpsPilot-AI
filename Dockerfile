FROM python:3.11-slim

LABEL maintainer="OpsPilot AI" \
      description="Evidence-grounded production incident investigation"

WORKDIR /app

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App code
COPY app/ app/
COPY frontend/ frontend/

# Data dirs
RUN mkdir -p data/investigations data/feedback data/history data/alerts data/correlations

# Non-root user
RUN useradd -m -r opspilot && chown -R opspilot:opspilot /app
USER opspilot

# Health check
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# API
EXPOSE 8000
# Frontend
EXPOSE 8501

CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
