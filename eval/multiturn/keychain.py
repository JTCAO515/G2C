"""从本机登录钥匙串取密钥（与 eval/real.py 的 keychain 相同做法）。

单独放一份，是因为 eval/real.py 顶层要 `import runtime`，只能在把 eval/ 放进 sys.path 时导入。
密钥只返回给调用方，不打印、不落盘。
"""
import hashlib
from pathlib import Path
import subprocess


# 高德：本机钥匙串 g2c-amap-web-key 与香港 worker 的 CJ_AMAP_WEB_KEY 是同一把（C9 2026-12-09 只读核对，
# 总控 reminders 560）。本机评测默认不许用它：评测把额度用光或触发权限问题，现网跟着受影响。
# 只存 sha256 前 12 位，不存密钥本身。
LIVE_AMAP_FINGERPRINTS = frozenset({'5086f9598d68'})


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()[:12]


# 百炼：评测专用账号的密钥（JT 2026-12-09 新建，reminders 373/376）。现网那把不许本机评测用：
# 12-09 评测与现网共用一把，评测把账号用到欠费，现网跟着停了。读不到就报错，不回落到现网那把。
EVAL_DASHSCOPE = 'g2c-dashscope-eval'


# 境外评委的评测 Key（JT 2026-12-10 放入钥匙串，总控核对过指纹，reminders 845）。读出来对不上就停：
# 说明条目里放的不是那把评测 Key。换 Key 时同步改这里。只存 sha256 前 12 位。
EVAL_FINGERPRINTS = {
    'g2c-anthropic-eval': 'dc32c5aac479',
    'g2c-openai-eval': '5a8563080fb7',
}


def keychain(name):
    result = subprocess.run(['security', 'find-generic-password', '-s', name, '-w',
                             str(Path.home() / 'Library/Keychains/login.keychain-db')],
                            capture_output=True, text=True, timeout=20)
    if result.returncode or not result.stdout.strip():
        raise ValueError(f'钥匙串里没有 {name}')
    key = result.stdout.strip()
    expected = EVAL_FINGERPRINTS.get(name)
    if expected and fingerprint(key) != expected:
        # 不是 ValueError：可选评委缺 Key 会跳过，指纹不对必须停
        raise SystemExit(f'钥匙串条目 {name} 的指纹和登记的不一致，停止评测（不打印密钥）')
    return key
