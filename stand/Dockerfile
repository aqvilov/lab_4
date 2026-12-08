FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server && rm -rf /var/lib/apt/lists/* && useradd --create-home --shell /bin/sh lab && passwd -d lab && mkdir -p /run/sshd
COPY start.sh /usr/local/bin/start-lab
COPY handler.py /usr/local/bin/lab-step
RUN chmod 755 /usr/local/bin/start-lab /usr/local/bin/lab-step
CMD ["/usr/local/bin/start-lab"]

