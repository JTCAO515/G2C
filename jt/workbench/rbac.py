"""Fine-grained RBAC role definitions and capability sets for Go2China Workbench 2.0 (OW1).

All authorization checks run server-side against these closed role sets. Legacy roles
(`operator` and `reviewer`) remain supported for existing accounts and local rehearsal tests
without gaining access to production admin or content routes.
"""

from .store import Role


ROLE_LABELS: dict[Role, str] = {
    Role.ADMIN: "管理员",
    Role.OPS: "运营",
    Role.CONTENT: "内容编辑",
    Role.SUPPORT: "客服履约",
    Role.AUDITOR: "审计只读",
    Role.OPERATOR: "值班处理员（历史兼容）",
    Role.REVIEWER: "复核员（历史兼容）",
}

ROLE_DESCRIPTIONS: dict[Role, str] = {
    Role.ADMIN: "全站权限：员工账号、发布回执、热开关、外测准入、内容核实、审计日志。",
    Role.OPS: "日常运营：外测与账号池操作、门店核实与官方事实只读、开关目录只读。",
    Role.CONTENT: "内容与核实：Lio's Picks 门店核实与双人复核、官方事实保鲜看板。",
    Role.SUPPORT: "客服与排障：账号池只读与按邮箱查 ID（无停用/导出/后台写权限）。",
    Role.AUDITOR: "只读合规：审计日志、账号池列表、门店核实与导出校验、官方事实、开关目录。",
    Role.OPERATOR: "仅保留本地合成演练队列/案件/运营台兼容。",
    Role.REVIEWER: "仅保留本地合成演练队列复核与评测导出兼容。",
}

# Closed capability sets (least privilege by default).
ADMIN_ONLY = frozenset({Role.ADMIN})
AUDIT_READ_ROLES = frozenset({Role.ADMIN, Role.AUDITOR})

BETA_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR})
BETA_LOOKUP_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT})
BETA_MANAGE_ROLES = frozenset({Role.ADMIN, Role.OPS})

SWITCH_CATALOGUE_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.AUDITOR})

PICKS_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR})
PICKS_WRITE_ROLES = frozenset({Role.ADMIN, Role.CONTENT})
PICKS_EXPORT_ROLES = frozenset({Role.ADMIN, Role.CONTENT, Role.AUDITOR})

FACTS_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR})
KNOWLEDGE_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.CONTENT, Role.SUPPORT, Role.AUDITOR})
KNOWLEDGE_TRIAGE_WRITE_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.CONTENT})

DASHBOARD_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.CONTENT, Role.SUPPORT, Role.AUDITOR})

EARLY_ACCESS_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR})
EARLY_ACCESS_LOOKUP_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT})
EARLY_ACCESS_MANAGE_ROLES = frozenset({Role.ADMIN, Role.OPS})
EARLY_ACCESS_IMPORT_ROLES = frozenset({Role.ADMIN, Role.OPS})

FEEDBACK_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR})
FEEDBACK_EXPORT_ROLES = frozenset({Role.ADMIN, Role.OPS})

SWITCH_REQUEST_ROLES = frozenset({Role.ADMIN})
SWITCH_KILL_ROLES = frozenset({Role.ADMIN, Role.OPS})

CONCIERGE_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR})
CONCIERGE_WRITE_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT})

GROWTH_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR})
GROWTH_WRITE_ROLES = frozenset({Role.ADMIN, Role.OPS})

BILLING_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT, Role.AUDITOR})
BILLING_WRITE_ROLES = frozenset({Role.ADMIN, Role.OPS})
BILLING_TICKET_CREATE_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.SUPPORT})
BILLING_APPROVE_ROLES = frozenset({Role.ADMIN, Role.OPS})

# jtadmin 3.0 — Net Margin Cockpit (least privilege: SUPPORT & CONTENT excluded from P&L / bank settlement data).
MARGIN_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.AUDITOR})
MARGIN_WRITE_ROLES = frozenset({Role.ADMIN, Role.OPS})
MARGIN_SCHEDULE_ADMIN_ROLES = frozenset({Role.ADMIN})

# jtadmin 3.0 — ADR-0018 Neutral A/B Experiments (four-eyes enforced in code & PostgreSQL CHECK).
EXPERIMENT_READ_ROLES = frozenset({Role.ADMIN, Role.OPS, Role.CONTENT, Role.AUDITOR})
EXPERIMENT_PROPOSE_ROLES = frozenset({Role.ADMIN, Role.OPS})
EXPERIMENT_APPROVE_ROLES = frozenset({Role.ADMIN, Role.OPS})
EXPERIMENT_RANKING_APPROVE_ROLES = frozenset({Role.ADMIN})
EXPERIMENT_KILL_ROLES = frozenset({Role.ADMIN, Role.OPS})

# Local synthetic rehearsal routes only (hidden in production mode).
QUEUE_READ_ROLES = frozenset({Role.OPERATOR, Role.REVIEWER, Role.OPS, Role.SUPPORT})
QUEUE_REVIEW_ROLES = frozenset({Role.REVIEWER})
OPS_DEMO_ROLES = frozenset({Role.OPERATOR, Role.OPS, Role.SUPPORT})
