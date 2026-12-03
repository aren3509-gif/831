"""整段备课独审。覆盖条目取自课表阶段实际教学材料；第三位审查人不看前两位意见。"""
import re
from pathlib import Path


PROMPT="""你是独立的整段内容复核者。输入包含这个已排教师讲解阶段从登记正文逐段抽出的对照项、教材原页、真题净图及待发稿。
只为本次列出的各项核实是否足以在完整阶段接替原有教学。找出每段所需的条件、动机、示范或推导、边界、与下段的接手；
要在候选正文里找到真实承担该作用的具体文字。等价教学及已知前提可以复用，避免把可选措辞、举例或编号当必需。
对注册正文里属于教学操作/停等/不要泄露下一题的部分，核稿子是否为该操作保留位置，不能强迫把教师私有答案发给学生。
每项根据原材料自身的实际意图核查。若只教了一个小目标、漏一段必要应用、反检查或迁移边界，就标 missing，写明具体缺口。
不得把材料标题/声明‘已覆盖’或相似措辞冒充推导。不要将教材两商品例误说成三商品真题。
只返回结构化JSON。每项 id 照抄。covered 为 true 时 quote 必须是候选正文中真正支持核对结果的一段连续逐字引文。
reason 给出原段具体所需与实际教学比较。若 missing 则 quote 写空字符串。"""


def registered_units(gate,spec):
    from teacher_pipeline import canon,digest,demand
    stage=next(x for x in gate.catalog.stages(spec["block_id"]) if x["stageId"]==spec["stage_id"])
    units=[]
    for m in stage["materials"]:
        if m["contentType"]!="teaching":
            continue
        actual=gate.catalog.material(spec["block_id"],spec["stage_id"],m["materialId"])
        for original in actual["body"]:
            content=original if isinstance(original,str) else canon(original).decode()
            heading=""
            for section in re.split(r"\n\s*\n",content.strip()):
                section=section.strip()
                if not section:
                    continue
                if len(section.splitlines())==1 and section.startswith("#"):
                    heading=section
                    continue
                # Headings are context for an educational passage, never independent completion claims.
                units.append({"id":f"u{len(units)+1:03d}","material_id":m["materialId"],"heading":heading,
                              "required_source":section,"source_sha256":digest(section.encode())})
        for graphic in actual["figures"]:
            units.append({"id":f"u{len(units)+1:03d}","material_id":m["materialId"],"heading":"登记图件",
                          "required_source":graphic.get("instruction") or "按图解释经核的经济关系",
                          "source_sha256":graphic["sha256"]})
    demand(units,"本阶段缺少可复核教学正文。")
    return units


def certificate(gate,candidate_id,*,dispatch):
    from grading import collect_codex_result
    from teacher_pipeline import canon,digest,load,save,demand,nonempty,invoke
    c=gate._candidate(candidate_id)
    review=gate._review_record(candidate_id)
    demand(review["allowed"],"两位实审尚未全部签回。")
    scope=c["spec"].get("scope","subgoal")
    base={"scope":scope,"objective":c["spec"]["objective"],"first_run_id":review["first_run_id"],
          "counter_run_id":review["counter_run_id"],"whole_stage":False}
    if scope=="subgoal":
        return base
    context,pairs=gate._prepare(c["spec"])
    units=registered_units(gate,c["spec"])
    scope_hash=digest(canon(units))
    receipts=[]
    seen={c["author_id"],review["first_run_id"],review["counter_run_id"]}
    for offset in range(0,len(units),12):
        chunk=units[offset:offset+12]
        ids=[x["id"] for x in chunk]
        key=digest(canon({"candidate":candidate_id,"registered_units":scope_hash,"checking":ids}))
        receipt=gate.store/"coverage"/(key+".json")
        if not receipt.exists():
            demand(dispatch,"该整阶段尚缺独立覆盖回执。")
            packet={"request_id":key,"objective":c["spec"]["objective"],"candidate_id":candidate_id,"body":c["body"],
                    "complete_registered_stage":units,"check_these_units":chunk,"source_context":context}
            string={"type":"string"}
            row={"type":"object","properties":{"id":{"type":"string","enum":ids},"covered":{"type":"boolean"},
                 "quote":string,"reason":string},"required":["id","covered","quote","reason"],"additionalProperties":False}
            schema={"type":"object","properties":{"request_id":{"type":"string","enum":[key]},
                    "items":{"type":"array","items":row}},"required":["request_id","items"],"additionalProperties":False}
            witness=invoke(PROMPT,packet,gate._review_images(c["spec"],pairs),schema=schema)
            gate._content("runs",{"request":key,"role":"stage-coverage","witness":witness})
            result=witness["result"]
            demand(isinstance(result,dict) and result.get("request_id")==key,"整阶段审查回错对象。")
            save(receipt,canon({"candidate":candidate_id,"registered_units_sha256":scope_hash,"witness":witness}))
        rec=load(receipt)
        sid,result=collect_codex_result(rec["witness"]["events"])
        demand(rec["registered_units_sha256"]==scope_hash and rec["candidate"]==candidate_id and result.get("request_id")==key
               and sid not in seen and sid==rec["witness"]["run_id"],"整段覆盖回执未独立绑定阶段原件。")
        seen.add(sid)
        rows=result.get("items")
        demand(isinstance(rows,list) and len(rows)==len(ids) and {row.get("id") for row in rows}==set(ids),
               "整段核验返回的条目未逐项对应。")
        for row in rows:
            demand(type(row.get("covered")) is bool and nonempty(row.get("reason")) and isinstance(row.get("quote"),str)
                   and (not row["covered"] or nonempty(row["quote"]) and row["quote"] in c["body"]),
                   "整段审查没有逐字绑定承担该教学作用的正文。")
        receipts.append({"ids":ids,"run_id":sid,"receipt_sha256":digest(canon(rec)),"rows":rows})
    return {**base,"whole_stage":all(row["covered"] for item in receipts for row in item["rows"]),
            "registered_units_sha256":scope_hash,"registered_count":len(units),"receipts":receipts}
