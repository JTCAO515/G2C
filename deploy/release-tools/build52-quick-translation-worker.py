"""One same-source Build 52 translation probe. Provider/media/credentials stay private."""

DEPRECATED = ('deprecated (#2617): 已废弃，请用 translation_login.py 和对应的 s-build 工具 '
              '(s-build52-quick.py, s55/s60/s63/s65, s-build53-batch-smoke*.py)')


def main():
    # #2617: only build52-quick-translation.py's main ships this probe, and that entry is shut too.
    raise SystemExit(DEPRECATED)


if __name__ == '__main__':
    main()
