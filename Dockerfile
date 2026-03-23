FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bot_cloud.py .
CMD ["python", "-u", "bot_cloud.py"]
