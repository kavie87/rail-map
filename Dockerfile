FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py build_lines.py colours.py ./
COPY public ./public
COPY data ./data

RUN --mount=type=bind,source=tests/docker_smoke.py,target=/tmp/docker_smoke.py python /tmp/docker_smoke.py

ENV HOST=0.0.0.0
ENV PORT=8787
EXPOSE 8787

CMD ["python", "server.py"]
