---
name: journal-podcast
description: （相容層）The Journal. — 等同 podcast-summary --feed journal
---

# Skill: The Journal.（相容層）

此 skill 為 **podcast-summary** 的相容入口，實際邏輯在 `../podcast-summary/`。

```bash
python3 .agents/skills/journal-podcast/process_episode.py --latest
# 等同
python3 .agents/skills/podcast-summary/process_episode.py --feed journal --latest
```

請優先使用 [podcast-summary](../podcast-summary/SKILL.md) 與 `/journal`、`/pivot` chat 指令。
