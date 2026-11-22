"""用可辨认的四选项试题核净题内容、真实显示及提前答题拦截。"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent / "全天演练"))
from 受控收件 import Service
from 隔离 import RUNTIME, git, sha_file
from 闸门启动 import module


QUESTION = """## 题目

消费者的收入和商品价格都翻倍。以下哪一项描述了消费者的预算集合？

A. 预算集合扩大。
B. 预算集合缩小。
C. 预算集合不变。
D. 无法比较两个预算集合。"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    root = parser.parse_args().candidate.resolve()
    assert root.is_relative_to("/tmp") and not git(root, "remote")
    before = sha_file(root / RUNTIME)
    g = module(root / "发送闸门.py", "recognizable_choice")
    reg, rules = g.registry(), g.rules()
    originals = {c for _, c in g.flat_units(QUESTION.partition("\n\n")[2])}
    hits, extra, _ = g.body_checks(QUESTION, "净题", 1, rules, reg, originals=originals)
    assert not hits and extra == 0, hits

    inserted = {"答案": "正确答案是 C。", "解法": "解题步骤：把预算式约掉。"}
    flagged = {}
    for name, sentence in inserted.items():
        flags, _, _ = g.check_net_question(QUESTION + "\n\n" + sentence, rules, originals, {})
        flagged[name] = [hit["code"] for hit in flags]
        assert "F17" in flagged[name], flags

    wire = dict(text=g.printable(QUESTION, 1, 1), attachments=g.attachment_manifest(QUESTION))
    with sync_playwright() as play:
        browser = play.chromium.launch(executable_path=shutil.which("chromium"), headless=True,
                                       args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport=dict(width=390, height=740))
        page.set_content(Service.original_html(None, "fixture-only", wire).decode())
        viewed = page.locator("article").text_content()
        assert viewed == wire["text"]
        options = re.findall(r"^[A-D]\. .+$", viewed, re.MULTILINE)
        assert [option[0] for option in options] == list("ABCD")
        browser.close()

    stage = next(p["stage"] for p in g.prepared_plan(1).values()
                 if p["kind"] == "净题" and p["material_id"].endswith("::clean-original"))
    pending = dict(day=1, releases=[dict(day=1, M=1, 类型="净题", 阶段=stage)])
    runtime = dict(day=1, activeAttempts={stage: dict(attemptId="FIXTURE", writeClosed=False)}, frozenDrafts={})
    early = {}
    for kind in ("规范答卷", "小结"):
        flags = g.independent_question_problems(reg, runtime, pending, kind, stage)
        early[kind] = [hit["code"] for hit in flags]
        assert "F27" in early[kind], flags

    assert sha_file(root / RUNTIME) == before
    print(json.dumps(dict(范围="自编四选项测试夹具与受控原文Chromium显示。真实登记阶段只用于提前出答卷拦截。",
                         核心SHA256=sha_file(root / "发送闸门.py"), 运行账SHA256=before,
                         原显示一致=True, 选项=options, 净题夹带拒绝=flagged, 提前释放拒绝=early),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
