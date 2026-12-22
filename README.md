<p align="center">
  <img src="docs/img/readme/hero.png" alt="Racha (racha.gg). Stop guessing why you lose. Your League of Legends coach, built from your own matches.">
</p>

<p align="center">
  <a href="https://github.com/C0z1/racha.gg/releases/latest"><img src="https://img.shields.io/badge/Download_for_Windows-free-F28DB0?style=for-the-badge&logo=windows&logoColor=white&labelColor=44203A" alt="Download for Windows, free"></a>
</p>

<p align="center">
  Guides teach you how a Challenger plays.<br>
  <b>Racha tells you what makes <i>you</i> lose</b>, and reminds you right when it matters.
</p>

<p align="center">
  <a href="https://c0z1.github.io/racha.gg/en/">Project page</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="https://c0z1.github.io/racha.gg/en/privacy.html">Privacy</a> ·
  <a href="https://c0z1.github.io/racha.gg/en/terms.html">Terms</a>
</p>

<p align="center">
  <sub>English · <a href="README.es.md">Español</a></sub>
</p>

<p align="center">
  <img src="docs/img/readme/pasos.png" alt="1. Download. 2. Open LoL. 3. Play.">
</p>

## In champ select

<p align="center">
  <img src="docs/img/readme/champ-select.webp" alt="Champion select: your record against the rival with that champion, your win rate, your deaths before level 6, your 3-rule plan and the counters">
</p>

Your record against that rival, your win rate with the champion, the estimate against them and **3 rules for that match**, taken from your own numbers. If you don't know who you're up against yet, Racha waits until your lane opponent picks.

## After the game

<p align="center">
  <img src="docs/img/readme/errores.webp" alt="To work on: the mistakes that repeat in your last 20 matches, with the exact minute for each one">
</p>

The mistakes you repeat, **with the exact minute** so you can find them in the replay, and what to try next time. No rewatching the whole match.

## Your champions

<p align="center">
  <img src="docs/img/readme/campeones.webp" alt="Champions: win rate and last 5 games for each champion, best and worst rivals, their rule and their counters">
</p>

Who you actually win with, who you struggle against and **what to watch with each champion**.

## When LoL opens

<p align="center">
  <img src="docs/img/readme/inicio.webp" alt="Home: your rule of the day, your streak, your session, your pick of the day and your win rate against your goal">
</p>

Your rule of the day, your streak, your session and **the champion that fits you best today**. In game, a discreet strip over the HUD tells you how your level compares with your rival, your minions and the objectives.

## Why Racha

| | |
|---|---|
| **Built from your matches** | No "farm more." Racha finds, for example, that *with 2 deaths or fewer from minute 14 to 25 you win 65%, and with 3 or more, 44%*. |
| **It shows up on its own** | It opens when you open LoL and changes screen with the phase: champ select, in game and end of game. Zero clicks. |
| **Fair play** | It reads what the client offers to apps and only writes your rune page when you press "Apply runes". It doesn't play for you or touch the game. |
| **Your data is yours** | Your matches live on your computer. The cloud account is optional and you delete it with a button. |

## What else it brings

- **End-of-game review**: up to 3 key moments of the match with their minute.
- **Your week**: your record against the previous week, your best champion and your worst rival.
- **Master+ builds** for every champion, and your build against the top one-tricks' builds.
- **One-click runes**: the build's page or the matchup's, when you ask for it.
- **It updates itself**, never in the middle of a match, and checks that the installer is the original one.
- **Cloud account and group table**, optional: your settings on another PC and your win rate next to your friends'.

## FAQ

<details>
<summary><b>Can I get banned for using it?</b></summary>
<br>
Racha only <b>reads</b> the information the League client itself offers to apps, the same you already see on your screen. It doesn't pick, ban, accept matches or modify the game.
</details>

<details>
<summary><b>How much does it cost?</b></summary>
<br>
It's free and open source.
</details>

<details>
<summary><b>Does it work on my server?</b></summary>
<br>
Yes: LAN, LAS, NA, EUW, KR and the rest of Riot's servers.
</details>

<details>
<summary><b>Windows says "Windows protected your PC". Is it safe?</b></summary>
<br>
That happens with new apps that don't have a digital signature yet. Click <b>More info → Run anyway</b>. The code is right here, for everyone to see.
</details>

<details>
<summary><b>What data does it save?</b></summary>
<br>
Your matches and settings live on your computer. If you enable the cloud account, it saves your Riot ID, your settings and a summary of your matches (not the full match); you delete them with a button. No MMR or ELO. Details are in the <a href="https://c0z1.github.io/racha.gg/en/privacy.html">privacy policy</a>.
</details>

<br>

<p align="center">
  <a href="https://github.com/C0z1/racha.gg/releases/latest"><img src="https://img.shields.io/badge/Download_Racha-F28DB0?style=for-the-badge&logo=windows&logoColor=white&labelColor=44203A" alt="Download Racha"></a>
</p>

---

## How it's built

Racha is made in Python. It runs a local server and shows the window with Edge in app mode; the in-game strip is drawn with Pillow. It reads from three sources: the Riot API (with your key or your access code), the client's local API (LCU) and the Live Client Data API. It only writes to the client your rune page, when you press the button. Matchup data comes from aggregated Master+ matches, without player names.

| Folder | What's in it |
|---|---|
| [`scripts/`](scripts) | The app. `companion_web.py` starts it; `web/` holds the screens. |
| [`pruebas/`](pruebas) | The automated tests; they run on every change on Windows and Ubuntu. |
| [`backend/`](backend) | The small Cloudflare server: keeps the Riot key and the accounts. |
| [`instalador/`](instalador) | How the `.exe` and the Windows installer are built. |
| [`herramientas/`](herramientas) | Development tools that don't ship with the app. |
| [`docs/`](docs) | The website, the [user guide](docs/USO.md), privacy and terms. |

```bash
python scripts/companion_web.py --demo      # the app with sample data, no client
python -m unittest discover pruebas         # tests: no network, no key, no matches
```

Internally, the app and the installer are still called HTC (their old name): changing it would break updates for people who already have it installed. PRs are welcome. [MIT](LICENSE) license.

<sub>Racha isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or registered trademarks of Riot Games, Inc.</sub>
