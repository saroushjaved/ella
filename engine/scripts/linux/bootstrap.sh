#!/bin/bash
# Trusted initial provisioning only. Workloads never call apt, pip or docker.
set -euo pipefail
umask 077
exec > >(tee -a /var/log/localforge-bootstrap.log) 2>&1
install -m 0755 -d /etc/apt/keyrings /etc/localforge /opt/localforge
curl --fail --silent --show-error --location https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod 0644 /etc/apt/keyrings/docker.asc
cat > /etc/apt/sources.list.d/docker.sources <<'EOF'
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
EOF
apt-get update
docker_version=$(apt-cache madison docker-ce | awk 'NR==1 {print $3}')
test -n "$docker_version"
# Resolve once, then install that exact engine/CLI/rootless version and record it.
apt-get install -y "docker-ce=$docker_version" "docker-ce-cli=$docker_version" \
  "docker-ce-rootless-extras=$docker_version" containerd.io docker-buildx-plugin
systemctl disable --now docker.service docker.socket
install -d -m 0755 /etc/systemd/system/user@1001.service.d
printf '[Service]\nDelegate=cpu cpuset io memory pids\n' > /etc/systemd/system/user@1001.service.d/delegate.conf
systemctl daemon-reload
loginctl enable-linger lfexec
systemctl start user@1001.service
runuser -u lfexec -- env XDG_RUNTIME_DIR=/run/user/1001 \
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus dockerd-rootless-setuptool.sh install
install -d -o lfexec -g lfexec -m 0700 /var/lib/localforge/jobs
python3 -m venv /opt/localforge/venv
/opt/localforge/venv/bin/pip install --only-binary=:all: --require-hashes \
  -r /opt/localforge/bootstrap/manager-requirements.txt
/opt/localforge/venv/bin/pip install --no-deps /opt/localforge/bootstrap/localforge-0.1.0.dev0-py3-none-any.whl
/opt/localforge/venv/bin/pip check
as_executor() {
  runuser -u lfexec -- env XDG_RUNTIME_DIR=/run/user/1001 \
    DOCKER_HOST=unix:///run/user/1001/docker.sock "$@"
}
as_executor docker info --format '{{json .}}' > /etc/localforge/docker-info.json
as_executor docker pull python:3.12-slim-bookworm
base_image=$(as_executor docker image inspect python:3.12-slim-bookworm --format '{{index .RepoDigests 0}}')
case "$base_image" in python@sha256:*) ;; *) echo 'Missing immutable base-image digest'; exit 1;; esac
printf '%s\n' "$base_image" > /etc/localforge/base-image.txt
as_executor docker build --pull=false --build-arg "BASE_IMAGE=$base_image" \
  --tag localforge-python:linux-v1 /opt/localforge/bootstrap/image
image_id=$(as_executor docker image inspect localforge-python:linux-v1 --format '{{.Id}}')
export LOCALFORGE_IMAGE_ID="$image_id"
/opt/localforge/venv/bin/python - <<'PY'
import hashlib,json,os
from pathlib import Path
from uuid import UUID
from localforge.linux_executor import manager
from localforge.linux_executor.contracts import LinuxIdentity
from localforge.serialization import canonical_json_bytes
root=Path('/opt/localforge/bootstrap')
document=json.loads((root/'vm.json').read_text())
info=json.loads(Path('/etc/localforge/docker-info.json').read_text())
identity=LinuxIdentity(vm_id=UUID(document['vm_id']),image_id=os.environ['LOCALFORGE_IMAGE_ID'],
    manager_sha256=hashlib.sha256(Path(manager.__file__).read_bytes()).hexdigest(),
    wheel_sha256=hashlib.sha256((root/'localforge-0.1.0.dev0-py3-none-any.whl').read_bytes()).hexdigest(),
    docker_version=info['ServerVersion'])
# vm_id is parsed from trusted JSON with strict UUID handling.
Path('/etc/localforge/identity.json').write_bytes(canonical_json_bytes(identity))
PY
dpkg-query -W > /etc/localforge/packages.tsv
as_executor docker image inspect "$image_id" > /etc/localforge/image-inspect.json
as_executor docker image inspect "$base_image" > /etc/localforge/base-image-inspect.json
# umask 077 protects setup output while it is being written. The forced-command
# account and administrator must then be able to read the root-owned package
# and public identity/evidence; neither tree contains SSH private keys.
chmod -R a+rX,go-w /opt/localforge /etc/localforge
touch /etc/localforge/provisioned
echo 'LocalForge VM provisioning complete; qualification still required.'
