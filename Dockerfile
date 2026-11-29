FROM python:3.12-slim
LABEL io.modelcontextprotocol.server.name="io.github.6hn68/fireborn-bill-check"
WORKDIR /app
COPY server.py prices.json ./
ENTRYPOINT ["python3", "/app/server.py"]
