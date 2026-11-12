import json,sys
from pathlib import Path
g=json.loads(Path("方案/课堂执行/R5当前升级准入.json").read_text(encoding="utf-8-sig"))
fields=list(g["historicalBeforeR12"])
added=sys.argv[2:]
spec={"historyKey":"historicalBeforeR12","historyFields":fields,"gateFields":{k:g[k] for k in fields},"addApproved":added,"addBase":added}
Path(sys.argv[1]).write_text(json.dumps(spec,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
