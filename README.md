![TMT Marzban Config Manager](docs/cover.png)

<p align="center"><b>English</b> | <a href="./README_fa.md">فارسی</a></p>

# TMT Marzban Config Manager

TMTbot is a Telegram bot for the admins of a [Marzban](https://github.com/Gozargah/Marzban) panel. Create, renew, stop and check users, and see the usage of every node and user as a picture, without opening the panel.

## Features

**Users**
- Send a username, only its number, or a subscription link to see a user: status, data, time, last online, app.
- Renew with one message. New data is added to what is left, and the usage is reset.
- Renew many users at once, one per line.
- Stop and resume a user, reset the usage, get the QR code and link, or delete the user.

**Creating users**
- One user or many, manually or from a template (data, time and inbounds).
- Users start as on hold: the time begins with the first connection.
- For many users, the bot can check which usernames are taken and fill the free ones.
- Force stop ends a running bulk create at once.

**Usage pictures**
- Total, average, peak, a chart over time and the share of each node, for all nodes or for one user.
- From 1 hour to 6 months, today, yesterday, or a custom range from a Jalali calendar, for whole days or exact hours.

**Nodes**
- See the status, reconnect, activate or disable a node, and set its usage coefficient.
- Monitoring tells the admins when a node goes down.

**More**
- More than one admin. Each admin works separately.
- Persian and Arabic digits are accepted everywhere.
- Search for similar usernames, and make a QR code of any text.

![Usage picture with sample data](docs/usage.png)

## Install

You need an Ubuntu server, root access, and:

| Question | Answer |
|---|---|
| Name | any name |
| Chat ID | your numeric Telegram ID. For more than one admin: `123,2442` |
| Bot token | from [@BotFather](https://t.me/BotFather) |
| Panel username and password | a sudo admin of the panel |
| Panel domain | like `sub.domain.com:2087`, without `https://` |

```bash
wget -O TMTbot.sh https://raw.githubusercontent.com/mohammadsharifi73/TMT-Marzban-Config-Manager/main/TMTbot.sh && sudo bash TMTbot.sh
```

The bot is installed in `/TMTbot` and starts again after a reboot. If it is already installed, the old folder is kept beside the new one as `/TMTbot.old-...`.

> [!WARNING]
> `TMTbot.db` holds the bot token and the panel password. Do not share it.

### Update

```bash
cd /TMTbot && sudo git pull && sudo bash restart.sh
```

The log is in `/TMTbot/nohup.out`.

## Guide

### User page

Send `user12`, `12` or a subscription link on the home page.

| Button | What it does |
|---|---|
| Edit Data | adds data to what is left and resets the usage |
| Edit Time | sets new days from now |
| Edit Data & Time | both, like `20 30` for 20 GB and 30 days |
| Usage | the usage picture of this user |
| Update | reads the user again |
| Stop / Resume | disables or enables a user who still has data and time |
| QRcode | sends the QR code and the link |
| Reset Usage | sets the usage to zero, after a confirmation |
| DELETE | deletes the user, after a confirmation |

- 100 GB with 80 GB used, plus 20 GB, gives 40 GB. If the usage is over the limit, only the new data counts.
- Users with a limit of exactly 0.5 GB or 2 GB are treated as test accounts: new data replaces the old limit.
- A user on hold stays on hold after a renewal.

### Edit Users

One user per line: number, data in GB, days. All lines are checked before the first change.

```
12 20 30
13 50 60
```

### Create User

Choose a template or **Manual**, then the first username and how many users you want. For more than one user, the bot asks whether to check the users list first:

- **Yes:** starts from your username, skips the taken ones and goes on until your number is complete. After 5 failures in a row it stops.
- **No:** counts up from the next number and reports the ones that already exist.

Press **⛔️ Force stop** or send `/stop` to end it.

### Usage

Marzban saves the usage once per UTC hour. In Tehran these hours start at half past, so the hours of a custom range do too. Ranges from 1 to 12 hours also include the hour that is not finished yet. The picture shows the exact range.

Marzban deletes the history of a user when the usage is reset, so the picture of a user starts again after each reset or renewal of data.

### Templates

A template has a name (only English letters), data in GB, days and inbounds. Templates appear in **Create User**.

### Nodes and Monitoring

**Nodes** lists the nodes of the panel. **Monitoring** checks them every few seconds. After an error it waits for the error timer before the next message, so you do not get the same message again and again.

## License

[AGPL-3.0](LICENSE). TMTbot is a modified version of [Holderbot](https://github.com/erfjab/holderbot) by erfjab and its contributors, changed by mohammadsharifi73 since March 2024.
