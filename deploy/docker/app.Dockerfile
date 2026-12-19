# Shared light image: the API with the light layers (url_lexical, url_brand).
# The build context is the repository root.

# Base image of both stages. The virtual environment points to /usr/local/bin/python3.12, so
# the interpreter must have the same path in the builder and in the final image.
ARG BASE_IMAGE=python:3.12-slim


# Builder: installs the locked dependencies and compiles the code.
FROM ${BASE_IMAGE} AS builder

# git downloads strata-def-features, which the lock file takes from a GitHub repository.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

# uv uses the Python of the image, compiles installed packages to bytecode, copies files out of
# its cache (the cache mount is not part of the image) and creates the environment in /app/.venv.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

COPY . .

# Workspace packages are installed as editable: their code stays in /app, so the paths to
# layer.yaml and resources/ relative to the code are the same as in the repository.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --package strata-def-api

# UV_COMPILE_BYTECODE covers only site-packages. The editable code is compiled here because the
# container cannot write bytecode to its read-only file system.
RUN /app/.venv/bin/python -m compileall -q /app/packages /app/layers /app/services


# Final image: the code and the environment, without git and uv.
FROM ${BASE_IMAGE}

# Unprivileged user with a fixed UID. The files in /app belong to root; this user only reads them.
RUN groupadd --gid 10001 strata \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin strata

COPY --from=builder /app /app

# Python writes no bytecode and does not buffer its output, so logs appear at once.
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STRATA_RESOURCES_DIR=/app/resources

WORKDIR /app

USER 10001:10001

EXPOSE 8000

CMD ["/app/.venv/bin/python", "-m", "strata_def_api"]
