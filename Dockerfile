FROM python:3.11-slim-bookworm

WORKDIR /app

COPY pyproject.toml poetry.lock* pdm.lock* README.md ./

# Install Tesseract and language packs
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-deu \
    tesseract-ocr-eng \
    tesseract-ocr-fra \
    tesseract-ocr-spa \
    tesseract-ocr-por \
    poppler-utils \
    ghostscript \
    libgl1 \
    libglib2.0-0 \
    fonts-dejavu \
    fonts-liberation \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Find where language files are installed
RUN echo "=== Language files location ===" && \
    dpkg -L tesseract-ocr-deu | grep traineddata && \
    dpkg -L tesseract-ocr-eng | grep traineddata

# Verify Tesseract installation
RUN tesseract --version && \
    echo "Tesseract installed successfully" && \
    # List installed language files
    find /usr -name "*.traineddata" -type f 2>/dev/null | head -20

# Create local tessdata directory for custom language files
RUN mkdir -p /app/tessdata

# Set TESSDATA_PREFIX environment variable
ENV TESSDATA_PREFIX=/usr/share/tesseract-ocr

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Create non-root user
RUN useradd -m -u 1000 appuser && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
