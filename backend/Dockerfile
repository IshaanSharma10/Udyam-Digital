# Backend image: FastAPI + the real OCR/registry pipeline. Needs Tesseract OCR and OpenCV's
# native libs on the OS itself - this is why the backend needs a Docker-capable host rather than a
# plain Python buildpack.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT=8080
EXPOSE 8080

# No TESSERACT_CMD needed here - apt installs the tesseract binary onto PATH, which pytesseract
# finds on its own (core/kyc.py's Windows-specific override only fires on os.name == "nt").
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
