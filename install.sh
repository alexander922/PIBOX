#!/usr/bin/env bash
# PiBox - uso: sudo ./install.sh [pibox.json o backup]
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Esegui con sudo"; exit 1; }
cd "$(dirname "$(readlink -f "$0")")"
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
LOG=/var/log/pibox-install.log; : >"$LOG"; chmod 600 "$LOG"
# Barra di avanzamento: l'output tecnico finisce nel log
draw(){ local n=$(($1*40/100)) f e; printf -v f '%*s' "$n" ''; printf -v e '%*s' $((40-n)) ''
printf '\033[48;5;19m\033[2J\033[H\n\n\033[1;97m                    P I   B O X\n\n   Loading... %d%%\n\n   \033[38;5;117m%s\033[38;5;61m%s\n\n\033[97m   %s\n\n' "$1" "${f// /█}" "${e// /░}" "$2"; }
W=/run/pibox-progress; mkdir -p $W
cat >$W/index.html <<'EOF'
<!doctype html><meta charset="utf-8"><title>PiBox</title><body style="font:2rem system-ui;background:#1b1358;color:#fff;text-align:center;padding-top:20vh">
<h1>PI BOX</h1><progress id="b" max="100" style="width:80%;height:2rem"></progress><p id="t">Loading...</p>
<script>setInterval(async()=>{const d=await(await fetch("p.json",{cache:"no-store"})).json();b.value=d.p;t.textContent=d.p+"% "+d.t},1000)</script>
EOF
systemd-run --quiet --collect --unit=pibox-progress python3 -m http.server 8081 --directory $W >>"$LOG" 2>&1 || true
echo "Avanzamento nel browser: http://$(hostname -I | awk '{print $1}'):8081"; sleep 5
step(){ printf '{"p":%d,"t":"%s"}' "$1" "$2" >$W/p.json; draw "$@"; draw "$@" 2>/dev/null >/dev/tty1 || true; }
for c in apt-get systemctl nmcli sysctl nginx raspi-config make-cadir; do
  eval "$c(){ command $c \"\$@\" >>\"\$LOG\" 2>&1; }"
done
set -E
trap 'echo; echo "Errore. Ultime righe di $LOG:"; tail -n 20 "$LOG"' ERR
CFG=${1:+$(cd "$OLDPWD" && readlink -f "$1")}
echo "Modello: $(tr -d '\0' </proc/device-tree/model)"
read -rp "Userai PiBox solo su reti e apparecchi tuoi o con il permesso del proprietario. Accetti? (si/no) " ok
[[ $ok == si ]] || exit 1

install -d /etc/pibox
getent passwd pibox-web >/dev/null || useradd -r -U -s /usr/sbin/nologin pibox-web
install -d -o pibox-web -g pibox-web -m 750 /var/lib/pibox

if [[ -z $CFG ]]; then
  MODS="web dashboard hdmi "
  for m in vpn rete docker; do
    case $m in vpn) q="Vuoi collegarti a casa in sicurezza quando sei fuori (VPN)?";; rete) q="Vuoi creare un Wi-Fi con blocco pubblicità e siti pericolosi?";; docker) q="Vuoi le app avanzate (Docker)?";; esac
    read -rp "$q (s/n) " a; if [[ $a == s ]]; then MODS+="$m "; fi
  done
  CFG=$(mktemp)
  python3 -c 'import json,sys;json.dump({"modules":sys.argv[1].split()},open(sys.argv[2],"w"))' "$MODS" "$CFG"
fi

# La configurazione viene letta come dati, mai eseguita
python3 - "$CFG" <<'PY'
import json,secrets,sys
c=json.load(open(sys.argv[1]))
c["modules"]=[m for m in c.get("modules",[]) if m in ("vpn","rete","web","dashboard","hdmi","docker")]
p="/var/lib/pibox/data.json"
try: old=json.load(open(p))
except FileNotFoundError: old={}
if not c.get("password_hash"): c.pop("password_hash",None)
old.update(c)
old["modules"]=sorted(set(old["modules"])|{"web","dashboard","hdmi"})
if not old.get("password_hash"):
    old["password_hash"]=""
    old["setup_code"]=f"{secrets.randbelow(10**8):08d}"
json.dump(old,open(p,"w"))
PY
chown pibox-web:pibox-web /var/lib/pibox/data.json; chmod 600 /var/lib/pibox/data.json
has(){ python3 -c 'import json,sys;sys.exit(sys.argv[1] not in json.load(open("/var/lib/pibox/data.json"))["modules"])' "$1"; }

step 5 "Preparo il necessario"
apt-get update
apt-get install -y nftables nginx openssl sudo

install -m 755 pibox-ctl /usr/local/sbin/pibox-ctl
cat >/etc/pibox/rules.nft <<'EOF'
table inet pibox
delete table inet pibox
table inet pibox {
  set blocked { type ether_addr; }
  set noyt { type ether_addr; }
  set youtube { type ipv4_addr; flags timeout; timeout 1d; }
  chain pibox_forward {
    type filter hook forward priority -5;
    ether saddr @blocked drop
    ether saddr @noyt ip daddr @youtube drop
    ether saddr @noyt meta l4proto { tcp, udp } th dport 853 drop
  }
  chain pibox_nat {
    type nat hook postrouting priority 100;
    ip saddr 10.8.0.0/24 oifname != "tun0" masquerade
  }
}
EOF
cat >/etc/systemd/system/pibox-net.service <<'EOF'
[Unit]
Description=Regole PiBox
After=nftables.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f /etc/pibox/rules.nft
ExecStartPost=/usr/local/sbin/pibox-ctl
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload; systemctl enable pibox-net; systemctl restart pibox-net

step 25 "Sistemo il Wi-Fi"
# Internet può arrivare da cavo o Wi-Fi; l'access point usa un'altra scheda Wi-Fi
UP=$(ip route show default | awk '{print $5; exit}')
AP=""
for i in /sys/class/net/wlan*; do
  i=${i##*/}
  if [[ -e /sys/class/net/$i && $i != "$UP" ]]; then AP=$i; break; fi
done
if has rete && [[ -z $AP ]]; then
  echo "Internet arriva dall'unica scheda Wi-Fi: per la rete filtrata serve il cavo o un adattatore Wi-Fi USB. Salto il modulo 'rete'."
elif has rete; then
  if [[ $AP == wlan0 ]]; then BAND=a CH=36; else BAND=bg CH=1; fi
  read -rp "Nome della nuova rete Wi-Fi: " SSID
  read -rsp "Password Wi-Fi (min 12): " WP; echo
  [[ ${#WP} -ge 12 ]] || { echo "Troppo corta"; exit 1; }
  apt-get install -y --no-upgrade network-manager dnsmasq-base
  raspi-config nonint do_wifi_country IT
  install -d /etc/NetworkManager/dnsmasq-shared.d
  { for d in doubleclick.net googlesyndication.com googleadservices.com adnxs.com taboola.com outbrain.com; do
      echo "address=/$d/0.0.0.0"; done
    echo "nftset=/youtube.com/googlevideo.com/ytimg.com/youtu.be/youtubei.googleapis.com/youtube-nocookie.com/4#inet#pibox#youtube"
    # Quad9 rifiuta i domini noti come pericolosi
    printf 'no-resolv\nserver=9.9.9.9\nserver=149.112.112.112\n'
  } >/etc/NetworkManager/dnsmasq-shared.d/pibox.conf
  nmcli con delete pibox-ap 2>/dev/null || true
  nmcli con add type wifi ifname "$AP" con-name pibox-ap ssid "$SSID" autoconnect yes \
    802-11-wireless.mode ap 802-11-wireless.band $BAND 802-11-wireless.channel $CH \
    wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pmf disable wifi-sec.pairwise ccmp wifi-sec.group ccmp wifi-sec.psk "$WP" \
    ipv4.method shared ipv4.addresses 10.42.0.1/24 ipv6.method disabled
  nmcli con up pibox-ap
fi

step 40 "VPN"
if has vpn; then
  apt-get install -y openvpn easy-rsa
  read -rp "Indirizzo pubblico o DDNS di casa: " HOST
  PKI=/etc/openvpn/easy-rsa
  if [[ ! -d $PKI ]]; then
    make-cadir $PKI
    (exec >>"$LOG" 2>&1; cd $PKI; export EASYRSA_BATCH=1
     ./easyrsa init-pki; ./easyrsa build-ca nopass
     ./easyrsa build-server-full server nopass
     ./easyrsa build-client-full client1 nopass)
    openvpn --genkey secret $PKI/ta.key >>"$LOG" 2>&1
  fi
  id vpnuser &>/dev/null || useradd -r -s /usr/sbin/nologin vpnuser
  echo "Password VPN (utente: vpnuser)"; passwd vpnuser
  printf '%s\n' "auth requisite pam_succeed_if.so user = vpnuser" \
    "auth required pam_unix.so" "account required pam_unix.so" >/etc/pam.d/openvpn
  PLUG=$(find /usr/lib -name openvpn-plugin-auth-pam.so | head -1)
  cat >/etc/openvpn/server/pibox.conf <<EOF
port 1194
proto udp
dev tun0
topology subnet
server 10.8.0.0 255.255.255.0
ca $PKI/pki/ca.crt
cert $PKI/pki/issued/server.crt
key $PKI/pki/private/server.key
dh none
tls-crypt $PKI/ta.key
tls-version-min 1.3
data-ciphers AES-256-GCM
plugin $PLUG openvpn
push "redirect-gateway def1"
push "dhcp-option DNS 9.9.9.9"
keepalive 10 60
persist-tun
user nobody
group nogroup
EOF
  echo "net.ipv4.ip_forward=1" >/etc/sysctl.d/99-pibox.conf; sysctl --system >/dev/null
  systemctl enable openvpn-server@pibox; systemctl restart openvpn-server@pibox
  umask 077
  { printf '%s\n' client "dev tun" "proto udp" "remote $HOST 1194" nobind \
      "remote-cert-tls server" "data-ciphers AES-256-GCM" auth-user-pass
    echo "<ca>"; cat $PKI/pki/ca.crt; echo "</ca>"
    echo "<cert>"; openssl x509 -in $PKI/pki/issued/client1.crt; echo "</cert>"
    echo "<key>"; cat $PKI/pki/private/client1.key; echo "</key>"
    echo "<tls-crypt>"; cat $PKI/ta.key; echo "</tls-crypt>"
  } >/root/client1.ovpn
  umask 022
  if [[ -n ${SUDO_USER:-} ]]; then
    install -m 600 -o "$SUDO_USER" /root/client1.ovpn "$(getent passwd "$SUDO_USER" | cut -d: -f6)/client1.ovpn"
  fi
  echo "Profilo: client1.ovpn nella tua cartella home. Apri la porta UDP 1194 sul router."
fi

step 55 "Preparo il tuo sito"
rm -f /etc/nginx/sites-enabled/default /etc/nginx/sites-enabled/pibox-*
if has web; then
  install -d /var/www/pibox
  [[ -f /var/www/pibox/index.html ]] || echo '<!doctype html><meta charset="utf-8"><h1>Il tuo sito PiBox</h1>' >/var/www/pibox/index.html
  find /var/www/pibox -type f -name '*.gz' -delete
  cat >/etc/nginx/sites-available/pibox-web <<'EOF'
server {
  listen 80 default_server;
  root /var/www/pibox;
  server_tokens off;
  gzip on; gzip_types text/css application/javascript;
  add_header X-Content-Type-Options nosniff;
  add_header Content-Security-Policy "default-src 'self' 'unsafe-inline' data:";
}
EOF
  ln -s ../sites-available/pibox-web /etc/nginx/sites-enabled/
fi

step 65 "Preparo il pannello di controllo"
if has web; then chown -R pibox-web /var/www/pibox; fi
if has dashboard; then
  apt-get install -y python3-flask gunicorn
  install -d /opt/pibox; install -m 644 app.py store.py /opt/pibox/
  install -m 755 pibox-app /usr/local/sbin/pibox-app
  install -m 755 pibox-docker /usr/local/sbin/pibox-docker
  apt-get install -y --no-upgrade curl network-manager
  install -m 755 pibox-uplink /usr/local/sbin/pibox-uplink
  printf '[Service]\nType=oneshot\nExecStart=/usr/local/sbin/pibox-uplink\n' >/etc/systemd/system/pibox-uplink.service
  printf '[Timer]\nOnBootSec=2min\nOnUnitActiveSec=30min\n[Install]\nWantedBy=timers.target\n' >/etc/systemd/system/pibox-uplink.timer
  systemctl daemon-reload; systemctl enable pibox-uplink.timer; systemctl restart pibox-uplink.timer
  openssl rand -hex 32 >/etc/pibox/secret; chgrp pibox-web /etc/pibox/secret; chmod 640 /etc/pibox/secret
  [[ -f /etc/pibox/tls.key ]] || openssl req -x509 -newkey rsa:3072 -nodes -days 825 -subj /CN=pibox \
    -keyout /etc/pibox/tls.key -out /etc/pibox/tls.crt 2>>"$LOG"
  echo 'pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-ctl ""' >/etc/sudoers.d/pibox
  for a in fail2ban unattended-upgrades vnstat wifi-repair uplink docker; do
    echo "pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-app $a" >>/etc/sudoers.d/pibox
  done
  echo "pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-docker status" >>/etc/sudoers.d/pibox
  for a in kuma jellyfin home; do for c in install remove; do
    echo "pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-docker $c $a" >>/etc/sudoers.d/pibox
  done; done
  chmod 440 /etc/sudoers.d/pibox
  cat >/etc/systemd/system/pibox-web.service <<'EOF'
[Service]
User=pibox-web
WorkingDirectory=/opt/pibox
ExecStart=/usr/bin/gunicorn -w 1 --threads 4 -b 127.0.0.1:5000 app:app
Restart=on-failure
[Install]
WantedBy=multi-user.target
EOF
  cat >/etc/nginx/sites-available/pibox-dash <<'EOF'
server {
  listen 8443 ssl;
  listen 443 ssl;
  client_max_body_size 2m;
  ssl_certificate /etc/pibox/tls.crt;
  ssl_certificate_key /etc/pibox/tls.key;
  location / { proxy_pass http://127.0.0.1:5000; proxy_set_header Host $http_host; proxy_set_header X-Real-IP $remote_addr; }
}
EOF
  ln -s ../sites-available/pibox-dash /etc/nginx/sites-enabled/
  # Scrivendo solo l'IP si arriva alla dashboard in https; il sito passa su 8080
  if has web; then sed -i 's/listen 80 default_server;/listen 8080;/' /etc/nginx/sites-available/pibox-web; fi
  printf 'server {\n  listen 82;\n  return 301 https://$host/tos;\n}\nserver {\n  listen 80 default_server;\n  return 301 https://$host$request_uri;\n}\n' >/etc/nginx/sites-available/pibox-redirect
  ln -s ../sites-available/pibox-redirect /etc/nginx/sites-enabled/
  systemctl daemon-reload; systemctl enable pibox-web; systemctl restart pibox-web
  echo "Dashboard: https://$(hostname -I | awk '{print $1}'):8443"
fi
step 75 "Docker"
if has docker; then
  # Inoltro attivo prima di Docker: così non blocca il traffico di Wi-Fi e VPN
  echo "net.ipv4.ip_forward=1" >/etc/sysctl.d/99-pibox.conf; sysctl --system >/dev/null
  apt-get install -y docker.io docker-compose
  # Sulle versioni recenti il comando "docker" è in un pacchetto separato
  if apt-cache show docker-cli >/dev/null 2>&1; then apt-get install -y docker-cli; fi
  systemctl enable --now docker
  echo "Docker pronto: usa 'sudo docker'."
fi
step 85 "Accendo tutto"
nginx -t
systemctl restart nginx

step 90 "Schermo HDMI"
if has hdmi && has dashboard; then
  apt-get install -y cage chromium
  id pikiosk &>/dev/null || useradd -m -G video,render,input pikiosk
  printf '%s\n' "auth required pam_unix.so nullok" "account required pam_unix.so" \
    "session required pam_unix.so" "session required pam_systemd.so" >/etc/pam.d/cage
  cat >/etc/systemd/system/pibox-hdmi.service <<'EOF'
[Unit]
After=systemd-user-sessions.service pibox-web.service
Conflicts=getty@tty1.service
[Service]
User=pikiosk
PAMName=cage
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
StandardInput=tty-fail
UtmpIdentifier=tty1
UtmpMode=user
ExecStart=/usr/bin/cage -- /usr/bin/chromium --kiosk --incognito --password-store=basic http://localhost:5000
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload; systemctl enable pibox-hdmi; systemctl restart pibox-hdmi
fi
# Aspetto da apparecchio: avvio e accesso SSH su sfondo nero
: >/etc/motd
cat >/etc/profile.d/pibox-nero.sh <<'EOF'
[ -n "$SSH_TTY" ] && printf '\033]11;#000000\007\033[40;97m\033[2J\033[H'
EOF
C=/boot/firmware/cmdline.txt
if [[ -f $C ]] && ! grep -q vt.global_cursor_default "$C"; then
  cp "$C" "$C.pibox-bak"
  sed -i '1s/$/ quiet loglevel=3 logo.nologo vt.global_cursor_default=0/' "$C"
fi
step 100 "Tutto pronto"
systemd-run --quiet --collect --on-active=120 /usr/bin/systemctl stop pibox-progress >>"$LOG" 2>&1 || true
IP=$(hostname -I | awk '{print $1}')
echo "   Completa la configurazione: https://$IP"
python3 -c 'import json;d=json.load(open("/var/lib/pibox/data.json"));c=d.get("setup_code");c and print("   Codice di configurazione:",c)'

