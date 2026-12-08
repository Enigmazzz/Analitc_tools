FROM python:3.12-slim
WORKDIR /srv
RUN pip install --no-cache-dir fastapi "uvicorn[standard]" scikit-learn joblib numpy
COPY ml_service/main.py main.py
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
