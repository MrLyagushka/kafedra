FROM python:3.12-slim
WORKDIR /app
COPY server.py ./
COPY kafedra/ ./kafedra/
COPY deploy/ ./deploy/
ENV KAFEDRA_HOST=0.0.0.0 KAFEDRA_PORT=8000 KAFEDRA_DB=/data/kafedra.db KAFEDRA_UPLOADS=/data/uploads
EXPOSE 8000
CMD ["python3", "server.py"]