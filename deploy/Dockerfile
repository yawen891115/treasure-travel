# Web image. Build from the repository root:  docker build -f deploy/Dockerfile -t treasure-travel .
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY app/requirements.txt app/requirements.txt
RUN pip install --no-cache-dir -r app/requirements.txt

RUN useradd --uid 10001 --no-create-home app && mkdir /srv/var && chown app /srv/var
COPY --chown=app app app
COPY --chmod=755 deploy/start.sh start.sh
RUN DJANGO_DEBUG=1 python app/manage.py collectstatic --noinput

USER 10001
EXPOSE 8000
CMD ["./start.sh"]
