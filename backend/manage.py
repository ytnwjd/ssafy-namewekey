#!/usr/bin/env python
"""Django 관리 명령 실행 파일."""

import os
import sys


def main():
    """설정 모듈을 정하고 관리 명령을 실행한다 (기본은 개발 설정)."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
