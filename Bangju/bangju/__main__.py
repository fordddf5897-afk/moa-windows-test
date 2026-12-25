import sys

if __name__ == "__main__":
    from bangju.quicksend import try_forward

    if try_forward(sys.argv):
        raise SystemExit(0)
    from bangju.app import main

    raise SystemExit(main())
