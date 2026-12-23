FROM python:3.12-slim
WORKDIR /app
COPY . .
EXPOSE 8090
# HOST/PORT env (e.g. Render) override these at runtime; see resolve_host_port()
ENV HOST=0.0.0.0 UAF_PORT=8090
CMD ["python", "app/server.py"]
