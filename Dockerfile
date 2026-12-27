FROM python:3.12-slim
WORKDIR /app
COPY backupwrap ./backupwrap
RUN useradd --system app && mkdir /state && chown app /state
USER app
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "-m"]
CMD ["backupwrap.agent", "run", "--state", "/state/agent.json"]
