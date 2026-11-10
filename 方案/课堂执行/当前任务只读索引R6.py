"""教师私用只读索引候选：不发送正文、不写状态、不执行准入或绕过保护。"""
import argparse, hashlib, json, re
from pathlib import Path
REGISTRY = "方案/课堂执行/已审课堂活动登记R5.json"
# 只批准列明的明确部署位置；恢复根不是任意同名目录的通行标记。
SYSTEM_ROOT = Path("D:/ChatGPT/831手册/带学系统")
R6_MAINTENANCE = SYSTEM_ROOT / "方案/系统维护/20261108-余量负荷与48范围整合"
RECOVERY_ROOT = R6_MAINTENANCE / "本轮恢复核验副本"
R8_MAINTENANCE = SYSTEM_ROOT / "方案/系统维护/20261109-整体容量实修R8"
R8_RECOVERY_ROOT = R8_MAINTENANCE / "本轮恢复核验副本"
def find_root(script_path):
    # 只认固定部署位置，不能越过损坏/恢复根继续找到外层正式根。
    script = Path(script_path).resolve()
    if len(script.parents) < 3:
        raise ValueError("无法确定带学系统根：索引须位于本系统的方案/课堂执行")
    root = script.parents[2]
    approved_roots = {p.resolve() for p in (SYSTEM_ROOT, R6_MAINTENANCE / "候选执行树", RECOVERY_ROOT, R8_MAINTENANCE / "候选执行树", R8_RECOVERY_ROOT)}
    if script.parent.relative_to(root).as_posix() != "方案/课堂执行" or root not in approved_roots:
        raise ValueError("拒绝读取其它目录：索引须部署在正式根、候选执行树或本轮指定恢复根")
    def local_file(rel):
        path = (root / rel).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("无法确定带学系统根：缺少本地系统身份文件，禁止回落外层目录：" + rel)
        return path
    local_file("AGENTS.md")
    local_file(REGISTRY)
    state = json.loads(local_file("系统状态.json").read_text(encoding="utf-8-sig"))
    if state.get("systemId") != "831-DIRECT-LEARNING":
        raise ValueError("系统身份不符，拒绝读取其它目录")
    if root in {RECOVERY_ROOT.resolve(), R8_RECOVERY_ROOT.resolve()}:
        runtime = json.loads(local_file("方案/课堂执行/正式课堂运行证据R5.json").read_text(encoding="utf-8-sig"))
        auth = runtime.get("authorization", {})
        if (runtime.get("formalStarted") is not False or
                any(runtime.get(k) is not None for k in ("formalStartDate", "formalEndDate", "day", "checkpoint", "recoveryActiveExecution", "actualNetMinutes")) or
                auth.get("explicitFormalStart") is not False or auth.get("grantedAfterUpgrade") is not False or
                auth.get("sourceUserMessage") is not None or runtime.get("recoveryRevision") != 0 or
                any(runtime.get(k) != {} for k in ("activeAttempts", "frozenDrafts", "completedStages", "deliveryRoundChecks", "completeBaselines", "completeTaskBaselines", "recoveryFailures", "continuationReviews", "continuations", "recoveredStageReadiness")) or
                any(runtime.get(k) != [] for k in ("formalResults", "exposureRecords")) or
                state.get("formalTeachingStarted") is not False or state.get("currentFormalDay") is not None or
                any(state.get("target", {}).get(k) is not None for k in ("startDate", "endDate"))):
            raise ValueError("本轮恢复核验副本须保持未开课的空正式状态，禁止读取带有课堂事实的副本")
    return root
ROOT = find_root(__file__)

def material_refs(material):
    kind = material.get("contentType")
    if kind == "teaching":
        return material.get("teachingDeliverySourceRefs", material.get("sourceRefs", []))
    if kind == "answer":
        return material.get("answerDeliverySourceRefs", material.get("sourceRefs", []))
    return material.get("sourceRefs", [])
def read(rel):
    path = (ROOT / rel).resolve()
    if not path.is_relative_to(ROOT.resolve()):
        raise ValueError("拒绝越出本系统读取")
    return json.loads(path.read_text(encoding="utf-8-sig"))
def pointer(value, path):
    if path in (None, ""):
        return value
    if not path.startswith("/"):
        raise ValueError("JSON指针必须以斜杠开始")
    for part in path[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value

def check_ref(ref, source_snapshots=None):
    path = (ROOT / ref["file"]).resolve()
    if not path.is_relative_to(ROOT.resolve()):
        raise ValueError("拒绝越出本系统读取")
    snapshot = None if source_snapshots is None else source_snapshots.get(path)
    if snapshot is None:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if ref.get("sha256") and digest != ref["sha256"]:
            raise ValueError("来源字节已变，请回当前准入核验：" + ref["file"])
        obj = json.loads(raw.decode("utf-8-sig"))
        if source_snapshots is not None:
            source_snapshots[path] = (digest, obj)
    else:
        digest, obj = snapshot
    if ref.get("sha256") and digest != ref["sha256"]:
        raise ValueError("来源字节已变，请回当前准入核验：" + ref["file"])
    value = pointer(obj, ref.get("jsonPointer", ""))
    if ref.get("valueSHA256"):
        serial = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if hashlib.sha256(serial.encode("utf-8")).hexdigest() != ref["valueSHA256"]:
            raise ValueError("来源局部值已变，请回当前准入核验：" + ref["file"])
    return {"file": str(path), "jsonPointer": ref.get("jsonPointer", ""), "verifiedSHA256": digest, "bodyIncluded": False}

def build(activity_id, step, audience="teacher"):
    if audience != "teacher":
        raise ValueError("这是教师私用定位器，禁止作为学生入口或材料发送器")
    registry = read(REGISTRY)
    matches = [a for a in registry["activities"] if a["activityId"] == activity_id]
    if len(matches) != 1:
        raise ValueError("当前登记中活动不存在或不唯一")
    a = matches[0]
    if step < 1 or step > len(a["stages"]):
        raise ValueError("步骤超出当前活动，禁止自动跳至下一活动")
    s = a["stages"][step - 1]
    # 同一次只读定位用同一份来源字节。下一次调用重新读取，
    # 材料实际发送仍由独立的准入路径复核。
    source_snapshots = {}
    mats = [m for m in registry["materials"] if m.get("stageId") == s["stageId"] and m.get("activityId") == activity_id]
    material_index = []
    for m in mats:
        material_index.append({k:m.get(k) for k in ("materialId", "audience", "role", "contentType", "directStudentRelease", "requiresFrozenDraft", "protection", "requiredDraftBinding")})
        material_index[-1]["sourceLocations"] = [check_ref(x, source_snapshots) for x in material_refs(m)]
    refs = [check_ref(x, source_snapshots) for x in s.get("sourceRefs", [])]
    next_stage = a["stages"][step] if step < len(a["stages"]) else None
    runtime = read("方案/课堂执行/正式课堂运行证据R5.json")
    return {
      "identity":"教师私用只读位置索引；不能发布学生材料，不能证明准入或完成",
      "authority":"仍须课堂准入核验R5.py核当前活动、实际前置、尝试/冻结/核答及保护；本工具不判approved",
      "formalStarted":runtime["formalStarted"], "formalAuthorization":runtime.get("authorization"),
      "dayIsPlannedOnly":True, "plannedDay":a["day"], "activityId":activity_id,
      "activityMinutes":a["minutes"], "step":step,
      "stage":{k:s.get(k) for k in ("stageId", "kind", "minutes", "title", "scopeIds", "learningTaskIds", "prerequisites", "occupiedMinuteRange")},
      "exactSourceLocations":refs, "registeredRoleMaterials":material_index,
      "activityRoleMap":[{
        "stageId":m.get("stageId"),"role":m.get("role"),"audience":m.get("audience"),
        "requiresFrozenDraft":m.get("requiresFrozenDraft"),"protection":m.get("protection"),
        "sourceLocations":[check_ref(x, source_snapshots) for x in material_refs(m)]
      } for m in registry["materials"] if m.get("activityId")==activity_id],
      "activityPrerequisites":a.get("prerequisites", []),
      "figureLookup":"资料/教学备课/课堂图示实际取用.json（下列只给与当前ID精确相同的登记；不按同章猜图）",
      "figureExactMatches":figure_matches(activity_id, s["stageId"], mats, registry),
      "nextPlannedStep":None if next_stage is None else {k:next_stage.get(k) for k in ("stageId", "kind", "minutes", "prerequisites")},
      "nextBoundary":"只展示计划下一步；须真实核清本段后再走原准入。活动末不自动推进；未授权正式启动不发送教学。",
      "currentResume":"若用户只说恢复试课，读系统状态learningCheckpoint，不由plannedDay启动正式课；当前4.1(a)未答不是做错。"
    }

def figure_matches(activity_id, stage_id, materials, registry):
    found = []
    for material in materials:
        instructions = material.get("figureReleaseInstructions")
        if instructions:
            index = registry["materials"].index(material)
            found.append({"file":str(ROOT / REGISTRY),
              "jsonPointer":f"/materials/{index}/figureReleaseInstructions",
              "reason":"当前材料明确图释放指针", "bodyIncluded":False})
            entries = instructions if isinstance(instructions,list) else [instructions]
            for item in entries:
                if isinstance(item,dict) and item.get("file"):
                    image_path = (ROOT / item["file"]).resolve()
                    if not image_path.is_relative_to(ROOT.resolve()):
                        raise ValueError("图路径越出本系统")
                    raw = image_path.read_bytes()
                    if item.get("sha256") and hashlib.sha256(raw).hexdigest()!=item["sha256"]:
                        raise ValueError("材料指定图字节已变")
                    found.append({"imageFile":str(image_path),"verifiedSHA256":hashlib.sha256(raw).hexdigest(),
                      "releaseCondition":item.get("release"),"reason":"当前材料明确指定；不由标题猜图","bodyIncluded":False})
    file = ROOT / "资料/教学备课/课堂图示实际取用.json"
    if not file.exists():
        return {"state":"only-explicit-material-if-no-figure-index", "matches":found}
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    # 只有当前登记确切TEACH lesson和确切FIRST target，才解析相应登记。
    lesson_id = activity_id[len("TEACH:"):] if activity_id.startswith("TEACH:") else None
    target_match = re.match(r"^R5-FIRST:([^#]+)#", stage_id)
    target = target_match.group(1) if target_match else None
    def location(path, reason):
        return {"file":str(file),"jsonPointer":path,"reason":reason,"bodyIncluded":False}
    def visit(v, path):
        if isinstance(v, dict):
            if v.get("stageId") == stage_id or v.get("activityId") == activity_id:
                found.append(location(path,"exact-stage-or-activity"))
            if lesson_id and target and v.get("lessonId") == lesson_id:
                for i,panel in enumerate(v.get("symbolPanels",[])):
                    if panel.get("target") == target:
                        found.append(location(path+"/symbolPanels/"+str(i),"exact-lesson-and-target"))
                for i,display in enumerate(v.get("displayFiles",[])):
                    instruction=display.get("stageInstruction","")
                    if re.search(r"(?<![A-Za-z0-9])"+re.escape(target)+r"(?![A-Za-z0-9])", instruction):
                        image_path=(ROOT/display["path"]).resolve()
                        if not image_path.is_relative_to(ROOT.resolve()):
                            raise ValueError("图路径越出本系统")
                        digest=hashlib.sha256(image_path.read_bytes()).hexdigest()
                        if display.get("sha256") and digest != display["sha256"]:
                            raise ValueError("目标明确指定图字节已变")
                        row=location(path+"/displayFiles/"+str(i),"精确lesson且图登记明确点名当前target")
                        row.update({"imageFile":str(image_path),"verifiedSHA256":digest,"releaseCondition":instruction})
                        found.append(row)
            for k,item in v.items():
                visit(item,path+"/"+k.replace("~","~0").replace("/","~1"))
        elif isinstance(v,list):
            for i,item in enumerate(v): visit(item,path+"/"+str(i))
    visit(data,"")
    return {"state":"explicit-material-or-exact-registration-only", "matches":found}

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activity", required=True)
    parser.add_argument("--step", type=int, required=True)
    parser.add_argument("--audience", choices=("teacher","student"), default="teacher")
    args=parser.parse_args()
    try:
        print(json.dumps(build(args.activity,args.step,args.audience),ensure_ascii=False,indent=2))
    except (ValueError,KeyError,IndexError,FileNotFoundError) as e:
        parser.exit(2,"拒绝产生定位结果："+str(e)+"\n")
