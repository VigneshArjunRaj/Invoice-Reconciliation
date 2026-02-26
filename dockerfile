FROM python:3.11-slim-buster

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY requirements.txt* ./

# uv is much faster than pip
RUN if [ -f "requirements.txt" ]; then \
        uv pip install --system --no-cache -r requirements.txt; \
    else \
        echo "No requirements.txt found" && exit 1; \
    fi

COPY . .

CMD ["python", "api_user.py"]
