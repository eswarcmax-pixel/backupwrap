FROM python:3.12-slim
WORKDIR /app
COPY server.py .
RUN useradd --system app && mkdir /certs && chown app /certs
USER app
ENV PYTHONUNBUFFERED=1
CMD ["python", "server.py"]
