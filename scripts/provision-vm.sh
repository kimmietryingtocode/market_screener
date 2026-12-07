#!/usr/bin/env bash
# Prepare a fresh Ubuntu ARM VM to run the stack. Run it ON the VM:
#
#   curl -fsSL https://raw.githubusercontent.com/<owner>/<repo>/main/scripts/provision-vm.sh | bash
#   # or: scp it over and run `bash provision-vm.sh`
#
# Works on any Ubuntu host (OVHcloud, Oracle, Hetzner, a plain VM).
# Idempotent: re-running it is safe.
#
# Two firewall specifics are handled below, because each produces a host that
# looks perfectly healthy while refusing every connection:
#
#   1. Some provider images — Oracle Cloud's notably — ship an iptables
#      INPUT chain that rejects everything except SSH. Where a provider also
#      has its own cloud-side firewall, opening 80/443 there is necessary but
#      NOT sufficient: the packet still dies on the host. The rule is removed
#      only if present, so this is a no-op on images that don't have it.
#   2. iptables rules are not persisted by default, so a reboot silently
#      reverts them unless iptables-persistent is installed.
#
# Providers differ on the cloud-side layer: Oracle and AWS require you to
# open the ports in a security list or security group as well, while a plain
# VPS such as OVHcloud's typically has no such layer and the host firewall
# is the only one.
set -euo pipefail

DATA_DIR="${DATA_DIR:-/srv/fintech}"

echo "==> System packages"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
	ca-certificates curl git rsync ufw

echo "==> Docker (official repo, so we get Compose v2 and a current engine)"
if ! command -v docker >/dev/null; then
	sudo install -m 0755 -d /etc/apt/keyrings
	curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
		| sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
	sudo chmod a+r /etc/apt/keyrings/docker.gpg
	echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
		| sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
	sudo apt-get update -qq
	sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
		docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
sudo usermod -aG docker "$USER"
sudo systemctl enable --now docker

echo "==> Opening 80/443 on the host firewall"
# Both layers. ufw is the friendly front end, but OCI's pre-seeded iptables
# REJECT rule sits ahead of ufw's chain on these images, so it is removed
# explicitly. Without this the VCN can be wide open and the port still
# refuses to connect.
sudo ufw allow 22/tcp  >/dev/null
sudo ufw allow 80/tcp  >/dev/null
sudo ufw allow 443/tcp >/dev/null
sudo ufw allow 443/udp >/dev/null
sudo ufw --force enable >/dev/null

if sudo iptables -C INPUT -j REJECT --reject-with icmp-host-prohibited 2>/dev/null; then
	sudo iptables -D INPUT -j REJECT --reject-with icmp-host-prohibited
	echo "    removed OCI's catch-all INPUT REJECT rule"
fi
for port in 80 443; do
	sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null \
		|| sudo iptables -I INPUT -p tcp --dport "$port" -j ACCEPT
done
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq iptables-persistent
sudo netfilter-persistent save >/dev/null
echo "    rules saved so they survive a reboot"

echo "==> Swap"
# 12GB of RAM is plenty for the services, but the C++ engine build and the
# Python images are memory-spiky. 2GB of swap costs nothing and turns an
# OOM-killed build into a slow one.
if ! sudo swapon --show | grep -q /swapfile; then
	sudo fallocate -l 2G /swapfile
	sudo chmod 600 /swapfile
	sudo mkswap /swapfile >/dev/null
	sudo swapon /swapfile
	echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Data directory at $DATA_DIR"
sudo mkdir -p "$DATA_DIR"
sudo chown "$(id -u):$(id -g)" "$DATA_DIR"

echo
echo "==> Done. Remaining steps:"
echo "  1. Log out and back in (so docker group membership takes effect)."
echo "  2. Create $DATA_DIR/.env   (see .env.example; set SITE_ADDRESS to your hostname)."
echo "  3. From your laptop:  scripts/deploy.sh $USER@<this-host>"
echo
echo "  If your provider has a cloud-side firewall as well (Oracle security"
echo "  lists, AWS security groups), open 80 and 443 there too — the host"
echo "  firewall configured above is only one of the two layers. A plain VPS"
echo "  such as OVHcloud's usually has no second layer and needs nothing."
