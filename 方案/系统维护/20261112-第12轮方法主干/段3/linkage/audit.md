# 段3既有方法候选：当前联动差分审查与补齐

## 范围与结论

本次仅检查/补齐三份既有已审候选切换主法后的当前联动，不重新审数学全套，不扩大为30天全面改写。仓库只读，全部源字节固定从 `git show 16be6d8e6d231e64e1f57a0b74caa2034140d11e:<path>` 取得；内存先应用method_a、method_b、pending.fixed，再模拟装入器同文传播，避免把会被propagate自动更新的副本重复算漏项。

**发现真实漏项，已给出58操作的补充patch.json。** 这是新增联动修复草稿，须由其他非作者复核新增字段并由主控装入验收。旧数学审核签字、authorLineChecks、来源审查报告均未改。源仓库没有写入。

## 准确产物

- `patch.json`：58项rewrite/md_replace，SHA256 `dd1bf4d005b20600099f32b06177f0634b8a1642d95204efd3f52a9cae6485cf`。
- `hash-rebind-spec.json`：两项旧维护目录**活跃核答载荷内**的normativeRef/sourceSHA256；主控首轮rebind后按实际目标文件SHA生成rewrite，再重绑当前引用。
- `change_basis.json`：逐操作用途。
- `candidate-bindings.json`：精确复用三份候选的源SHA。
- `closure.json` / `check.py`：当前指针与保真核查；已实跑通过。不是数学重审或正式装入验收。

## 复用依据（按精确当前候选）

- `方案/系统维护/20261112-第12轮方法主干/待装入候选/method_a/patch.json`：`261bd236e105e58792913f006599baea3ef0fbf989e81145113c543bd37d822f`。
- `方案/系统维护/20261112-第12轮方法主干/待装入候选/method_b/patch.json`：`5e4590db9715e0aac2a7aa662719208ac65a9ac4b265d09b0271d6d770a2840f`。
- `方案/系统维护/20261112-第12轮方法主干/待装入候选/pending/patch.fixed.json`：`c00653d5e7ee7de12e0b1c83ba2ab8a8da2f8535e1974ed357cc241a14cb4872`。

具体复用：method_a 的 `规范答卷逐问审定R3.json#/answers/index-2018-micro-2:scope-3/answerMarkdown` 以及同scope的specificFramework步骤；method_b 的2019微观4两问answerMarkdown及逐层求导主线；pending.fixed 的2023微观1answerMarkdown、`任务类型与条件选法R5.json#/members/59/specificFramework/writtenAnswerOrder`、一般指数当前say/expectedResponse。补充没有再变这些已审数学结果。

## 发现与处理

1. **实际保持核答未同步**：2019保护保持活动的sourceRefs指向 `方案/系统维护/20261107-复验整合R5/复验/保护卷后18范围完整保持候选.json#/tasks/3/teacherOnlyChecks`。目录名字是历史，但这两段仍是实际发布核答，旧配方稿不会由普通propagate目录过滤更新。精确换成method_b已审两原问答案并同步orderedSteps；旧值由rewrite保留，不动审查报告。
2. **当前保持核答的包裹版文本漏传播**：R6 KEEP:01 的2018微2第3问答案附有交流后框架与小结，和原单段答案不是完全相同字符串，因此仍把配方当主线。直接复用method_a已审答案，更新该框架、小结与输出teacherCriterion；登记及登记副本对应rubric一同改为MC/凸性，不改required输出/键/分钟。
3. **2023当前步骤与新答案相矛盾**：教师索引成员59的framework.writtenAnswerOrder、实际保持核答orderedSteps与155当前候选执行框架仍AMGM，并明确不引导数。复用pending.fixed已审顺序，消除此冲突。
4. **真实收口/派生稿漏项**：W-M05-L02的summaryAfterExchange仍教“两次平方上界/对质量配方”，第16天教师实施稿同段也如此；更新成已审逐层边际路线。R11阶段收口stages/13仍AMGM，改为前面已教的每元边际条件、存在/唯一及原刻度回代，不新增学生任务。主控若已重新生成第16天同段，可略去最后一个md_replace重复操作。
5. **当前发送前核语/返回动作漏项**：固定配方一般推导actualTeaching、teacherCriterion以及方法声明，质量/广告与菜单的preDelivery、beforeFirstUse、actualPrerequisitePlacement，仍有强制旧证明。逐处改成已审同一主线；保留min配方经济含义、旧配方验算及R10AlternativePriorMethod，不按关键词清空。
6. **已备条件变化题漏项**：min(2y,z)的真实条件变化资源及两个当前路由副本仍强制AMGM。只把同一既有题改用已审边际路线，复合价格仍Py/2+Pz，原消费、V、m=0、输出与身份均不变；不新增题或修改净题。
7. **当前核答精练副本**：精练entries0/23/24是同一原问核答及框架来源，且无额外task；按已有scope顺序复用已审answerMarkdown，并重算本字段answerSHA256。不是改旧作者审核摘要。

## 传播已自动闭合的地方

菜单GUIDED-TEACH02的required、质量GUIDED-TEACH03和政府GUIDED-TEACH03核稿、一般指数G4核稿，其原字符串与候选已改的文字相同，内存模拟propagate已经同步，因此不重复写补丁。主控应保留实际propagate执行。多数重复原问答案相同字符串也已同步。

## 保留理由

- 规范答卷authorLineChecks、R2NormativeAnswerRefs/sourceNormativeRefs、R4Repair/mathPresentationRepair中的旧配方/AMGM是原审查过程及原来源身份，不改旧签字。当前发布只使用对应新answerMarkdown/教师正文，非从历史审查字段重新指定主法。
- 固定配方的“配套”经济含义不是数学配方技巧，保留；保险的严格凹平滑主法没有改，不删Jensen/加权均值证明。
- 新稿里明确“原配方仅验算”的文字、`R10AlternativePriorMethod`及histor/previous字段均保留。

## hash-rebind-spec独立用途核查

仅两项：上述活跃保持载荷 `/tasks/3/teacherOnlyChecks/0/normativeRef/sourceSHA256` 与 `/tasks/3/teacherOnlyChecks/1/normativeRef/sourceSHA256`，目标均为当前 `资料/教学备课/规范答卷逐问审定R3.json` 的最终文件SHA。这两个是当前答案引用，不是审查签名；scope分别为2019微观4第1/2问，并且已注册sourceRefs实际发布这两个teacherOnlyChecks。不得扩大binding_set去改整个历史目录，也不要递归替换旧审查报告哈希。两项spec已亲核路径及用途。

## 核查结果与限度

内存检查覆盖7课18scope的当前活动/原问与scopeRoutes指向的116条教师sourceRefs，含当前原问核答、保持、必要收口；结合106方法/执行框架当前重复字段作补漏。新增补丁再同文传播后，本批实际引用中未发现未分类的旧主法强制。所有学生题面、scope/output键、ID/分钟、旧审查内容及学习事实均与本次前态一致。`check.py`已通过，完整结果见closure.json。

此项不证明30天全部讲稿均已框架化，也不重审未改数学、未知学习效果或个人实耗。最终还须主控实际apply→propagate→rebind→仅两项精确normativeRef重绑→再rebind→admit→全部材料回放与保真验收，之后才保存。
