"""Synthetic consumer exercises for the classroom mechanism, with no protected material."""
from datetime import date,timedelta
import hashlib

from course import REG,RUN
from journal import canonical


INITIAL="预算 24 元，两种商品价格分别是 2 元与 4 元，效用 U=xy，x,y≥0。写明预算约束、选择理由（含边界）和最优消费束。"
TRANSFER="消费资金 60 元，先保留固定的 12 元，余下才可消费。两商品单价 3 元与 6 元，效用 U=min(x,2y)，x,y≥0。写明预算约束、选择理由（含边界）和最优消费束。"
KEY="可行域 x,y≥0 且 2x+4y≤24。内部最优用尽预算；无正效用的边界与正效用内点比较。代入 y=6-x/2，得到严格凹的 xy=6x-x²/2，一阶导数 6-x 为 0。故 x=6、y=3。均衡边际条件、配方法、均值不等式等合法路线均可。"
TRANSFER_KEY="可用预算 60-12=48，3x+6y≤48。有效最优配比 x=2y；有剩余单品不能增加最小项，或证明 min(x,2y)≤(x+2y)/2≤8，由 x=8,y=4 达到。任一商品为零效用为零。"
LECTURE=r"""用 (U=xy) 代表消费两种东西的同时满足感。只要两种都为正，多买任意一种会提高效用。若一种等于零，乘积也是零。先确认可消费的总额，再写价格乘数量之和不能超过它。暂时从预算线上解出第二种数量；把它放回效用，检查这个只剩一个变量的式子在哪儿最大，最后代回并检查边界。"""
DEMO=r"""示范：预算18元，甲1元、乙3元。正消费时把钱用完，预算线上 (y=(18-x)/3)，可行范围 (0le xle18)。代入得 (U=(18x-x^2)/3=(81-(x-9)^2)/3)。平方最小为0，故 (x=9)；代回 (y=3)。两端乘积为0而这里乘积为27，所以选内点。接下来换价格和总额，请自己说明何时可以取预算等号。"""
REPAIR=r"""改读预算：先用价格乘数量。把便宜商品的数量乘贵商品单价，会写错约束。边界的效用要代回比较。若有固定额必须留存，从总额扣一次；题目已给净额时直接用净额。举例，若有40元，必须保留10元，单价2元的甲与5元的乙的总支出至多30元。买5件甲花10元，余20元买乙，能买 (20/5=4) 件。这里是检查一组可行量；效用最大化还需在全部可行量中比较。"""
BASELINE="TEST-消费束"
OUTPUTS=["预算", "选择理由", "消费束"]


def assemble(source):
    def put(name,value):
        target=source/name
        target.parent.mkdir(parents=True,exist_ok=True)
        raw=canonical(value).encode()
        target.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    doc={"lecture":LECTURE,"demonstration":DEMO,"repair":REPAIR,
         "initial":INITIAL,"key":KEY,"transfer":TRANSFER,"transfer_key":TRANSFER_KEY}
    signature=put("case.json",doc)
    acts=[]
    mats=[]
    stages={}

    def stage(block, label, kind, task, field, content, prior=(), freeze=None):
        identity=block+"-"+label
        stage={"stageId":identity,"kind":kind,"minutes":5,"learningTaskIds":[task] if task else [],
               "prerequisites":[{"stageId":k} for k in prior]}
        if "write" in kind:
            stage["freezeMilestoneId"]=identity+"#END-FROZEN"
        stages.setdefault(block,[]).append(stage)
        material={"activityId":"ACT-"+block,"stageId":identity,"materialId":identity+"-M",
                  "contentType":content,"audience":"teacher" if content=="answer" else "student","role":content,
                  "directStudentRelease":content!="answer",
                  "sourceRefs":[{"file":"case.json","sha256":signature,"jsonPointer":"/"+field}]}
        if freeze:
            material["requiresFrozenDraft"]=freeze+"#END-FROZEN"
        mats.append(material)
        return identity

    block="consumer"
    l=stage(block,"explain","teach-demonstrate",None,"lecture","teaching")
    d=stage(block,"demo","teach-demonstrate",None,"demonstration","teaching",(l,))
    stage(block,"repair","teach-demonstrate",None,"repair","teaching",(d,))
    for b,t,k,w,c,p in [(block,BASELINE,"complete-learning-task-write","initial","key",(l,d)),
                         ("retention",BASELINE,"complete-retention-write","initial","key",()),
                         ("transfer",BASELINE,"complete-condition-variant-write","transfer","transfer_key",())]:
        write=stage(b,"write",k,t,w,"netQuestion",p)
        stage(b,"check","full-output-feedback",t,c,"answer",(write,),freeze=write)
    stages["next-topic"]=[{"stageId":"next-reading","kind":"preview","minutes":5,"prerequisites":[]}]
    stages["other-course"]=[{"stageId":"other-reading","kind":"preview","minutes":5,"prerequisites":[]}]
    for block,items in stages.items():
        acts.append({"activityId":"ACT-"+block,"stages":items})
    bindings={"case.json":signature,
              REG:put(REG,{"activities":acts,"materials":mats,"scopeRoutes":[],
                           "learningTasks":[{"taskId":BASELINE,"outputKeys":OUTPUTS}]}),
              RUN:put(RUN,{"frozenDrafts":{}})}
    days=[]
    def active(identity,role="teaching",minutes=40,**extra):
        return {"id":identity,"title":identity,"role":role,"minutes":minutes,"effectiveMinutes":minutes,**extra}
    for i in range(16):
        current=(date(2026,12,4)+timedelta(days=i)).isoformat()
        paper={13:2019,14:2023}.get(i)
        blocks=[active("ordinary-"+str(i),"practice",20)]
        if i==0:
            blocks.append(active("consumer",activity="ACT-consumer"))
            blocks.append(active("other-course",activity="ACT-other-course",minutes=35))
        if i==1:
            blocks[0].update(role="repair",focusMode="repair")
            blocks.append(active("makeup-1","repair",45,focusMode="repair"))
        if i==2:
            blocks.extend([active("retention","retest",30,activity="ACT-retention"),
                           active("transfer","practice",30,activity="ACT-transfer"),
                           active("next-topic",activity="ACT-next-topic",prerequisites={"ACT-transfer":0})])
        if i==3:
            blocks.append(active("makeup-2","repair",40,focusMode="repair"))
        if paper:
            blocks.append(active("paper-"+str(paper),"mock",180,year=paper))
        blocks.extend([active("paid-practice-"+str(i),"practice",480-sum(x["effectiveMinutes"] for x in blocks)),
                       active("break-"+str(i),"break",0)])
        days.append({"day":i+1,"date":current,"kind":"mock" if paper else "study","year":paper,
                     "minutes":480,"effectiveMinutes":480,"blocks":blocks,"theme":"合成验收"})
    return {"version":"831-mechanism-fixture-v1","clockPolicy":{"basis":"confirmed-student-work"},
            "examDate":"2026-12-20","days":days,"sources":bindings}
