"""从实际核、取入口逐类测审单数。审单验真用仓外计数夹具。"""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "全天演练"))
from 隔离 import RUNTIME, git, sha_file
from 闸门启动 import module


LIVE = ("昨日改进", "续段开场", "读题核对", "核答反馈", "纯判定", "得分率", "答疑", "重讲", "补救",
        "读题快练", "专练", "周复盘", "收口", "事务")
SEALED = ("开场", "讲解", "接手题", "净题", "规范答卷", "小结", "核答材料", "补救")
ANSWER = "我选了第二件商品。"
GOLD = {"payloadSHA256": "TEST-ONLY-ECONOMICS"}
STAGE = "TEST-ONLY-STAGE"


def call(g, *args):
    with redirect_stdout(io.StringIO()) as capture:
        status = g.main(list(args))
    return status, capture.getvalue().strip()


def exercise(g, root, rules, registry):
    git(root, "init", "--quiet")
    gate_folder = root / "发送闸门"
    live_dir = gate_folder / "会话/草稿/第01天"
    seal_path = gate_folder / "备课/第01天/封存清单.json"
    live_dir.mkdir(parents=True)
    seal_path.parent.mkdir(parents=True)
    releases = []
    expected_calls = []
    observed_calls = []
    current = {"day": 1, "side": "GPT", "state": "open", "releases": []}
    answering = False

    def release(_session, kind, stage, body, path, sha, source, reviews, rules, extra):
        releases.append((kind, len(reviews)))
        return 1, {}

    def check_count(path, raw, body, kind, needed, side, sealed, **kwargs):
        observed_calls.append((kind, needed, side, sealed))
        return actual_reviews(path, raw, body, kind, needed, side, sealed, **kwargs)

    def mechanical(body, kind, day, rules, reg, material=None, answer='', answering=False, *args, **kwargs):
        if kind == "事务":
            return g.check_transaction(body, answering, rules, []), 0, {}
        if kind == "纯判定":
            return g.check_pure_verdict(body, answer, rules), 0, {}
        return [], 0, {}

    def sign_projection(path, row, packet, side, numbered):
        return dict(file=g.rel(path), sha256=sha_file(path), principal=row["测试身份"], runId=row["测试运行"],
                    challengeId=row["测试挑战"], 审查序号=row["审查序号"]), []

    def draft(path, kind, body):
        path.write_text(f"---\n类型：{kind}\n阶段：{STAGE}\n写稿人：仓外测试\n---\n{body}")

    def reports(path, count):
        for old in path.parent.glob(path.stem + ".审查-*.json"):
            old.unlink()
        rows, archives = [], {}
        for number in range(1, count + 1):
            report_path = path.with_suffix(f".审查-{number}.json")
            report = dict(审查序号=number, 测试身份=f"夹具身份-{number}", 测试运行=f"夹具运行-{number}",
                          测试挑战=f"夹具挑战-{number}", 审查端="GPT")
            report_path.write_text(json.dumps(report, ensure_ascii=False))
            rows.append(sign_projection(report_path, report, {}, "GPT", count == 2)[0])
            archives[g.rel(report_path)] = g.encode_review_packet(dict(草稿=g.rel(path), 草稿SHA256=sha_file(path),
                正文=g.read_draft(path)[3], 写稿人="仓外测试", 正文有序附件=[]))
        return rows, archives

    def expect_failure(args, phrase):
        before = len(releases)
        status, output = call(g, *args)
        assert status == 1 and phrase in output and len(releases) == before, (args, phrase, output)

    def expect_release(args, kind, count):
        before = len(releases)
        status, output = call(g, *args)
        assert status == 0 and releases[before:] == [(kind, count)], (args, output, releases[before:])

    actual_reviews = g.reviews_for
    # 逐项审查验真另由课前双签和第23条覆盖。此处重复使用真实审单计数与匹配器。
    overrides = dict(ROOT=root, G=gate_folder, PREP=seal_path.parent.parent, SESS=live_dir.parent.parent,
        rules=lambda:rules, registry=lambda:registry, runtime=lambda:{}, receipt_now=lambda:{},
        verify_capability=lambda *_:None, remote_session=lambda *_,**__:None,
        head_rules_differ=lambda:False, answering_now=lambda *_:answering, progress_check=lambda *_:[],
        day_admitted_texts=lambda *_,**__:[], admitted_equal=lambda *_,**__:[],
        resolve_student_answer=lambda *_:(ANSWER,[]),
        score_rate_before_answer=lambda *_:[], restart_review_allowed=lambda *_:False,
        daily_report_analysis=lambda *_:'', daily_analysis_issues=lambda *_:([], '无待改项。'),
        supplementary_reviews_missing=lambda *_:[],
        body_checks=mechanical, economics_evidence=lambda *_:GOLD, economics_local=lambda *_:{'失败':[]},
        verify_review_file=sign_projection, make_packet=lambda *_:{}, reviews_for=check_count, do_release=release)
    if hasattr(g, 'lesson_metadata'):
        # 这组自编稿没有登记分段，只试用正常入口的审单数量。
        overrides['lesson_metadata'] = lambda *_, **__: ({}, [])
    # 冻结/封存核答本身由第15/16条另跑，这里只替换其数据检索。
    ident = ("测试冻结稿", None, None, STAGE, STAGE)

    def drafts(*args, **kwargs):
        if "drafts" in kwargs:
            kwargs["drafts"][ident] = {"actualDraft": ANSWER}
        return [ident]

    overrides.update(submission_index=drafts, stage_frozen_keys=lambda *_:{ident[0]},
                     answer_release_problems=lambda *_:[], assessment_scope=lambda *_:{},
                     binding_fields=lambda *_:{}, submission_events=lambda *_:({}, {}, {ident:{}}, []))
    # 不修改任何真实检出；让 Git 读取实际提交的隔离清单及其文件。
    with patch.multiple(g,**overrides):
        live = []
        for kind in LIVE:
            current["state"] = "日结中" if kind == "收口" else "open"
            g.save_session(current)
            path = live_dir / f"{kind}.md"
            body = ({"事务":"收到。", "纯判定":f"【核答】\n①〈{ANSWER}〉：对",
                     "收口":"### 给GPT的改进指令\n无待改项。\n\n### 今晚复习卡\n按已学范围复习。",
                     "读题快练":"\n".join(rules["读题快练标准句"])}).get(kind, "这是隔离的课堂消息。")
            draft(path, kind, body)
            args = ("核", str(path))
            count = 0 if kind in ("事务", "纯判定") else 1
            if count:
                expect_failure(args, "需要 1 份")
                reports(path, count)
                expected_calls.extend([(kind,count,"GPT",False)]*2)
            expect_release(args,kind,count)
            live.append(dict(类型=kind,实际审单=count,缺件拒绝=bool(count)))

        current["state"] = "open"
        g.save_session(current)
        expect_failure(("核", str(live_dir / "收口.md")), "收口须先进入本次日结")
        for kind in (*[t for t in SEALED if t not in LIVE], "接手报告", "框架", "深化"):
            path = live_dir / f"不能直接核-{kind}.md"
            draft(path,kind,"这里是隔离的新稿。")
            expect_failure(("核", str(path)), "只收当场写的类型")

        path = live_dir / "免审保护.md"
        for answering in (False, True):
            for body in ("", "。！？", "收到。先给出答案。"):
                draft(path,"事务",body)
                expect_failure(("核",str(path)), "F19")
            draft(path,"事务","收到。")
            expect_release(("核",str(path)),"事务",0)
        draft(path,"纯判定",f"【核答】\n①〈{ANSWER}〉：对，所以可以先求单位价格。")
        expect_failure(("核",str(path)), "F20")

        prep = []
        for kind in SEALED:
            path = seal_path.parent / f"{kind}.md"
            draft(path,kind,"这是隔离的已备课消息。")
            for count in (0,1,2):
                rows, archives = reports(path,count)
                item = dict(序号=1,草稿=g.rel(path),阶段=STAGE,类型=kind,来源="隔离登记",
                            草稿SHA256=sha_file(path),审查=rows,原签审查包=archives,经济学核验=GOLD)
                seal_path.write_text(json.dumps(dict(items=[item]),ensure_ascii=False))
                git(root,"add","--all")
                git(root,"-c","user.name=831 local review test","-c","user.email=test@example.invalid",
                    "commit","--quiet","-m","只供计数的仓外清单")
                args=("取","--序号","1")
                expected_calls.append((kind,2,"GPT" if count else None,True))
                if count<2:
                    expect_failure(args,"需要 2 份")
                else:
                    expect_release(args,kind,2)
            prep.append(dict(类型=kind,实际审单=2,零份及一份均拒绝=True))

        assert expected_calls==observed_calls, (expected_calls,observed_calls)
    return live,prep


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate",type=Path)
    source=parser.parse_args().candidate.resolve()
    assert source.is_relative_to("/tmp") and not git(source,"remote")
    g=module(source/"发送闸门.py","review_count_matrix")
    assert LIVE==g.ONSPOT_TYPES and SEALED==g.SEALED_TYPES
    before=sha_file(source/RUNTIME)
    with TemporaryDirectory(prefix="831-review-count-") as tmp:
        live,prep=exercise(g,Path(tmp),g.rules(),g.registry())
    assert sha_file(source/RUNTIME)==before
    print(json.dumps(dict(测试范围="正常核与取；真实审单计数与回比；审单验真、准入、非专项正文规则与投递边界为仓外夹具。",
        核心SHA256=sha_file(source/"发送闸门.py"), 规则SHA256=sha_file(source/"发送闸门/规则.json"),
        运行账SHA256=before, 当场=live, 封存=prep, 自动接手报告="正常开课生成且核拒收手写稿，代码调用审单数0",
        普通上课状态收口拒绝=True, 事务空稿与夹讲解均拒=True, 纯判定夹推理拒=True),ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
