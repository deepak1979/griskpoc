FROM --platform=linux/amd64 python:3.11-slim

RUN pip install --no-cache-dir oasislmf

CMD ["python", "-c", "import oasislmf; print('oasislmf', oasislmf.__version__, 'ready')"]
