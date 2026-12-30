#!/bin/bash
# Installs TMTbot in /TMTbot on an Ubuntu server.

if [ "$(id -u)" != 0 ]; then
    echo "Please run this script as root."
    exit 1
fi

apt-get update
apt-get install -y build-essential python3 python3-dev python3-pip python3-venv libsqlite3-dev libjpeg-dev sqlite3 git cron || exit 1

for part in monitoring TMTbot expired limiteder; do
    pkill -xf "python3 $part.py"
done

# an older installation is kept, because its database is inside
if [ -d /TMTbot ]; then
    old="/TMTbot.old-$(date +%Y%m%d-%H%M%S)"
    echo "TMTbot is already installed. The old folder is moved to $old"
    mv /TMTbot "$old" || exit 1
fi

git clone -b main https://github.com/mohammadsharifi73/TMT-Marzban-Config-Manager.git /TMTbot || exit 1
cd /TMTbot || exit 1

python3 -m venv venv && source venv/bin/activate || exit 1
pip install -U pyrogram tgcrypto requests Pillow qrcode[pil] persiantools pytz python-dateutil pysqlite3 cdifflib reportlab || exit 1

read -p "Please enter name (nickname) : " name
while true; do
  read -p "Please enter telegram chatid (for more than one admin: 123,2442) : " chatids || exit 1
  chatids="${chatids//[[:space:]]/}"
  [[ "$chatids" =~ ^[0-9]+(,[0-9]+)*$ ]] && break
  echo "Only numbers, separated by a comma. Try again."
done
IFS=',' read -ra admins <<< "$chatids"
chatid="${admins[0]}"
read -p "Please enter telegram bot token: " token
read -p "Please enter panel sudo username : " user
read -p "Please enter panel sudo password : " password
read -p "Please enter panel domain (like: sub.domain.com:port) : " domain

users_sql=""
for admin in "${admins[@]}"; do
  users_sql+="INSERT OR IGNORE INTO users (chatid, role, name, username, password, domain, step) VALUES ('$admin', 'boss', '$name', '$user', '$password', '$domain', 'None');"$'\n'
done

sqlite3 TMTbot.db <<EOF
CREATE TABLE bot
    (chatid INTEGER PRIMARY KEY,
     token TEXT);

CREATE TABLE monitoring
    (chatid INTEGER PRIMARY KEY,
     status TEXT,
     check_normal INTEGER,
     check_error INTEGER);

CREATE TABLE templates
    (name TEXT PRIMARY KEY,
     data INTEGER,
     date INTEGER,
     proxies TEXT,
     inbounds TEXT);

CREATE TABLE users
    (chatid INTEGER PRIMARY KEY,
     role TEXT,
     name TEXT,
     username TEXT,
     password TEXT,
     domain TEXT,
     step TEXT);

CREATE TABLE IF NOT EXISTS messages
    (chatid INTEGER PRIMARY KEY,
    status TEXT);

INSERT INTO messages (chatid, status) VALUES ('$chatid', 'off');
$users_sql
INSERT INTO monitoring (chatid, status, check_normal, check_error) VALUES ('$chatid', 'on', '10', '100');
INSERT INTO bot (chatid, token) VALUES ("$chatid", "$token");
EOF

chmod 600 TMTbot.db
chmod +x restart.sh
cronjob="@reboot sleep 20 && /bin/bash /TMTbot/restart.sh"
if ! crontab -l 2>/dev/null | grep -Fq "$cronjob"; then
  (crontab -l 2>/dev/null; echo "$cronjob") | crontab -
fi

/bin/bash /TMTbot/restart.sh
echo "TMTbot is running!"
