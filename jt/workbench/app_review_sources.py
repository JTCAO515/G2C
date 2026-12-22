"""Read one explicit local, pre-redacted dossier. No discovery, upload, or live reload."""

import os
import re
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path


MAX_BYTES = 16 * 1024
NUMBERS = ("01", "02", "03", "04", "05", "06")
TEST_IDS = tuple(f"{letter}{i + 1}" for letter, count in zip("ABCDE", (4, 5, 5, 3, 4)) for i in range(count))
POLICY_IDS = ("P1", "P2", "P3", "P4", "S1")
REDACT = re.compile(
    r"[@<>\\]|\.\./|~/|/(?:Users|home|private|tmp|var|etc)/|file:|github\.com|[0-9]{9}|[a-z0-9_-]{36,}"
    r"|-----BEGIN|(?:password|token|cookie|secret|api[_ -]?key|authorization|密码|验证码)\s*[:=：]"
    r"|(?:bearer\s+|sk-|ghp_)[a-z0-9_-]{8,}", re.I,
)


@dataclass(frozen=True, repr=False)
class Materials:
    edition: str
    docs: dict[str, str]
    overview: str
    fields: dict[str, dict[str, str]]
    notes: dict[str, str]
    privacy: tuple[str, ...]
    tests: dict[str, str]
    decisions: dict[str, str]


def sample_docs() -> dict[str, str]:
    """Fictional copy and checks. No operational status or product decisions."""
    labels = (
        "Name", "Email", "User ID", "Device ID", "Audio", "Photos", "Search", "Usage", "Diagnostics",
        "Location", "Support", "Contacts", "History", "Messages", "Purchase History", "Other", "Files",
        "Preferences", "示例登录方", "示例云存储", "示例通知", "示例客服", "示例地图", "示例翻译",
        "示例分析", "示例支付",
    )
    tests = (
        "版本和签名", "设备兼容", "服务可用性", "权限声明", "登录", "拒绝授权", "保存与读回",
        "离线恢复", "审核身份复测", "切换账号", "撤回许可", "功能范围", "辅助功能", "模拟购买",
        "注销提示", "会话撤销", "删除结果", "地区证照", "双语文案", "区分加入审核和提交回执",
        "核对退回、批准和放行回执，再逐地检查可见性",
    )
    return {
        "01": """# 示例商店
名称两地均拟用 SampleDesk（虚构）
## 简体中文

副标题 · 6 字符

整理示例便签

宣传文本 · 5 字符

试写一张卡

描述 · 8 字符

查看合成演练卡片

关键词 · 5 字符

示例,便签

## English (U.S.)

Subtitle · 19 characters

Sort practice notes

Promotional text · 11 characters

Try a card.

Description · 19 characters

Read a sample card.

Keywords · 97 bytes

sample,calendar,notes,testing,practice,sandbox,offline,translation,example,review,library,preview

## 截图
仅用虚构素材。""",
        "02": "# 示例隐私表\n\n| 项目 | 目的 |\n|---|---|\n" +
              "\n".join(f"| {label} | 模拟核对 |" for label in labels),
        "03": "# 示例申报\n\n## 资格\n核对测试地区的 AI-Generated 问题与合成证明。",
        "04": """# 示例沟通

## Review Notes · English

Open the practice board.

## 审核备注 · 中文

打开演练看板。

## 支持

仅使用合成身份。""",
        "05": "# 示例验收\n\n" + "\n".join(f"- [ ] {k} {v}" for k, v in zip(TEST_IDS, tests, strict=True)),
        "06": """# 示例选择

以下均为演练问题，不代表真实项目安排。

- P1　练习账号如何进入
- P2　如何处理拒绝
- P3　如何核对到期
- P4　如何清理样本
- S1　如何说明示例商品

订阅审核备注增补　打开〔示例商品〕进行演练。
Review Notes addendum　Open [sample product] for rehearsal.
注销提示　删除演练账号不会自动取消模拟订阅。
Deletion notice　Deleting the practice account does not cancel the simulated subscription.""",
    }


def read_docs(directory: Path) -> dict[str, str]:
    # Anchor every component to an open directory, including ancestors of the supplied root.
    if directory.anchor != "/" or ".." in directory.parts:
        raise ValueError
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    docs = {}
    project = Path(__file__).resolve().parents[2].stat()
    with ExitStack() as stack:
        parent = None
        for part in directory.parts:
            parent = os.open(part, flags, dir_fd=parent)
            stack.callback(os.close, parent)
            if os.path.samestat(os.fstat(parent), project):
                raise ValueError
        if os.fstat(parent).st_mode & 0o022:
            raise ValueError
        expected = {number + ".txt" for number in NUMBERS}
        with os.scandir(parent) as entries:
            for entry in entries:
                if entry.name not in expected:
                    raise ValueError
                expected.remove(entry.name)
        if expected:
            raise ValueError
        for number in NUMBERS:
            fd = os.open(number + ".txt", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as source:
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o022
                        or not 0 < info.st_size <= MAX_BYTES):
                    raise ValueError
                raw = source.read(MAX_BYTES + 1)
                if len(raw) != info.st_size or os.fstat(fd).st_ctime_ns != info.st_ctime_ns:
                    raise ValueError
            text = raw.decode("utf-8")
            if (not re.match(r"^# [^\n]+\n\s*\S", text) or REDACT.search(text)
                    or not text.replace("\n", "").replace("　", " ").isprintable()):
                raise ValueError
            docs[number] = text
    return docs


def one(pattern: str, text: str) -> str:
    matches = re.findall(pattern, text, re.M)
    if len(matches) != 1 or not matches[0].strip():
        raise ValueError
    return matches[0].strip()


def parse_materials(docs: dict[str, str], private: bool) -> Materials:
    store = docs["01"]
    name = one(r"名称两地均拟用 ([^（\n]+)（", store)
    fields, notes = {}, {}
    for locale, heading, labels, review, extra, deletion in (
        ("简体中文", "简体中文", ("副标题", "宣传文本", "描述", "关键词"), "审核备注", "订阅审核备注增补", "注销提示"),
        ("English", "English (U.S.)", ("Subtitle", "Promotional text", "Description", "Keywords"),
         "Review Notes", "Review Notes addendum", "Deletion notice"),
    ):
        body = one(r"^## " + re.escape(heading) + r"\n([\s\S]*?)(?=^## |\Z)", store)
        chunks = re.split(r"^([^\n]+?) · [0-9]+ [^\n]+$", body, flags=re.M)
        if tuple(chunks[1::2]) != labels or not all(value.strip() for value in chunks[2::2]):
            raise ValueError
        fields[locale] = {"名称 / Name": name}
        fields[locale].update(zip(labels, (value.strip() for value in chunks[2::2]), strict=True))
        fields[locale][labels[-1]] = fields[locale][labels[-1]].split("\n")[0]
        base = one(r"^## " + review + r"[^\n]*\n([\s\S]*?)(?=^## |^核对依据|\Z)", docs["04"])
        notes[locale] = "\n\n".join([base, one("^" + extra + "　(.+)$", docs["06"]),
                                      one("^" + deletion + "　(.+)$", docs["06"])])
    privacy = tuple(line.split("|")[1].strip() for line in docs["02"].splitlines()
                    if line.startswith("| ") and not line.startswith(("| Apple 类型", "| 项目 ", "| 接收方")))
    tests = re.findall(r"^- \[ \] ([A-E]\d) (.+)$", docs["05"], re.M)
    decisions = re.findall(r"^- ([PS]\d)　(.+)$", docs["06"], re.M)
    if (len(privacy) != 26 or len(set(privacy)) != 26 or not all(privacy) or not re.search(r"^## .+", docs["03"], re.M)
            or "AI-Generated" not in docs["03"]
            or tuple(k for k, _ in tests) != TEST_IDS or tuple(k for k, _ in decisions) != POLICY_IDS
            or any(not v.strip() for _, v in tests + decisions)):
        raise ValueError
    edition = "本机私有脱敏底稿 · 只读预览" if private else "公开合成样本 · 虚构内容"
    if private:
        dates = re.findall(r"^截至 (\d{4}-\d{2}-\d{2})", docs["03"], re.M)
        if dates:
            edition += f" · 申报资料截至 {dates[0]}"
    overview = one(r"\A# [^\n]+\n\n([^\n]+)", docs["06"])
    return Materials(edition, docs, overview, fields, notes, privacy, dict(tests), dict(decisions))


class InvalidMaterials(ValueError):
    """Do not expose local paths, filesystem errors, or private content."""


def load_materials(directory: Path | None) -> Materials:
    if directory is None:
        return parse_materials(sample_docs(), False)
    try:
        return parse_materials(read_docs(directory), True)
    except (OSError, ValueError):
        raise InvalidMaterials("底稿读取失败，请检查独立目录、文件格式、长度与脱敏情况。") from None
