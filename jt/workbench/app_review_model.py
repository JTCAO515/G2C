"""Local rehearsal only. A new scope starts with no transferable evidence."""

import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from uuid import uuid4

from fastapi import HTTPException

from .app_review_sources import Materials


SECTIONS = {
    "overview": "总览与 JT 待办", "markets": "版本与地区", "products": "商品与权益",
    "store": "商店与素材", "privacy": "隐私与资质", "mail": "审核与来信",
    "tests": "验收证据", "release": "放行与回执", "history": "历史",
}
# A practice sample, never a substitute for the live ASC territory list.
BASE = {"CN": "中国大陆", "FR": "法国", "DE": "德国", "US": "美国"}
MORE = {
    "AT": "奥地利", "BE": "比利时", "BG": "保加利亚", "HR": "克罗地亚", "CY": "塞浦路斯",
    "CZ": "捷克", "DK": "丹麦", "EE": "爱沙尼亚", "FI": "芬兰", "GR": "希腊", "HU": "匈牙利",
    "IE": "爱尔兰", "IT": "意大利", "LV": "拉脱维亚", "LT": "立陶宛", "LU": "卢森堡",
    "MT": "马耳他", "NL": "荷兰", "PL": "波兰", "PT": "葡萄牙", "RO": "罗马尼亚",
    "SK": "斯洛伐克", "SI": "斯洛文尼亚", "ES": "西班牙", "SE": "瑞典",
}
MARKETS = BASE | MORE | {"GB": "英国", "JP": "日本", "SG": "新加坡", "AU": "澳大利亚", "CA": "加拿大"}
SAMPLES = {"small": BASE, "extended": MARKETS}
CHANGES = {"new": "新构建", "policy": "政策变更", "product": "商品变更", "vendor": "接收方变更",
           "market": "市场变更", "service": "服务变更", "copy": "材料修订"}
RESULTS = {"PASS": "通过", "FAIL": "失败", "UNKNOWN": "未知", "UNRUN": "未验", "PENDING": "随审待核"}
STAGES = {"draft": "草稿", "upload": "已上传", "select": "已选包", "add": "已加入审核",
          "submit": "已提交", "reject": "被退", "approve": "获批", "hold": "待放行", "release": "已放行"}
NEXT = {"draft": ("upload",), "upload": ("select",), "select": ("add",), "add": ("submit",),
        "submit": ("reject", "approve"), "reject": ("add",), "approve": ("hold",),
        "hold": ("release",), "release": ()}
TOPICS = {"access": "2.1 登录或服务失败", "ai": "5.1.2 AI 许可", "delete": "5.1.1(v) 注销",
          "copy": "2.3 元数据", "rights": "5.2 内容权利", "other": "其他问题待核"}
MAIL = {"open": "收到来信", "draft": "已核回复草稿", "reply": "已核 JT 回复回执", "closed": "复审问题已解决"}
NOTICES = {"incident": "异常待处置", "resolved": "已核处置结果"}
SOURCES = {"test": "验收报告", "file": "材料索引", "asc": "Apple 人工回读", "device": "设备核对"}
CHECKS = {
    "overview": {
        "gate31": "购买、恢复、权益与清理", "gate34": "候选、商店、支持与依赖",
    },
    "products": {
        "agreement": "付费协议生效", "tax": "税务及银行", "group": "订阅组及首批商品随版本同审",
        "sandbox": "沙盒购买、取消、待批、未知与恢复", "server": "服务端归属、通知去重、重装换机",
        "renew": "续费、宽限、升降档、到期、退款与撤销", "quit": "注销后仍可管理订阅",
    },
    "store": {
        "zh": "简中字段定稿、价格权益及链接补齐", "en": "英文字段定稿、价格权益及链接补齐",
        "rights": "名称、分类、版权与图标", "screens": "原图来源、设备尺寸、裁切与授权",
        "preview": "预览适用性、音轨权利和本地化", "device": "正式包设备族与分发方式",
    },
    "privacy": {
        "policy": "正式政策、条款和支持 URL 可用", "consent": "首次处理前许可、拒绝与撤回",
        "manifest": "最终归档、标签及 SDK", "rating": "年龄分级", "export": "加密与出口",
        "license": "第三方权利与商用期限", "privacy": "申报内容与正式服务一致",
    },
    "mail": {"identity": "专用审核身份可独立登录", "window": "支持值守、联系方式及复测窗口",
             "notes": "中英备注已替换占位并补订阅步骤", "attachment": "附件已脱敏并核索引"},
    "tests": {},
}


def checks(materials: Materials) -> dict[str, dict[str, str]]:
    return {
        **CHECKS,
        "overview": materials.decisions | CHECKS["overview"],
        "privacy": CHECKS["privacy"] | {f"data{i}": label for i, label in enumerate(materials.privacy)},
        "tests": {k: v for k, v in materials.tests.items() if k not in ("E3", "E4")},
    }


@dataclass(frozen=True)
class Scope:
    version: str
    build: str
    source: str
    service: str
    products: int
    sample: str

    @property
    def markets(self) -> dict[str, str]:
        return SAMPLES[self.sample]

    def groups(self, materials: Materials, released: bool = False) -> dict[str, dict[str, str]]:
        groups = checks(materials)
        items = range(1, self.products + 1)
        for number in items:
            groups[f"sku{number}"] = {
                "name": "中英名称、说明及组内档位", "period": "周期、续订、优惠及共享",
                "benefit": "权益和免费路径", "screen": "实际购买页审核截图和备注",
                "approval": "商品审核结论",
            }
        for code in self.markets:
            labels = {"license": "准入、证照与期限", "app": "App 分发资格", "service": "网络与服务",
                      "approval": "地区审核限制"}
            if code == "CN":
                labels.update(icp="主体与 ICP", model="模型备案与授权", safety="安全评估与生成标识")
            if code in MORE or code in ("FR", "DE"):
                labels["dsa"] = "欧盟 DSA"
            if code == "FR":
                labels["crypto"] = "法国加密"
            for number in items:
                labels[f"price{number}"] = f"商品 {number} 含税价与币种来源"
                labels[f"sale{number}"] = f"商品 {number} 可售资格"
            groups[code] = labels
            if released:
                groups[f"live{code}"] = {
                    "visible": "商店可见", "download": "可下载", "login": "首登及服务",
                    **{f"buy{i}": f"商品 {i} 可购买" for i in items},
                }
        return groups


@dataclass(frozen=True)
class Record:
    group: str
    values: dict[str, str]
    proof: str
    source: str
    time: datetime
    until: date | None = None
    ref: str = field(default_factory=lambda: str(uuid4()))


@dataclass(frozen=True)
class Board:
    materials: Materials = field(repr=False)
    scope: Scope | None = None
    history: tuple[Record, ...] = ()
    latest: dict[tuple[str, str], Record] = field(default_factory=dict)
    stage: str = "draft"
    unknown: Record | None = None
    letter: Record | None = None
    incident: bool = False

    @property
    def revision(self) -> str:
        return self.history[-1].ref if self.history else "start"

    def result(self, group: str, key: str, today: date) -> str:
        row = self.latest.get((group, key))
        if not row:
            return "UNRUN"
        if row.until and row.until < today:
            return "EXPIRED"
        return row.values[key]

    def blockers(self, today: date, *, release: bool) -> dict[str, list[str]]:
        if not self.scope:
            return {"markets": ["未建演练候选"]}
        missing = {}
        for group, labels in self.scope.groups(self.materials).items():
            for key, title in labels.items():
                status = self.result(group, key, today)
                if status == "PASS" or (status == "PENDING" and not release):
                    continue
                missing.setdefault(group, []).append(f"{title[:20]} · {RESULTS.get(status, '已过期')}")
        if self.incident:
            missing["release"] = ["异常未解除"]
        if self.letter and self.letter.values["state"] not in ("reply", "closed"):
            missing.setdefault("mail", []).append("来信待处理")
        if release and self.stage not in ("hold", "release"):
            missing.setdefault("release", []).append("未取得待放行回执")
        if self.unknown:
            missing.setdefault("release", []).append("先回读原操作")
        return missing

    def update(self, group: str, data: dict[str, str], now: datetime) -> "Board":
        if data["revision"] != self.revision:
            raise HTTPException(409, "记录已变更，请重新核对。")
        if not re.fullmatch(r"E-[0-9]{3,4}", data["proof"]) or data["source"] not in SOURCES:
            raise HTTPException(400, "请填写演练证据编号并选择来源。")
        if self.unknown and group in ("scope", "mailbox", "notice"):
            raise HTTPException(409, "结果未知，先按原索引回读。")
        values = {k: v for k, v in data.items() if k not in COMMON and k != "until" and v}
        row = Record(group, values, data["proof"], data["source"], now, parse_date(data.get("until", "")))
        history = self.history + (row,)
        if group == "scope":
            scope = parse_scope(data)
            if not self.scope and data["change"] != "new":
                raise HTTPException(400, "请先建演练构建。")
            if self.scope and scope.build != self.scope.build and data["change"] != "new":
                raise HTTPException(400, "换包请选择新构建。")
            return Board(self.materials, scope, history)
        if not self.scope:
            raise HTTPException(409, "先建立演练候选。")
        if group == "receipt":
            return self.receipt(row)
        if group == "mailbox":
            state, topic = data["state"], data["topic"]
            previous = self.letter.values["state"] if self.letter else "closed"
            if (self.stage not in ("submit", "reject") or topic not in TOPICS
                    or state != {"closed": "open", "open": "draft", "draft": "reply", "reply": "closed"}[previous]
                    or (state != "open" and topic != self.letter.values["topic"])
                    or not row.until):
                raise HTTPException(409, "请按来信、草稿、回复回执、解决顺序记录同一问题和期限。")
            return replace(self, history=history, letter=row)
        if group == "notice":
            if data["state"] != ("resolved" if self.incident else "incident"):
                raise HTTPException(409, "异常状态不符。")
            return replace(self, history=history, incident=not self.incident)
        allowed = self.scope.groups(self.materials, self.stage == "release").get(group)
        if (not allowed or not values or not row.until or not values.keys() <= allowed.keys()
                or any(v not in RESULTS or (v == "PENDING" and k != "approval") for k, v in values.items())):
            raise HTTPException(400, "请选择有效的核对项、结果和有效期。")
        if (group.startswith("sku") and values.get("approval") == "PASS"
                and self.stage not in ("submit", "approve", "hold", "release")):
            raise HTTPException(409, "首批订阅尚未送审，只能登记随审待核或未通过。")
        latest = self.latest.copy()
        latest.update({(group, key): row for key in values})
        return replace(self, history=history, latest=latest)

    def receipt(self, row: Record) -> "Board":
        stage, outcome = row.values.get("stage"), row.values.get("outcome")
        if (stage not in NEXT[self.stage] or outcome not in ("confirmed", "unknown", "absent")
                or row.source != "asc"):
            raise HTTPException(409, "回执来源或顺序不符。")
        if self.unknown:
            if (self.unknown.proof, self.unknown.values["stage"]) != (row.proof, stage) or outcome == "unknown":
                raise HTTPException(409, "须回读同一操作和索引。")
        elif outcome == "absent":
            raise HTTPException(409, "没有待回读的操作。")
        if outcome == "absent":
            return replace(self, history=self.history + (row,), unknown=None)
        current = replace(self, unknown=None)
        if stage in ("add", "submit", "release") and current.blockers(row.time.date(), release=stage == "release"):
            raise HTTPException(409, "仍有阻塞，请核对材料与有效期。")
        if stage == "approve" and self.letter and self.letter.values["state"] != "closed":
            raise HTTPException(409, "审核来信尚未解决。")
        if outcome == "unknown":
            return replace(self, history=self.history + (row,), unknown=row)
        if stage == "reject":
            # Product approvals from a returned submission do not satisfy a resubmission.
            current = replace(current, latest={key: item for key, item in current.latest.items()
                                               if key[1] != "approval"})
        return replace(current, history=self.history + (row,), stage=stage)


COMMON = ("csrf", "revision", "proof", "source")
FORMS = {"scope": ("version", "build", "commit", "service", "count", "sample", "change"),
         "receipt": ("stage", "outcome"), "mailbox": ("topic", "state", "until"), "notice": ("state",)}


def parse_date(value: str) -> date | None:
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError:
        raise HTTPException(400, "日期有误。") from None


def parse_scope(data: dict[str, str]) -> Scope:
    if (not re.fullmatch(r"[1-9][0-9]?\.[0-9]{1,2}(\.[0-9]{1,2})?", data["version"])
            or not re.fullmatch(r"[1-9][0-9]{2,4}", data["build"]) or int(data["build"]) <= 102
            or not re.fullmatch(r"SRC-[0-9]{3,4}", data["commit"])
            or not re.fullmatch(r"SVC-[0-9]{3,4}", data["service"])
            or data["count"] not in ("1", "2", "3") or data["sample"] not in SAMPLES
            or data["change"] not in CHANGES):
        raise HTTPException(400, "演练构建须大于 102。请核对版本、源提交索引、服务和商品范围。")
    return Scope(data["version"], data["build"], data["commit"], data["service"],
                 int(data["count"]), data["sample"])
