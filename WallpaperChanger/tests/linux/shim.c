// 리눅스(mono) 시험용: mono 에 없는 윈도우 함수(user32)의 빈 대역. build-testdll.sh 가 libwcshim.so 로 만들어 App.dll 옆에 둠
//  6.10.1: 앞에 있는 창(GetForegroundWindow 등)도. 시험이 ShimFront(0) 을 부르면 '다른 프로그램이 앞에 있음', ShimEnabled(0) 은 '그 창에서 연 창이 위에 떠 있음'
//  진짜 TrayApp 을 만드는 시험(TrayTest·PauseTest·EndTest·OrderTest)에 필요 (없으면 EntryPointNotFoundException: DestroyIcon)
int DestroyIcon(void *icon) { return 1; }
int RegisterHotKey(void *window, int id, unsigned modifiers, unsigned key) { return 1; }
int UnregisterHotKey(void *window, int id) { return 1; }
void *SendMessage(void *window, int msg, void *w, void *l) { return 0; }

#include <unistd.h>
static int front_mine = 1, enabled = 1;
void ShimFront(int mine) { front_mine = mine; }
void ShimEnabled(int on) { enabled = on; }
void *GetForegroundWindow(void) { return (void *)1; }
unsigned GetWindowThreadProcessId(void *window, unsigned *pid) { if (pid) *pid = front_mine ? (unsigned)getpid() : 1; return 1; }
int IsWindowEnabled(void *window) { return enabled; }
