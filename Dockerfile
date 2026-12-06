FROM python:3.12-slim
WORKDIR /app
COPY server.py /app/server.py
COPY contract /app/contract
USER nobody
ENTRYPOINT ["python3", "-I", "/app/server.py"]
