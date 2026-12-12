FROM python:3.12-slim
WORKDIR /code

# El backend necessita el paquet `ela` del repo (src/ela) i els artefactes (models/)
COPY peg-app/backend/requirements.txt /code/requirements.txt
RUN pip install --no-cache-dir -r /code/requirements.txt

COPY src/ela /code/ela
COPY models /code/models
COPY peg-app/backend/app /code/app

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
