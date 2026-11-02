FROM python:3.12-alpine

WORKDIR /app

# Install build and runtime dependencies
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy source code
COPY src/ /app/src/

# Set Python module search path
ENV PYTHONPATH=/app/src

# Default entry point for stdio MCP server
ENTRYPOINT ["python", "-m", "google_workspace.mcp_server"]
