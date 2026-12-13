#!/usr/bin/env bash
# PiBox - uso: sudo ./install.sh [pibox.json o backup]
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Esegui con sudo"; exit 1; }
# controlli prima di iniziare, per non fermarsi a metà
(( $(df --output=avail -k / | tail -n 1) > 3000000 )) || { echo "Servono almeno 3 GB liberi sulla scheda."; exit 1; }
getent hosts deb.debian.org >/dev/null || { echo "Il Pi non è collegato a internet. Controlla cavo o Wi-Fi."; exit 1; }
dpkg --configure -a >/dev/null 2>&1 || true
cd "$(dirname "$(readlink -f "$0")")"
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
LOG=/var/log/pibox-install.log; : >"$LOG"; chmod 600 "$LOG"
# Barra di avanzamento: l'output tecnico finisce nel log
draw(){ local n=$(($1*40/100)) f e; printf -v f '%*s' "$n" ''; printf -v e '%*s' $((40-n)) ''
printf '\033[48;5;19m\033[2J\033[H\n\n\033[1;97m                    P I   B O X\n\n   Loading... %d%%\n\n   \033[38;5;117m%s\033[38;5;61m%s\n\n\033[97m   %s\n\n' "$1" "${f// /█}" "${e// /░}" "$2"; }
W=/run/pibox-progress; rm -rf $W; install -d -m 700 $W
cp setup-web.py terms.html $W/
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=pibox -keyout $W/k.pem -out $W/c.pem >>"$LOG" 2>&1
CODE=$(python3 -c 'import secrets;print(f"{secrets.randbelow(10**8):08d}")')
command systemctl stop pibox-progress >/dev/null 2>&1 || true
systemd-run --quiet --collect --unit=pibox-progress python3 $W/setup-web.py $W "$CODE" >>"$LOG" 2>&1
MSG="Apri https://$(hostname -I | awk '{print $1}'):8833   Codice: $CODE"
printf '\033[40;97m\033[2J\033[H\n\n   PI BOX\n\n   %s\n\n' "$MSG"
printf '\033[2J\033[H\n\n   PI BOX\n\n   %s\n' "$MSG" 2>/dev/null >/dev/tty1 || true
step(){ printf '{"p":%d,"t":"%s"}' "$1" "$2" >$W/p.json; draw "$@" 2>/dev/null >/dev/tty1 || true; }
for c in apt-get systemctl nmcli sysctl nginx raspi-config make-cadir; do
  eval "$c(){ command $c \"\$@\" >>\"\$LOG\" 2>&1; }"
done
# se un'altra installazione è in corso, aspetta fino a 15 minuti invece di fermarsi
apt-get(){ command apt-get -o DPkg::Lock::Timeout=900 -o Acquire::Retries=5 "$@" >>"$LOG" 2>&1; }
set -E
trap 'printf "{\\"p\\":-1,\\"t\\":\\"Errore: guarda il terminale\\"}" >/run/pibox-progress/p.json 2>/dev/null; echo; echo "Errore. Ultime righe di $LOG:"; tail -n 20 "$LOG"' ERR
[[ ${1:-} == --nuovo ]] && NUOVO=1 || NUOVO=
CFG=${NUOVO:+}
[[ -z $NUOVO ]] && CFG=${1:+$(cd "$OLDPWD" && readlink -f "$1")}
echo "Modello: $(tr -d '\0' </proc/device-tree/model)"

install -d /etc/pibox
getent passwd pibox-web >/dev/null || useradd -r -U -s /usr/sbin/nologin pibox-web
install -d -o pibox-web -g pibox-web -m 750 /var/lib/pibox

ans(){ python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$W/answers.json" "$1"; }
SAVED=/etc/pibox/answers.json
if [[ -f $SAVED && ${1:-} != --nuovo ]]; then
  echo "Uso le scelte già salvate (per cambiarle: sudo bash install.sh --nuovo)"
  touch $W/started; install -m 600 $SAVED $W/answers.json
fi
echo "In attesa delle scelte..."
while [[ ! -f $W/answers.json ]]; do sleep 2; done
SSID=$(ans ssid); WP=$(ans wifi_pw); HOST=$(ans vpn_host); VP=$(ans vpn_pw)
BASE=${CFG:-}; CFG=$(mktemp)
python3 - "$W/answers.json" "$BASE" "$CFG" <<'PY'
import json,sys
a=json.load(open(sys.argv[1])); c=json.load(open(sys.argv[2])) if sys.argv[2] else {}
c["modules"]=["web","dashboard","hdmi"]+a["modules"].split()
if a.get("password_hash"): c["password_hash"]=a["password_hash"]
json.dump(c,open(sys.argv[3],"w"))
PY
python3 -c 'import json,os,sys;a=json.load(open(sys.argv[1]));a.pop("password_hash",None);a["vpn_pw"]="";os.umask(0o077);json.dump(a,open("/etc/pibox/answers.json","w"))' "$W/answers.json"
rm -f "$W/answers.json"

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
chown -R pibox-web:pibox-web /var/lib/pibox
has(){ python3 -c 'import json,sys;sys.exit(sys.argv[1] not in json.load(open("/var/lib/pibox/data.json"))["modules"])' "$1"; }

step 5 "Preparo il necessario"
apt-get update
apt-get install -y nftables nginx openssl sudo

install -m 755 pibox-ctl /usr/local/sbin/pibox-ctl
install -m 755 pibox-wifi /usr/local/sbin/pibox-wifi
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
if has rete; then
  apt-get install -y --no-upgrade network-manager dnsmasq-base iw rfkill iptables
  raspi-config nonint do_wifi_country IT
  install -d /etc/NetworkManager/dnsmasq-shared.d
  { for d in doubleclick.net googlesyndication.com googleadservices.com adnxs.com taboola.com outbrain.com; do
      echo "address=/$d/0.0.0.0"; done
    echo "nftset=/youtube.com/googlevideo.com/ytimg.com/youtu.be/youtubei.googleapis.com/youtube-nocookie.com/4#inet#pibox#youtube"
    printf 'no-resolv\nserver=9.9.9.9\nserver=149.112.112.112\n'
  } >/etc/NetworkManager/dnsmasq-shared.d/pibox.conf
  if [[ -n $SSID ]]; then
    python3 -c 'import json,sys;p="/var/lib/pibox/data.json";d=json.load(open(p));w={"ssid":sys.argv[1],"pw":sys.argv[2]};d["wifi"]=w if sys.argv[3] or "wifi" not in d else d["wifi"];json.dump(d,open(p,"w"))' "$SSID" "$WP" "$NUOVO"
    /usr/local/sbin/pibox-wifi create || echo "Il Wi-Fi non è partito: controlla la pagina Wi-Fi della dashboard."
  fi
  install -d /etc/systemd/system/docker.service.d
  printf '[Service]\nExecStartPost=-/usr/local/sbin/pibox-wifi fix\n' >/etc/systemd/system/docker.service.d/pibox.conf
  systemctl daemon-reload
fi

step 40 "VPN"
if has vpn; then
  apt-get install -y openvpn easy-rsa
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
  if [[ -n $VP ]]; then printf 'vpnuser:%s\n' "$VP" | chpasswd; fi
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
fi

step 65 "Preparo il pannello di controllo"
if has web; then chown -R pibox-web /var/www/pibox; fi
if has dashboard; then
  apt-get install -y python3-flask gunicorn
  install -d /opt/pibox; install -m 644 app.py store.py terms.html /opt/pibox/
  install -m 755 pibox-android /usr/local/sbin/pibox-android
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
  for a in fail2ban unattended-upgrades vnstat wifi-repair uplink docker wifi-create wifi-join android-stop android-homedroid; do
    echo "pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-app $a" >>/etc/sudoers.d/pibox
  done
  echo "pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-docker status" >>/etc/sudoers.d/pibox
  for a in kuma jellyfin home navidrome freshrss gitea; do for c in install remove; do
    echo "pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-docker $c $a" >>/etc/sudoers.d/pibox
  done; done
  echo "pibox-web ALL=(root) NOPASSWD: /usr/local/sbin/pibox-app android *" >>/etc/sudoers.d/pibox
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
  listen 80 default_server;
  return 301 https://$host$request_uri;
}
server {
  listen 443 ssl default_server;
  ssl_certificate /etc/pibox/tls.crt;
  ssl_certificate_key /etc/pibox/tls.key;
  server_tokens off;
  client_max_body_size 2m;
  location / { proxy_pass http://127.0.0.1:5000; proxy_set_header Host $http_host; proxy_set_header X-Real-IP $remote_addr; }
  location = /android/upload { client_max_body_size 300m; proxy_read_timeout 300s; proxy_pass http://127.0.0.1:5000; proxy_set_header Host $http_host; proxy_set_header X-Real-IP $remote_addr; }
  location = /sito { return 301 /sito/; }
  location /sito/ {
    alias /var/www/pibox/;
    index index.html;
    # il sito è isolato: non può usare il tuo accesso alla dashboard
    add_header Content-Security-Policy "sandbox allow-scripts allow-forms";
  }
}
EOF
  ln -s ../sites-available/pibox-dash /etc/nginx/sites-enabled/
  {
    # alle app non viene mai passato il cookie di accesso alla dashboard
    echo 'map $http_cookie $pibox_cookie { default $http_cookie; "~^(?<prima>.*?)(?:; )?pibox_sess=[^;]*(?<dopo>.*)$" "$prima$dopo"; }'
    echo 'map $http_upgrade $pibox_conn { default upgrade; "" close; }'
    for p in 3001 8096 8123 4533 8082 3000; do
      cat <<EOF
server {
  listen 1$p ssl;
  ssl_certificate /etc/pibox/tls.crt;
  ssl_certificate_key /etc/pibox/tls.key;
  location / {
    proxy_pass http://127.0.0.1:$p;
    proxy_http_version 1.1;
    proxy_set_header Host \$http_host;
    proxy_set_header Upgrade \$http_upgrade;
    proxy_set_header Connection \$pibox_conn;
    proxy_set_header Cookie \$pibox_cookie;
    proxy_hide_header X-Frame-Options;
    proxy_hide_header Content-Security-Policy;
  }
}
EOF
    done
  } >/etc/nginx/sites-available/pibox-apps
  ln -s ../sites-available/pibox-apps /etc/nginx/sites-enabled/
  systemctl daemon-reload; systemctl enable pibox-web; systemctl restart pibox-web
  echo "Dashboard: https://$(hostname -I | awk '{print $1}')"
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

step 90 "Scarico il browser per lo schermo: può volerci più di 10 minuti"
if has hdmi && has dashboard; then
  apt-get install -y -o APT::Status-Fd=3 cage chromium 3> >(while IFS=: read -r kind _ pct _; do
      pct=${pct%%.*}; [[ $pct =~ ^[0-9]+$ ]] || continue
      if [[ $kind == dlstatus ]]; then step $((90 + pct / 25)) "Scarico il browser: $pct%"; else step $((94 + pct / 20)) "Installo il browser: $pct%"; fi
    done)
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
  systemctl daemon-reload; systemctl enable pibox-hdmi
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
# lo schermo parte per ultimo e senza attese: se ha problemi, l'installazione è già completa
if has hdmi; then systemctl restart --no-block pibox-hdmi || echo "Lo schermo partirà al riavvio."; fi

