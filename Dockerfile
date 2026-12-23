FROM python:3.12-slim
WORKDIR /app
COPY . .
EXPOSE 8090
ENV UAF_HOST=0.0.0.0 UAF_PORT=8090
CMD ["python", "app/server.py"]
