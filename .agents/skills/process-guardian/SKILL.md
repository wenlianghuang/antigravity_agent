---
name: process-guardian
description: 監控 macOS 系統的高負載 CPU 程序，並在安全規範下清理異常程序。
---

# Skill: Process Guardian

## Description
此技能會呼叫 Python 腳本來掃描 macOS 當前 CPU 佔用率最高的前三個程序。如果發現非系統核心的異常程序且佔用率過高，將予以終止以釋放系統資源。

## Command
```bash
python3 .agents/skills/process-guardian/kill_high_cpu.py