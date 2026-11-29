# D8 二稿独立程序复核

**退回 D8 二稿，待补正文诊断。** 上轮阻断已修复，普通整批核回会拒绝原事件散列或原提交冲突。数二 D8 还要求正文错字、编号、图序、字节不符和身份冲突逐处报出。二稿仍用信封散列的通用报错覆盖正文错字。相同批次中有其他信封错误时，报告无法指出正文也错。错条始终被拦。 [D8 清单](/workspace/831-施工/方案/系统维护/20261128-数二教训预防/预防清单.md:28) [上轮复核](/workspace/scratch/831-接手核验/gpt-rv-0072.md)

审查标识 `gpt-rv-0075`。基线 `edb9d00a330f37287f5a53f7c13cf5843b421f01`。重新计算的补丁 SHA-256 为 `5967b5e50e17750631e29fb2fbe43dad420ad7d0acf38a7e9cf044973a307a77`，在干净隔离副本通过试装与差分检查。两文件装入对象为 `03bc1db0790d119b63fe033f2e84de7a797cc20c` 和 `1f0d1178220e7759d83f374d990437c37e9dad5a`。 [固定补丁](/workspace/scratch/831-D78修复-v2/.git/d8-evidence/D8二稿.patch)

## 待修

- 经同一真实 Unix 监听复测，第 1 条正确，第 2 条整缺，第 3 条错放行号、图序、两张图的字节和预约。再只改第 3 条正文一个位置，报告逐字相同。它仍列出已核第 1 条、缺第 2 条和第 3 条的编号、图序、图字节与预约冲突，正文错字只落入「信封字节与原放行不同（正文、编号或有序附件）」。原正文此时已经由独立日志核出，可用该正文单独比对接收正文，分别登记正文与编号差异，且避免在诊断中回显课堂正文。 [独立对照](/workspace/scratch/rv0075-independent/independent-exact.log:14) [信封核对](/workspace/scratch/831-D78修复-v2/发送闸门/本地宿主/受控收件.py:187) [原事件核对](/workspace/scratch/831-D78修复-v2/发送闸门/本地宿主/受控收件.py:267)

## 已核

- 三条全齐，各自可返回带消息号、放行号、散列和 UTC 的时钟观察来源。只缺中间条时保留第 1、3 条已核。同批一缺一错覆盖缺项、错正文、错第二张图在前后两种顺序，缺呈现回执仍保留错图。旧段留库或缺席均兼容，原接管截图成功，截图改动或缺失仍与原授权冲突同时报告。 [监听回跑](/workspace/scratch/rv0075-independent/recheck.log:2)
- 第 3 条分别替换原事件散列、原提交以及两项一起替换，均明确报告相关字段、排除第 3 条并拒绝生成时钟来源。缺呈现回执仍能报告两项冲突。另核本地会话记录与独立事件不一致，并在日志夹入能力探针后复跑原提交映射。 [原授权复测](/workspace/scratch/rv0075-independent/recheck.log:18) [扩展复测](/workspace/scratch/rv0075-independent/independent-exact.log:31)
- 每个三条齐备的观察批次从独立见证查一次指定远端头并按该头取一次对象。Git trace 确认 1 次 `ls-remote --refs`、1 次 `fetch`，另有本地 `ls-remote --get-url` 预检。整批无实收时 0 次；URL 重写在发远端查询前拦截。可信日志可读却少事件时只报该条缺原事件；远端不可用或已见证头回退时列待核，保留可确认的本地缺项和错图，不签发成功结果。每次请求对比了 SQLite、会话文件和运行账原字节，见证头锚也未被观察操作改写。 [批次与来源日志](/workspace/scratch/rv0075-independent/recheck.log:23) [回退复测](/workspace/scratch/rv0075-independent/independent-exact.log:32)

## 入口和覆盖范围

- 仓外整批走真实同用户 Unix 监听的 `observe-rehearsal-clock`。正式本地宿主另用 `启动.py 启动` 起实际监听，通过 `查回投递` CLI 验证齐备、整条缺、第二图错分别得到 `delivered`、`unknown` 和明确拒绝。正式本地监听拒绝仓外演练观察操作，CLI 回执自报 `local-checkout`。 [正式本地 CLI 日志](/workspace/scratch/rv0075-independent/independent-exact.log:33)
- 所有试验只用隔离检出和裸远端、合成授权、收件行及图片/截图字节。宿主状态 11 项、留白图 5 项通过。这里的结论覆盖本地可运行路径，没有取得平台消息、平台独立回执或学生设备实际显示的证据。未改变施工分支、授课权或真实课堂记录。 [既有回归](/workspace/scratch/rv0075-independent/recheck.log:32) [扩展脚本](/workspace/scratch/rv0075-independent/check-with-extra.py)
