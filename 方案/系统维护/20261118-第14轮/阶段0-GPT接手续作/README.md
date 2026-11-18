# 第14轮阶段0候选交接

由本会话亲自接手，依据接权提交 `2537de23e877a5ccabc08068c909c51172efe0f2`。远端与新工作区未有截图所示最终候选和审单原件。本次从已提交的 Claude 第3版和在用第1天教稿续作。上一会话完成提示保留在用户截图，正式装入目前缺少本候选的独立审单。候选文件通过两个补丁保存。正式第1天仍采用远端已安装的原续教稿。

课程范围为第1天，11个活动、61个阶段。正文实际发出字段的值变更 43 个，另同步开场白与四份原稿补核教师私注。两份既有考场版逐字核对，主文件与实际发送副本的正文一致。新增考场版0份。SymPy重算 49 组，原问最终结论更正0处。窄屏等义分行涉及18个字段和24处式子，第二次只重排其中三处。宏观核答里有一处与第11天共用，窄屏排版走第1天专用字段，第11天仍读原字段。

数学二反馈原文按只读仓库 `aren3509-gif/math2` 的 `8bf3f62adeb2dea0e13ab826249fc0f0171cde2e` 下 `进度/给831-数学二前三课次教学问题与核心原因汇总.md` 阅读。依照其中目标、必要前置、数学对象、语义、段内操作、接手、显示和事实约束核稿。

## 备课时的真实第1天

原封存335.5017分钟、63项快照。当前只读回执有62项待办。确切字段为 `正式课堂运行证据R5.json` 的 `occupiedClock.closeEvidence.pendingWork`、`completedStages`、`frozenDrafts`、`historicalFeedbackBindings`。下面的冻结稿状态结合 `手机课堂记录/D1课堂时序.md` 第13–55行核对。

| 原日表 | 状态及依据 |
|---|---|
| 1 预算 | 已完成教学和作答，A1精确原稿及已核答见 `historicalFeedbackBindings` |
| 2 正实幂 | 部分完成。T08原稿已冻结且待付费补核，见原账冻结稿及当前回执 |
| 3 首课消费选择 | 部分完成。A2、A3、B1原稿已冻结、待补核。第54行记B2跟写已发未交。B3讲、写和核答均列在当前回执 |
| 4 2018真题预览 | 未开始，当前回执含预览阶段 |
| 5 2018真题独立作答 | 未开始，原题阶段未完成，课堂时序无净题发送。独立净题按原节次保护 |
| 6 2018真题核答 | 未开始，当前回执有独立核答阶段 |
| 7 存量和流量讲解 | 未开始，当前回执列讲解 |
| 8 四项宏观目标 | 未开始，当前回执逐项列讲、写、冻结、核答 |
| 9 货币乘数 | 未开始，当前回执列阶段及核答 |
| 10 参数不等式 | 未开始，当前回执列讲、写、核答 |
| 11 同比缩放 | 未开始，当前回执列讲、写、核答 |

## 接线模拟

全部使用仓库外的隔离副本，真实运行账以SHA256核对。本次补测在第2段使用前段已付的原稿补核、按原钱包启动A2重写并保存新稿的逐项错误核答。条件深化对照使用已批准的原目录，并在两个续段走同一个原点核验及预约、诊断入口。条件深化原目录核对正文、费用和图的旧独审范围，候选仅机械重绑。本轮正文和接线另待整版独立审查。

| 指令5.3项 | 实际结果 |
|---|---|
| 1 重启口令 | 登记第1续段，重启政策和标签相符 |
| 2 已讲阶段 | 六段逐项过门，追加六条复习发送，既有事实逐项相同 |
| 3 B1补核前请求B2 | 原稿补核闸门拒绝 |
| 4 四旧稿补核后 | B2放行 |
| 5 第2天材料 | 拒绝 |
| 6 封存后第二续段 | 新口令成功，原历史指纹相同 |
| 7 未发真题的核答 | 拒绝 |
| 8 A2主动重写 | 原稿归档，走新尝试、课内计时、冻结、受助逐项核答。错稿进入原补救 |
| 9 第2续段A3补核 | 实际计时与第2续段起点相符 |
| 10 第2续段B2闸门 | 四份旧稿有欠项时仍拒绝 |
| 11 第2续段条件深化 | 两段同样判读原点、已付核答和钱包。正例可预约、开启同一诊断材料。缺原点证据时两段均拦截 |

原47项草稿复验已重跑通过。本次自核发现 A2 写完后，旧重写授权仍可放行同一次净题，已在 `request` 增加结束检查。已验证写完待冻结、已冻结、已核答三种状态均拦截重复发送，首次发题、核答和错稿补救仍通过。

| 接线函数 | 改前 | 候选 |
|---|---|---|
| `continue_day`、`archive`、`clock_check` | 仅一次续段，使用原续课政策 | 识别重启政策及当次开场证据，可接后续时段，逐段核历史封存和时钟 |
| `request`、`record_delivery` | 续课按未完清单放行，重讲无续段追加登记 | 放行规定的复习和主动重写，按当前时钟逐材料核准入后登记复习。预览复用原中性说明阶段 |
| `restart_attempt` | 已冻结稿经原事务处理，旧稿补核与新稿可能被同一检查混用 | 沿用原事务的课时分配和存稿，为本次尝试放行写作和受助核答 |
| 原稿补核 `valid_session`、`feedback_issues`、`carried_pending_resolved` | 按第1续段和当前稿检查 | 读取真实补核所在时段，重写后可由原稿、原尝试和原签字核旧补核 |
| 条件深化 `finish_original_check`、`source_check` | 第1续段才走续段处理，付费核答在当天当前时钟查找 | 任一合法续段按原钱包处理，核答证据须在同一个真实时钟里齐全 |

原稿补核和条件深化两模块还有前述历史读取改动，涉及指令5.2第7、8项所列行之外。候选保留实际差分供正式独审核对。

## 十项验收的实际结果

| 项 | 结果 |
|---|---|
| 1 手机仓库 | 隔离副本经过机械重绑和临时封签后通过。正式装入仍待独立审单。 |
| 2 接续 | 候选未通过。现行装入回执仍绑定旧 `开课简报.py` |
| 3 回放 | 隔离副本3546条逐键、逐项零差异。 |
| 4 引用 | 改前和候选均0处失配 |
| 5 学生字段 | 92个字段，原抽取器0命中、0未知容器、0错误。原题术语 GDP 出现在第1天 A0-T4 的题面、讲解、核答和小结 |
| 6 数值 | 49 组复算一致，变更字段和等义排版有逐项记录。最终数值独审待补 |
| 7 事实 | 真实运行账、原准入代码和30日配置 SHA 相同。活动、顺序、分钟、前置和旧历史保护通过 |
| 8 范围外 | 第2至30天5416个实际发送字段逐字节相同 |
| 9 取材、显示、独审 | 61段定位。在Chromium用KaTeX实渲染92字段及1开场，320、375、390、430像素均0横向溢出，各3张图均加载。正式安装读回及非作者复核待办 |
| 10 A到K | 下附61个阶段的本会话自核记录 |

规则补丁和正文接线补丁按正式安装时的提交顺序分别保存。按要求，正式安装后的摘要基准记录由当次提交触发，Claude的复核确认由其负责。下一个待备课日为第2天，须先完成本阶段正式验收。

## 分段自核

A到K在本表的改动阶段数为 A19、B19、C7、D1、E0、F7、G7、H14、I4、J39、K4。典型例子包括 A“学会写预算”改为“写出保罗题中所有付得起的买法”，B将储蓄和货币乘数各放在本题所需的账户信息之后，C/G补齐三份接手题所需的题面与交稿指令，D/F把负净出口对应的储蓄投资关系写到当前情形，H按等号分行，I/K把四份旧稿的补核放在教师私注，J以已重绑登记与逐日副本读回。E沿原法逐项重算。

| 活动/阶段与段型 | 字段位置 | A | B | C | D | E | F | G | H | I | J | K | 产物及核查 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R5-FIRST:A1#TEACH 丙 | /rounds/0/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| R5-FIRST:A1#WRITE 甲 | /rounds/0/studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交本任务全部所求与必要论证。 |
| R5-FIRST:A1#CHECK 甲 | /rounds/0/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 核对本轮全部原稿输出、依据与经济含义。 |
| TOOL:T08.base:powers#CURRENT-COMPLETE#GOAL-1-TEACH 丙 | /tasks/0/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| TOOL:T08.base:powers#CURRENT-COMPLETE#GOAL-1-WRITE 甲 | /tasks/0/studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交对应讲解目标的完整接手稿。 |
| TOOL:T08.base:powers#CURRENT-COMPLETE 甲 | /tasks/0/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 改 | 改 | 核对接手稿的结果、条件和理由。小结对应实际结论和情形。教师私注绑定原稿补核与受助记录 |
| R5-FIRST:A2#ROUND#EXPLAIN 丙 | /rounds/1/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| R5-FIRST:A2#ROUND#GUIDED-WRITE 甲 | /rounds/1/studentPrompt | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 过 | 提交对应讲解目标的完整接手稿。补足独立阅读所需对象，统一交稿动作 |
| R5-FIRST:A2#ROUND 甲 | /rounds/1/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 改 | 改 | 核对接手稿的结果、条件和理由。教师私注绑定原稿补核与受助记录 |
| R5-FIRST:A3#ROUND#EXPLAIN 丙 | /rounds/2/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置。等义分行以适配窄屏 |
| R5-FIRST:A3#ROUND#GUIDED-WRITE 甲 | /rounds/2/studentPrompt | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 过 | 提交对应讲解目标的完整接手稿。补足独立阅读所需对象，统一交稿动作 |
| R5-FIRST:A3#ROUND 甲 | /rounds/2/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 改 | 改 | 改 | 核对接手稿的结果、条件和理由。等义分行以适配窄屏。教师私注绑定原稿补核与受助记录 |
| R5-FIRST:B1#ROUND#EXPLAIN 丙 | /rounds/3/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| R5-FIRST:B1#ROUND#GUIDED-WRITE 甲 | /rounds/3/studentPrompt | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 过 | 提交对应讲解目标的完整接手稿。补足独立阅读所需对象，统一交稿动作 |
| R5-FIRST:B1#ROUND 甲 | /rounds/3/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 改 | 改 | 改 | 核对接手稿的结果、条件和理由。等义分行以适配窄屏。教师私注绑定原稿补核与受助记录 |
| R5-FIRST:B2#ROUND#EXPLAIN 丙 | /rounds/4/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| R5-FIRST:B2#ROUND#GUIDED-WRITE 甲 | /rounds/4/studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交对应讲解目标的完整接手稿。 |
| R5-FIRST:B2#ROUND 甲 | /items/0/studentText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 核对接手稿的结果、条件和理由。改成具体考试所求和真实前置 |
| R5-FIRST:B3#TEACH 甲 | /rounds/5/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| R5-FIRST:B3#WRITE 甲 | /rounds/5/studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交本任务全部所求与必要论证。 |
| R5-FIRST:B3#CHECK 甲 | /items/3/studentText、/items/4/studentText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 核对本轮全部原稿输出、依据与经济含义。改成具体考试所求和真实前置。等义分行以适配窄屏 |
| PREVIEW:index-2018-micro-1:scope-1#CURRENT-COMPLETE 乙 | /items/24/administrationText | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 只交代准备、计时和提交方式。 |
| ORIGINAL:index-2018-micro-1:early#CURRENT-COMPLETE 乙 | /items/0/dayOneCompletePrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 按2018年微观第1题指定两问独立交卷。 |
| CHECK:index-2018-micro-1:early#CURRENT-COMPLETE 乙 | /answers/index-2018-micro-1:scope-1/dayOneExamAnswer、/answers/index-2018-micro-1:scope-3/dayOneExamAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 冻结后逐项核2018年真题的七项输出。 |
| TEACH:W-A01-L09#A0-T1#EXPLAIN 甲 | /lessons/0/goals/0/teacherLanguage | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| FULL:W-A01-L09#A0-T1#WRITE 甲 | /studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交当前宏观计算或判断及依据。 |
| FULL:W-A01-L09#A0-T1#FREEZE 甲 | 登记阶段 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 固定真实最终稿、尝试和提交版本。 |
| FULL:W-A01-L09#A0-T1#CHECK 甲 | /entries/0/dayOneTeacherAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 从冻结稿逐项核对当前宏观所求。等义分行以适配窄屏 |
| FULL:W-A01-L09#A0-GUIDE#EXPLAIN 甲 | /lessons/0/goals/1/teacherLanguage | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置。等义分行以适配窄屏 |
| FULL:W-A01-L09#A0-GUIDE#WRITE 甲 | /items/22/payload | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交当前宏观计算或判断及依据。 |
| FULL:W-A01-L09#A0-GUIDE#FREEZE 甲 | 登记阶段 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 固定真实最终稿、尝试和提交版本。 |
| FULL:W-A01-L09#A0-GUIDE#CHECK 甲 | /teacherAnswer、/lessons/0/goals/1/teacherAfterAnswerSummary | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 改 | 过 | 改 | 过 | 从冻结稿逐项核对当前宏观所求。小结对应实际结论和情形。等义分行以适配窄屏 |
| FULL:W-A01-L09#A0-PRICE#EXPLAIN 甲 | /lessons/0/goals/2/teacherLanguage | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| FULL:W-A01-L09#A0-PRICE#WRITE 甲 | /studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交当前宏观计算或判断及依据。 |
| FULL:W-A01-L09#A0-PRICE#FREEZE 甲 | 登记阶段 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 固定真实最终稿、尝试和提交版本。 |
| FULL:W-A01-L09#A0-PRICE#CHECK 甲 | /teacherAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 从冻结稿逐项核对当前宏观所求。等义分行以适配窄屏 |
| FULL:W-A01-L09#A0-T4#EXPLAIN 甲 | /lessons/0/goals/3/teacherLanguage | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置。等义分行以适配窄屏 |
| FULL:W-A01-L09#A0-T4#WRITE 甲 | /items/23/payload | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交当前宏观计算或判断及依据。 |
| FULL:W-A01-L09#A0-T4#FREEZE 甲 | 登记阶段 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 固定真实最终稿、尝试和提交版本。 |
| FULL:W-A01-L09#A0-T4#CHECK 甲 | /teacherAnswer | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 从冻结稿逐项核对当前宏观所求。 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-1#EXPLAIN 甲 | /goals/4/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-1#GUIDED-WRITE 甲 | /items/51/payload/currentGuidedTask | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 过 | 提交对应讲解目标的完整接手稿。补足独立阅读所需对象，统一交稿动作 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-1 甲 | /items/15/studentText | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 核对接手稿的结果、条件和理由。 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-2#EXPLAIN 甲 | /goals/5/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置。等义分行以适配窄屏 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-2#GUIDED-WRITE 甲 | /items/52/payload/currentGuidedTask | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 过 | 提交对应讲解目标的完整接手稿。补足独立阅读所需对象，统一交稿动作 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-2 甲 | /goals/5/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 核对接手稿的结果、条件和理由。小结对应实际结论和情形 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-3#EXPLAIN 甲 | /goals/6/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置。等义分行以适配窄屏 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-3#GUIDED-WRITE 甲 | /goals/6/guidedPrompt/currentGuidedTask | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 过 | 提交对应讲解目标的完整接手稿。补足独立阅读所需对象，统一交稿动作 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-3 甲 | /goals/6/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 核对接手稿的结果、条件和理由。小结对应实际结论和情形 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-4#EXPLAIN 甲 | /goals/7/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-4#GUIDED-WRITE 甲 | /items/53/payload/currentGuidedTask | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 过 | 改 | 过 | 提交对应讲解目标的完整接手稿。补足独立阅读所需对象，统一交稿动作 |
| TEACH:W-A01-L06#R5-SAFE-TEACH-4 甲 | /goals/7/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 核对接手稿的结果、条件和理由。小结对应实际结论和情形 |
| TEACH:W-A01-L06#MONEY-MIXED-RATIOS-WRITE 甲 | /tasks/10/studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交比例变动前后各货币量和加总核验。 |
| TEACH:W-A01-L06#MONEY-MIXED-RATIOS-FREEZE 甲 | 登记阶段 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 固定真实最终稿、尝试和提交版本。 |
| TEACH:W-A01-L06#MONEY-MIXED-RATIOS-CHECK 甲 | /tasks/10/teacherAnswerForFeedback/0、/tasks/10/teacherAnswerForFeedback/1 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 逐项核两套货币加总和比例结果。等义分行以适配窄屏 |
| TOOL:T02.base:parameter#CURRENT-COMPLETE#GOAL-1-TEACH 甲 | /tasks/1/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置。等义分行以适配窄屏 |
| TOOL:T02.base:parameter#CURRENT-COMPLETE#GOAL-1-WRITE 甲 | /tasks/1/studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交对应讲解目标的完整接手稿。 |
| TOOL:T02.base:parameter#CURRENT-COMPLETE 甲 | /tasks/1/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 过 | 过 | 改 | 过 | 核对接手稿的结果、条件和理由。小结对应实际结论和情形 |
| TOOL:T08.scaling#CURRENT-COMPLETE#GOAL-1-TEACH 甲 | /tasks/15/teacherText | 改 | 改 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 理解本轮对象、条件和方法，做出可迁移的同型动作。改成具体考试所求和真实前置 |
| TOOL:T08.scaling#CURRENT-COMPLETE#GOAL-1-WRITE 甲 | /tasks/15/studentPrompt | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 过 | 提交对应讲解目标的完整接手稿。 |
| TOOL:T08.scaling#CURRENT-COMPLETE 甲 | /tasks/15/teacherAnswer | 过 | 过 | 过 | 过 | 过 | 改 | 过 | 改 | 过 | 改 | 过 | 核对接手稿的结果、条件和理由。小结对应实际结论和情形。等义分行以适配窄屏 |
