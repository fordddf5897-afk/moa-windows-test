"""exe 빌드용 시작 파일. 개발 중에는 `python -m bangju`로 실행해도 된다."""

import sys

if __name__ == "__main__":
    # 탐색기 오른쪽 클릭 메뉴로 켜졌고 창이 이미 떠 있으면, 화면 부품을 불러오지 않고 바로 넘기고 끝낸다
    # (파일 100개를 골라 누르면 100번 켜지므로 가볍게).
    from bangju.quicksend import try_forward

    if try_forward(sys.argv):
        raise SystemExit(0)
    from bangju.app import main

    raise SystemExit(main())
