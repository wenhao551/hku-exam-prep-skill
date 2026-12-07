# HKU 课程备考知识库与 Cheat Sheet

`hku-exam-prep` 是一个适用于 HKU MSc 课程的 Codex 技能。它把核对考试要求、整理 Obsidian 笔记、解析历年试卷和制作随考速查表的流程放在一起。可以用它从头建立一门课的备考知识库，也可以只处理一章、一份试卷或一张 Cheat Sheet。

## 可以做什么

- 开场先确认这门课是否允许带 Cheat Sheet、张数、纸张尺寸、正反面和手写或打印限制，并问清要带哪些考场物品，例如 HB 铅笔、橡皮或指定型号的计算器。
- 按课件顺序整理 Obsidian 章节笔记，保留原公式和物理页码，对公式、图表和例题页作图像核对。
- 按题号解析历年试卷，统计考点频次，并在答案和对应知识点之间建立双向链接。
- 按已核实的考试要求制作 Cheat Sheet，用历年卷逐题检查能否快速找到对应公式或答题思路。

## 在 Codex 中使用

1. 克隆本仓库，或直接在 Codex 中选择已经关联本仓库的本地文件夹作为项目目录。
2. 在新对话中调用 `$hku-exam-prep`，给出课程资料路径和这次要完成的内容。Codex 会从项目内的 `.agents/skills/` 发现技能。

示例：

> $hku-exam-prep 先核对这门课本学期的考试要求，再整理第一章的 Obsidian 笔记。课件和往年试卷在我提供的课程目录里。

## 文件与辅助检查

| 文件 | 用途 |
| --- | --- |
| [SKILL.md](.agents/skills/hku-exam-prep/SKILL.md) | 技能入口、触发条件与执行流程 |
| [通用规范](.agents/skills/hku-exam-prep/references/HKU课程备考知识库与CheatSheet通用规范.md) | 考试规格卡、章节笔记与试卷解析体例、Cheat Sheet 规则 |
| [备考知识库工具.py](.agents/skills/hku-exam-prep/scripts/备考知识库工具.py) | 可选的 Python 自检工具，提供 `audit-pdf`、`check-kb` 和 `check-cheat` |

脚本需要 Python 3.10 或更新版本及 `pypdf`。如果要渲染 PDF 页面，还需要 `pymupdf`、`pypdfium2` 或 `pdftoppm` 之一。命令示例见通用规范第七节。

## 更新

在本地仓库修改对应文件，提交并推送到 GitHub。其他电脑已克隆这个仓库时，在仓库目录运行 `git pull --ff-only` 同步。在仓库外单独安装过的技能副本也需要同步到新版。
