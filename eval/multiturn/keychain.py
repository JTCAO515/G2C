"""从本机登录钥匙串取密钥（与 eval/real.py 的 keychain 相同做法）。

单独放一份，是因为 eval/real.py 顶层要 `import runtime`，只能在把 eval/ 放进 sys.path 时导入。
密钥只返回给调用方，不打印、不落盘。
"""
from pathlib import Path
import subprocess


# 百炼：评测专用账号的密钥（JT 2026-12-09 新建，reminders 373/376）。现网那把不许本机评测用：
# 12-09 评测与现网共用一把，评测把账号用到欠费，现网跟着停了。读不到就报错，不回落到现网那把。
EVAL_DASHSCOPE = 'g2c-dashscope-eval'


def keychain(name):
    result = subprocess.run(['security', 'find-generic-password', '-s', name, '-w',
                             str(Path.home() / 'Library/Keychains/login.keychain-db')],
                            capture_output=True, text=True, timeout=20)
    if result.returncode or not result.stdout.strip():
        raise ValueError(f'钥匙串里没有 {name}')
    return result.stdout.strip()
