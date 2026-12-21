FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi "uvicorn[standard]" httpx
COPY gateway.py .
EXPOSE 9100
CMD ["python", "gateway.py"]
