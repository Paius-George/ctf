# CTF Challenges

*[Versiunea în română →](README.md)*
<img width="3168" height="1344" alt="image" src="https://github.com/user-attachments/assets/1def22ce-9168-4db7-87d6-81cd28f95bdc" />

This repository contains practical security challenges I developed for the [InvataCyber.ro](https://invatacyber.ro) educational platform and for the Iron Forge CTF. Each folder includes the challenge materials, a problem description, and a step-by-step write-up.

Flag formats: `InvataCyber{...}` (InvataCyber) and `T43CTF{...}` (Iron Forge CTF).

---

## Available Challenges

| Challenge | Category | Difficulty | Summary |
| --- | --- | --- | --- |
| [Blind-Sql](./InvataCyber/Blind-Sql) | Web Security | Medium | Boolean-based blind SQL injection via session cookie. |
| [Cryptography & Password Cracking](./InvataCyber/Cryptography%20&%20Password%20Cracking) | Cryptography | Easy-Medium | MD5 hash recovery and byte-level Repeating-Key XOR decryption. |
| [Open-Mic](./IronForge/Open-Mic) | Web Security | Easy | Stored XSS through an HTML attribute breakout, read by an admin bot (Iron Forge CTF). |

---

## Challenge Structure

Each challenge operates as a self-contained directory:

- **`README.md`**: Walkthrough in Romanian.
- **`README.eng.md`**: Walkthrough in English.
- **`solve.py`**: Automated solver or exploitation script.
- **Lab files**: Databases, encrypted messages, or generator scripts.

---
