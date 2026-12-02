# nutanixsim-lab — the Prism simulator in one container.
#
# Build:  docker build -t nutanixsim-lab .
# Run:    docker run -p 9440:9440 nutanixsim-lab
#         (Prism API http://localhost:9440/, summary at /api, docs at /docs;
#         the container serves plain HTTP — Render terminates TLS at its
#         edge and forwards HTTP)
#
# The entrypoint serves the API on $PORT in the foreground. Render sets
# $PORT; locally it defaults to 9440. NUTANIXSIM_ENVS (comma-separated)
# limits which environments load; the default is all of them.
FROM python:3.12-slim

WORKDIR /app

# Dependencies first so they cache across code-only rebuilds.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN chmod +x /app/docker-entrypoint.sh

# Documentary only: Render ignores EXPOSE and injects $PORT, which the
# entrypoint honours (default 9440 when $PORT is unset).
ENV PORT=9440
EXPOSE 9440

ENTRYPOINT ["/app/docker-entrypoint.sh"]
