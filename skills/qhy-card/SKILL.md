---
name: qhy-card
description: 将中文随笔、金句、演讲、产品资料、教程或周报制成可分享的单页视觉卡片。适用于“铸卡”、一图看懂、文学长卡、观点社论、海报、白板和看板，支持离线可编辑 HTML 与定比例 PNG。
---

# QHY Card · 视觉铸卡

先读一遍材料，想清楚读者离开画面后，最该记住哪一句、哪组关系，或哪个动作。让它决定文字的长短、画面重心和留白位置。用户指定的文案、比例、风格、格式优先。未指定时直接做设计判断，仅在用户想参与选风格时给少量选项。

## 从阅读目的选版式

先读 [共用审美准则](references/taste.md)，再按需要读对应的参考和骨架。骨架可改，删去没有内容依据的栏目。下表路径分别相对 references/ 和 assets/。

|读者想做什么|参考|骨架|
|---|---|---|
|慢慢读完一段话、信、随笔、诗或感言（-l）|[文学长卡](references/literary.md)|literary_template.html|
|记住一句主张、活动或封面（-p）|[海报](references/mode-poster.md)|poster_template.html|
|看懂比较、流程、产品或概念（-i）|[信息图](references/mode-infograph.md)|infograph_template.html|
|追溯访谈、演讲中的论点与取舍|[观点社论](references/editorial-thesis.md)|editorial_thesis_template.html|
|理清操作顺序、参数、验收|[蓝图手册](references/blueprint-manual.md)|blueprint_manual_template.html|
|梳理想法、手绘推演（-w）|[白板](references/mode-whiteboard.md)|whiteboard_template.html|
|查看周报、状态与进度（-r）|[流线页眉周报](references/weekly-report.md)|weekly_report_template.html|

周报默认使用 `bash scripts/new-card.sh card.html weekly`。按周报说明选蓝色或青绿色主题，保留流线页眉、重点摘要、编号章节和风险区。分享长图按正文实际高度导出，固定比例仅在用户明确要求时使用。

同一段编号文字，要求“写得动人”时按叙事节奏重写，要求“梳理观点”时保留编号映射。只有确有取舍或时序时才画相应结构。未明确用途的一般说明用信息图。

### 使用模板自带的排版

把内容填入对应占位符。普通文本转义 HTML 特殊字符，结构片段只放可信标记。没有自定义样式时清空 CUSTOM_CSS。下面的结构按需取用，删去无依据的块。主题与材料不合时替换插画和装饰。

- 信息图的 CONTENT_HTML 可依次放 small、h1、引言、重点数据和定义列表。重点数据用 `<div class="insight"><div class="figure">数值</div><div>口径与解释</div></div>`，条目用 dl 内的 dt 和 dd。
- 海报的 CONTENT_HTML 可用 header、h1、p、footer。短眉题留在左上，h1 内用 em 突出关键词。长眉题或无眉题时移除右上装饰圆。
- 白板的 CONTENT_HTML 用 h1 和 mark 标记主题。确有顺序时使用 `<ol class="flow"><li><b>起点</b>说明</li><li><strong>关键动作</strong>说明</li></ol>`，末尾可放 aside。超过四步时拆分过程或改用纵向排列。
- 文学长卡的 OPENING 和 BODY 放完整 p 段落。按需用 `<br class="wide">` 控制宽屏断句。固定画幅可用 fixed 骨架，WIDTH 和 HEIGHT 只填像素数字。

## 选视觉语言

按需从 references/ 选一份。题材含 AI 不自动使用深色科技风。优先从原文的场景、受众和情绪选色与字形。示例中的联网字体、图标和固定尺寸按本次离线与画幅要求替换。

- 发布说明 release-note-card.md，产品与性能 flat-modern.md，深色产品 dark-tech.md
- 暖色官网 claude-official.md，白色官网 google-white.md，白底汇报 white-presentation.md
- 深度报道 magazine.md，读书笔记 vintage-book.md，图解教程和避坑 blueprint-pop.md

## 制作与交付

默认交付可直接打开的单文件 HTML，文字可选择编辑。分享图、文学铸卡、固定比例海报有条件时同时交付 PNG。指定只要一种时只交付该格式。所有样式、插图和必要脚本内嵌。使用 UTF-8、viewport、系统字体回退和窄屏重排。保留来源链接时区分主动点击的链接与加载页面所需的资源。

命令从技能根目录执行，输入输出使用实际路径。

- 可用 `bash scripts/new-card.sh card.html literary` 取骨架。其他选项见脚本用法。
- 用 `bash scripts/quality-check.sh card.html` 检查基础结构和常见外部依赖。
- 导出前读 [固定画幅](references/fixed-canvas.md)，如 `python3 scripts/capture-card.py card.html card.png 9:16 --mobile`。预览可放在工作目录，仅交付成品。浏览器不可用时保留 HTML，说明未完成的检查。
- 看实际成图和窄屏效果，逐句对照原意，尤其检查最后一行和图文交界。修改后重新导出。避免把制作说明、检查结果写进卡面。
