FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /app

FROM base AS deps
COPY configs/requirements-st2.txt /tmp/requirements.txt
RUN pip install --disable-pip-version-check --no-cache-dir uv==0.11.16 && uv pip install --system --no-cache -r /tmp/requirements.txt && pip check

FROM base AS gateway
COPY infra/gateway.py .
USER 65532:65532
CMD ["python", "gateway.py"]

FROM deps AS tools
COPY vakra/environment/m3/rest/server/beer_factory.py .
COPY infra/service.py .
USER 65532:65532
CMD ["python", "-m", "uvicorn", "service:app", "--host", "0.0.0.0", "--port", "8000"]

FROM deps AS agent
COPY vakra/agents agents/
COPY vakra/benchmark benchmark/
COPY vakra/benchmark_runner.py vakra/validate_output.py vakra/tool_checksums.json .
COPY vakra/environment/*.py environment/
COPY vakra/environment/m3/__init__.py environment/m3/
COPY vakra/environment/m3/rest/mcp_server.py environment/m3/rest/
COPY configs/mcp.yaml infra/agent.py infra/harnesses.py infra/compat.py .
RUN python compat.py
USER 65532:65532
CMD ["python", "agent.py"]
