# One-command run with browsers preinstalled:
#   docker build -t leadcheck .
#   docker run --rm -v "$PWD/runs:/app/runs" leadcheck run https://www.example-dealer.com
FROM mcr.microsoft.com/playwright/python:v1.57.0-noble
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -m playwright install chromium && python -m patchright install chromium
COPY . .
ENTRYPOINT ["python", "-m", "leadcheck"]
CMD ["--help"]
