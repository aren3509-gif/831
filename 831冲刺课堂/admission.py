"""本次交付的正式准入裁决；修改裁决必须随独立验证出新版。"""

DECISION = "未准入"
REASONS = (
    "全部拟授目标的独立审查及学生端实际显示证据尚未齐备",
    "独立留出批 B 为 23/25，最终增量批 C 全部预定检查层为 6/9，未达到事前标准",
)


def require_live():
    raise RuntimeError("831 正式课保持关闭。" + "。".join(REASONS))
