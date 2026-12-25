/* 옛 일본 게임이 하는 일을 흉내 낸다: 일본어(Shift-JIS) 글자로 된 이름의 파일을 'A' 함수로 연다.
   로캘 도구로 켰을 때와 그냥 켰을 때의 차이를 결과 파일에 적는다. */
#include <windows.h>
#include <stdio.h>

static const char SJ[] = "\x97\x45\x8e\xd2.txt"; /* 勇者.txt (Shift-JIS) */

int wmain(int argc, wchar_t **argv) {
    wchar_t w[64] = {0}, cwd[MAX_PATH] = {0};
    char a[MAX_PATH] = {0};
    FILE *out = NULL, *f = NULL;
    WIN32_FIND_DATAA fd;
    HANDLE h;
    int i, seen = 0;
    if (argc < 2 || _wfopen_s(&out, argv[1], L"wb")) return 2;
    fprintf(out, "bits=%d\n", (int)sizeof(void *) * 8);
    fprintf(out, "acp=%u\n", GetACP());
    fprintf(out, "lcid=%04x\n", (unsigned)GetUserDefaultLCID());
    MultiByteToWideChar(CP_ACP, 0, SJ, -1, w, 64);
    fprintf(out, "text=%d\n", w[0] == 0x52c7 && w[1] == 0x8005);
    h = CreateFileA(SJ, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    fprintf(out, "CreateFileA=%d\n", h != INVALID_HANDLE_VALUE);
    if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
    fprintf(out, "GetFileAttributesA=%d\n", GetFileAttributesA(SJ) != INVALID_FILE_ATTRIBUTES);
    fprintf(out, "fopen=%d\n", !fopen_s(&f, SJ, "rb") && f);
    if (f) fclose(f);
    h = FindFirstFileA("*.txt", &fd);
    if (h != INVALID_HANDLE_VALUE) {
        do { if (!strcmp(fd.cFileName, SJ)) seen = 1; } while (FindNextFileA(h, &fd));
        FindClose(h);
    }
    fprintf(out, "FindFirstFileA=%d\n", seen);
    GetCurrentDirectoryW(MAX_PATH, cwd);
    WideCharToMultiByte(65001, 0, cwd, -1, a, MAX_PATH, NULL, NULL);
    fprintf(out, "cwd=%s\n", a);
    for (i = 2; i < argc; i++) {
        WideCharToMultiByte(65001, 0, argv[i], -1, a, MAX_PATH, NULL, NULL);
        fprintf(out, "arg=%s\n", a);
    }
    fclose(out);
    return 0;
}
