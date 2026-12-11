FROM --platform=linux/amd64 python:3.11-slim

RUN pip install --no-cache-dir oasislmf snowflake-connector-python[pandas] pandas numpy

WORKDIR /app
COPY engine.py run_job.py ./

CMD ["python", "run_job.py"]
