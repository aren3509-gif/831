FROM python:3.12-slim
WORKDIR /srv/831
RUN pip install --no-cache-dir 'latex2mathml==3.81.1'
COPY 方案/831远程接续/运行快照/ /srv/831/方案/831远程接续/运行快照/
COPY 方案/831远程接续/remote_render.py /srv/831/方案/831远程接续/remote_render.py
COPY 方案/831远程后台/service.py /srv/831/方案/831远程后台/service.py
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
CMD ["python", "方案/831远程后台/service.py", "/data/831-test", "--test-only", "--bind", "0.0.0.0"]
