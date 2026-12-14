FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py build_lines.py colours.py ./
COPY public ./public
COPY data ./data

ENV HOST=0.0.0.0
ENV PORT=8787
EXPOSE 8787

CMD ["python", "server.py"]
