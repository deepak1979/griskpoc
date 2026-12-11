FROM --platform=linux/amd64 python:3.11-slim

RUN pip install --no-cache-dir oasislmf snowflake-connector-python

WORKDIR /app
COPY run_full_simulation.py .

CMD ["python", "run_full_simulation.py"]
