# 纯显示分式显式分组：非作者限定审查

## 结论

**本批21个当前字段的显示归一补丁通过。** 审查仅覆盖此处build.py及实际proof/patch精确字节，不重审原数学，不批准对任意TeX或历史原稿批量转换。没有写源仓库。

精确绑定：
- build.py SHA256：`052403a77a0c0d5204b0f8c62ac409e95797b227420f907596af5153f0ecedc9`
- proof.json SHA256：`a99c03fe9a4f5e6cfe355d361c2b226487fa91ef43cb7b9e7d45465c59365913`
- patch.json SHA256：`1834067d5c540db3000b79643c4cdd7a8828a53bf7baae8c159ee63798f65ac9`

## 算法亲核

1. 正则只匹配完整命令frac，不把fraction、tfrac、dfrac等命令混入。
2. atom分别识别原有花括号组、反斜杠命令token、普通单字符token；平衡嵌套括号，并跳过转义花括号。
3. 原已分组参数保持其内容；单token参数加显式花括号；嵌套frac递归同样处理。缺参数、未闭合组及不适合安全分组的下划线/指数起点直接报错。
4. transform只在选定的当前JSON字段内工作；历史及旧审核字段有跳过保护。本次proof的21处均是teacherText/teacherAnswer、当前say/expectedResponse或answerMarkdown，不是studentPrompt/givenConditions/原问净题、阶段或分钟。
5. 该工具不是完整TeX解析器（如百分号注释、任意自定义宏的展开不在保证范围）。本批实际字符串经下列逐项独立核查，无这类未处理语法导致的参数变化。

## 独立隔离样例

非作者另写 `independent_check.py`，没有调用作者atom来构造预期结果。16个手定期望样例涵盖：双单字符、单边已分组、空白分隔、希腊命令token、后续数字不被吞入、指数内frac、嵌套frac、多重已有组、转义花括号、命令名前缀不匹配、中文前后文和换行、escaped百分号和控制空格。5个缺参数/不安全参数样例均停止。归一后再次归一保持不变。

## 全部proof亲核与独立证据

已检查全部21条proof及其对应patch，当前源指针值逐项仍等于proof.old。用独立token识别器构造frac参数树（不调用作者atom/group_fracs），原值与新值的参数树及周围文字逐项相等。所有参数token、符号、指数、下标、数字和其他正文均保持。

另对每一个差分片段检查，390个差分片段只包含花括号或TeX参数之间可忽略的空白；其中52个片段含这种参数分隔空白。**实际效果除显式花括号外，也会收拢frac参数之间原有空格/换行**，例如已分组分子与分母之间的换行；这是TeX忽略的参数间隔，没有改文字/数学token，不能描述成“逐字符只插入花括号”。参数组内部和命令之外的正文未被改写。

未改历史、原题、学习事实或旧审查签字。`independent-proof.json`保存检查结论与精确SHA；主控仍须按原流程apply/propagate/rebind和实际装后核验，显示归一通过不代替教学准入。
