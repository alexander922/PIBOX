# PiBox (versione 1, da provare)

## Installazione
1. Con Raspberry Pi Imager scrivi Raspberry Pi OS Lite 64 bit e attiva SSH.
2. Collega il Pi al router con il cavo, oppure configura il Wi-Fi nell'Imager.
   Con internet via Wi-Fi, la rete filtrata richiede un secondo adattatore Wi-Fi USB.
3. Apri `index.html` e scarica `pibox.json`.
4. Copia la cartella sul Pi ed esegui `sudo ./install.sh pibox.json`.

Per ripristinare: `sudo ./install.sh pibox-backup.json` (moduli, password dashboard,
dispositivi e colore). Password Wi-Fi e VPN vengono richieste di nuovo, e le chiavi
VPN vengono rigenerate su un Pi nuovo.

## GitHub Pages
Carica questi file in un repository e attiva Pages: `index.html` diventa la pagina
di configurazione. Non caricare mai `pibox.json`, backup o file `.ovpn`.
`.gitignore` aiuta a evitarlo, ma non è una protezione di sicurezza.

## Configurazione iniziale
Web, dashboard e schermo HDMI sono sempre installati. Al primo avvio apri `https://IP-DEL-PI`,
inserisci il codice mostrato su HDMI o nel terminale e crea la password. Il sito è su https://IP-DEL-PI/sito/. Durante l'installazione l'avanzamento è su http://IP-DEL-PI:8833.

## Limiti
- La dashboard usa un certificato autofirmato: il browser mostrerà un avviso.
- Non inoltrare le porte 443 o 80 sul router se non ti serve davvero.
- Il blocco pubblicità ha solo pochi domini iniziali. Aggiungine altri in
  `/etc/NetworkManager/dnsmasq-shared.d/pibox.conf`. Non elimina le pubblicità di YouTube.
- Il blocco YouTube si aggira con VPN o DNS cifrato e può toccare altri servizi Google.
  I telefoni con MAC casuale possono risultare come nuovi dispositivi.
- Aggiorna spesso: `sudo apt update && sudo apt full-upgrade`.

## Docker
Il modulo `docker` installa Docker e Compose. Usa `sudo docker`: aggiungere un utente
al gruppo `docker` equivale a dargli i permessi di root.
Le porte 80, 443 e 5000 possono essere già usate da PiBox. Le porte pubblicate dai
container sono raggiungibili dalla rete: per limitarle usa `-p 127.0.0.1:PORTA:PORTA`.

## Comandi su Raspberry Pi OS Lite
```
sudo apt update && sudo apt install -y git
git clone https://github.com/alexander922/pibox.git
cd pibox
sudo bash install.sh
```
Senza file di configurazione, l'installer chiede tutto nel terminale.

## Schermo HDMI
Il modulo `hdmi` mostra sul monitor la stessa dashboard di `https://IP-DEL-PI`.
Serve una tastiera per inserire la password. Le modifiche compaiono sull'altro schermo
in pochi secondi. La prima installazione si fa ancora dal terminale.

## App pronte (Docker)
Nella pagina "App pronte": Uptime Kuma (porta 3001), Jellyfin (8096, film in /srv/media) e Home Assistant (8123).
Serve Docker (pagina "Extra"). Appena installi un'app, apri subito la pagina e crea il tuo account.
"Rimuovi" toglie l'app ma conserva i suoi dati.

## Installazione dal browser
Lancia `sudo bash install.sh`: il terminale mostra solo un indirizzo (https, porta 8833) e un codice.
Termini, scelte e password si inseriscono in quella pagina, che poi mostra l'avanzamento.
Questa parte sostituisce le domande nel terminale descritte sopra.
Altre app pronte: Navidrome (4533), FreshRSS (8082), Gitea (3000).
