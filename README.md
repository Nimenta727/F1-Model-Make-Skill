# F1-Model-Make-Skill

说出赛季和车手，就能按那台车自己的设计做出 Blender 模型的 AI 技能。目前支持 2026 赛季。

- 给 AI 用：入口是 [`SKILL.md`](SKILL.md)
- 给人看：先看 [`docs/routine/`](docs/routine) 里最新的一篇，了解现状和下一步

## 安装
把整个仓库放到 AI 工具的技能目录（例如 `~/.claude/skills/f1-model-make`），或直接在仓库里使用。需要 Blender 5.2+ 和 Python 3.9+。

```
python scripts/f1.py doctor
python scripts/f1.py build demo_scratch
python scripts/f1.py preview demo_scratch
```
Blender 装在特殊位置时，设置环境变量 `F1_BLENDER` 指向 blender 可执行文件。

## 说明
- 车队标志和参考照片有商标和版权，不放在仓库里，只写了去哪找、要什么格式。
- 模型是按公开照片和规则做的估算，不是车队数据。仅供个人学习和欣赏。
