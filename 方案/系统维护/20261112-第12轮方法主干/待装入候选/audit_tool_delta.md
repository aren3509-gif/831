# R12装入工具缓存与审查身份参数非作者审查

审查者：GPT 子任务 method_courses_b。只读 `/workspace/831`，仅在 `/workspace/scratch/r12` 运行临时隔离测试；未运行仓库装入、重绑或Git写操作。

## 结论：通过所列差分审查

## 一、current_target_json

实际差分是把rebind_json中重复整文件JSON解析替换成 `current_target_json(f)`。

- 每次调用先读取目标实际字节并计算SHA256；只有同一路径当前SHA与缓存项相同才复用解析结果，不信mtime/大小。因此同大小覆盖、保留mtime的更新也不会复用旧值。
- 新字节先正常JSON解析成功后才写缓存；坏JSON不会把旧解析结果作为当前结果返回，文件缺失也不会回退旧缓存。
- BOM仍按utf-8-sig识别，指针值哈希仍走原walk_pointer与value_hash，没有改值序列化规则。
- 当前唯一生产调用者只读取缓存对象，不修改它。缓存对象不是重绑过程中将被原地改写的主obj；当前调用方式不存在共享可变对象污染。若将来增加会修改返回值的调用者，必须另设只读约定或复制，不能据本次批准扩大使用范围。
- 变化只是复用同字节的解析结果，不跳过实际字节读取或源SHA核对；性能收益不冒实际课堂节时。

## 二、attest-r11cond reviewer参数

- `cmd_attest_r11cond(report_rel, reviewer=...)` 与底部CLI `*args`兼容，旧单参数调用保持可运行；主控可传实际身份。
- 报告reviewer使用实参，默认改为不冒充Claude的执行端描述；没有新增“非作者审查已发生”的假批准。
- 原非哈希内容完全一致检查、旧教师桥图SHA检查、当前目录构造绑定、原R11审查依据保留，以及runtime/wholeSystem/formalClass三项false均未改。

## 三、针对性隔离测试

脚本：`/workspace/scratch/r12/test_tool_delta.py`，已实际运行通过。

覆盖：同SHA复用对象；目标实际字节变化后失效；坏JSON与缺文件报错；BOM字节变化重新解析；rebind_json读取新指针值并得到新valueSHA；显式GPT reviewer写入报告；报告仍不授运行/整版/正式课；非哈希正文变化仍拒；教师图字节变化仍拒。

测试临时根目录全部位于scratch，已自动清理。前轮CRLF56种往返检查仍适用，此次未改fmt_of/dump。

本报告只批准缓存与reviewer参数差分，不替代本轮教学内容审查、准入清单重绑及装后完整回放。
