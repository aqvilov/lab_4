#!/bin/sh
set -eu
umask 077
if [ ! -f /keys/identity ]; then
  ssh-keygen -q -t ed25519 -N '' -f /keys/identity
fi
ssh-keygen -q -t ed25519 -N '' -f /tmp/lab-host-key </dev/null 2>/dev/null || test -s /tmp/lab-host-key
printf '%s %s\n' "$LAB_ALIAS" "$(cat /tmp/lab-host-key.pub)" > /keys/known_hosts
chown 10001:10001 /keys/identity /keys/known_hosts
install -d -m 700 -o lab -g lab /home/lab/.ssh
printf 'restrict,command="/usr/local/bin/lab-step" %s\n' "$(cat /keys/identity.pub)" > /home/lab/.ssh/authorized_keys
chown lab:lab /home/lab/.ssh/authorized_keys
exec /usr/sbin/sshd -D -e -h /tmp/lab-host-key -o AllowUsers=lab -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no -o PermitRootLogin=no -o AllowTcpForwarding=no

