FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==22.0.0
COPY tideline ./tideline
COPY runbooks ./runbooks
ENV TIDELINE_DB=/data/tideline.db
VOLUME /data
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "tideline.wsgi:app"]
