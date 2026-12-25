/*
 * A stand-in for the game, to test the Agent API of drnet.dll without the game (native/test_agent.py drives it).
 *   test_agent solo <agent_port> [fps] [pad] [delay] [lag_ms] [wave] [late]     (delay, lag_ms and wave do nothing)
 *   test_agent host|client <agent_port> [fps] [pad] [delay] [lag_ms] [wave] [late]     (2 players; the host is player 1)
 * agent_port 0 = this side has no agent. pad adds that many bytes to the state, to test long replies. delay -1
 * (default) = automatic; lag_ms adds test latency to every packet this side sends. wave 1: the latency is there
 * only in the first 3 of every 10 seconds, so an automatic delay keeps growing and shrinking. late 1: the DLL gets
 * the worst timing for an agent that closes its connection and connects again at once (see late_select).
 *
 * Every frame it calls the DLL the way gml/scr_dronline.gml does (dronline_step): drnet_agent_frame, and
 * drnet_agent_state with the state when asked; drnet_agent_bits for the local input; online, drnet_exchange. Then
 * it applies the input of every player: right/left move x, down/up move y, and the presses of confirm, cancel and
 * menu are counted (a button held for several frames is one press). The state says where that got every player:
 *   {"frame":120,"mode":"solo","player":1,"delay":0,"delay_grown":0,"delay_shrunk":0,"restarts":0,"start_tries":0,
 *    "late_rounds":0,"players_pos":[{"player":1,"x":30,"y":0,"confirm":2,"cancel":0,"menu":0}],"pad":""}
 * It ends when a player holds all seven buttons in one frame, when the other side leaves, or after 5 minutes.
 * When the local player holds all four directions in one frame, it does what a chapter change does to the Agent
 * API: drnet_agent_stop, and then drnet_agent_start on the same port, tried every second like dronline_agent_poll
 * ("restarts" and "start_tries" in the state count them; "late_rounds": see late_select).
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef double (*f_start)(double, double, double, double, double);
typedef double (*f_str)(const char *);
typedef double (*f_sd)(const char *, double);
typedef double (*f_d)(double);
typedef double (*f_dd)(double, double);
typedef double (*f_v)(void);
typedef const char *(*f_s)(void);

static double now_ms(void)
{
    static LARGE_INTEGER freq;
    LARGE_INTEGER c;
    if (!freq.QuadPart) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart * 1000.0 / (double)freq.QuadPart;
}

/* What a busy computer does now and then, every time: select() reports the agent's new connection, but not yet that
 * the old one is closed, and the DLL needs a while for every socket it closes. */
typedef int (WINAPI *f_select)(int, fd_set *, fd_set *, fd_set *, const struct timeval *);
typedef int (WINAPI *f_close)(SOCKET);
typedef int (WINAPI *f_sockopt)(SOCKET, int, int, char *, int *);
static f_select real_select;
static f_close real_close;
static f_sockopt sockopt;
static volatile LONG late_rounds;           /* how often late_select kept something back */

static int WINAPI late_select(int n, fd_set *r, fd_set *w, fd_set *e, const struct timeval *t)
{
    u_int i;
    Sleep(30);                              /* long enough for a close and a connect */
    n = real_select(n, r, w, e, t);
    for (i = 0; n > 1 && r->fd_count > 1 && i < r->fd_count; i++) {
        BOOL listens = FALSE; int len = sizeof(listens);
        if (sockopt(r->fd_array[i], SOL_SOCKET, SO_ACCEPTCONN, (char *)&listens, &len) != 0 || !listens) continue;
        r->fd_array[0] = r->fd_array[i];
        n -= r->fd_count - 1; r->fd_count = 1;
        InterlockedIncrement(&late_rounds);
    }
    return n;
}

static int WINAPI slow_close(SOCKET s)
{
    int r = real_close(s);
    Sleep(50);
    return r;
}

/* Makes the DLL call `to` instead of that Winsock function, through its import table. Returns the real one. */
static void *replace_import(HMODULE dll, const char *name, void *to)
{
    char *b = (char *)dll;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(b + ((IMAGE_DOS_HEADER *)b)->e_lfanew);
    IMAGE_IMPORT_DESCRIPTOR *d = (IMAGE_IMPORT_DESCRIPTOR *)(b + nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
    void *real = (void *)GetProcAddress(GetModuleHandleA("ws2_32.dll"), name);
    for (; real && d->Name; d++) {
        void **f = (void **)(b + d->FirstThunk);
        for (; *f; f++) {
            DWORD old;
            if (*f != real || !VirtualProtect(f, sizeof(*f), PAGE_READWRITE, &old)) continue;
            *f = to;
            return real;
        }
    }
    return NULL;
}

int main(int argc, char **argv)
{
    const char *mode; int agent_port, fps, pad, online, players, me, f, p, n, wave, quit = 0, grown = 0, shrunk = 0;
    int agent_on = 0, restarts = 0, tries = 0;
    double dly, lag, t0, last_delay = -1;
    long x[3] = { 0, 0, 0 }, y[3] = { 0, 0, 0 }, confirm[3] = { 0, 0, 0 }, cancel[3] = { 0, 0, 0 }, menu[3] = { 0, 0, 0 };
    unsigned before[3] = { 0, 0, 0 };
    char *state;
    HMODULE mm, h;
    f_start start; f_str set_host, agent_state; f_sd option; f_d connect, agent_start; f_dd exchange;
    f_v delay, stop, agent_frame, agent_bits, agent_stop; f_s status;

    if (argc < 3) { printf("usage: %s solo|host|client agent_port [fps] [pad] [delay] [lag_ms] [wave] [late]\n", argv[0]); return 2; }
    mode = argv[1]; agent_port = atoi(argv[2]);
    fps = argc > 3 ? atoi(argv[3]) : 30; pad = argc > 4 ? atoi(argv[4]) : 0;
    dly = argc > 5 ? atof(argv[5]) : -1; lag = argc > 6 ? atof(argv[6]) : 0; wave = argc > 7 ? atoi(argv[7]) : 0;
    online = strcmp(mode, "solo") != 0;
    players = online ? 2 : 1; me = strcmp(mode, "client") == 0 ? 2 : 1;
    if (fps < 1 || pad < 0) { printf("bad fps or pad\n"); return 2; }
    state = (char *)malloc((size_t)pad + 1024);
    if (!state) { printf("out of memory\n"); return 1; }

    /* a 1 ms timer for Sleep, as in test_drnet.c */
    mm = LoadLibraryA("winmm.dll");
    if (mm) { typedef UINT (WINAPI *f_tbp)(UINT); f_tbp tbp = (f_tbp)GetProcAddress(mm, "timeBeginPeriod"); if (tbp) tbp(1); }
    h = LoadLibraryA("drnet.dll");
    if (!h) { printf("cannot load drnet.dll\n"); return 1; }
    start = (f_start)GetProcAddress(h, "drnet_start");
    set_host = (f_str)GetProcAddress(h, "drnet_set_host");
    option = (f_sd)GetProcAddress(h, "drnet_option");
    connect = (f_d)GetProcAddress(h, "drnet_connect");
    exchange = (f_dd)GetProcAddress(h, "drnet_exchange");
    delay = (f_v)GetProcAddress(h, "drnet_delay");
    status = (f_s)GetProcAddress(h, "drnet_status");
    stop = (f_v)GetProcAddress(h, "drnet_stop");
    agent_start = (f_d)GetProcAddress(h, "drnet_agent_start");
    agent_frame = (f_v)GetProcAddress(h, "drnet_agent_frame");
    agent_state = (f_str)GetProcAddress(h, "drnet_agent_state");
    agent_bits = (f_v)GetProcAddress(h, "drnet_agent_bits");
    agent_stop = (f_v)GetProcAddress(h, "drnet_agent_stop");
    if (!agent_start || !agent_frame || !agent_state || !agent_bits || !agent_stop) { printf("drnet.dll has no Agent API\n"); return 1; }
    if (argc > 8 && atoi(argv[8])) {
        real_select = (f_select)replace_import(h, "select", (void *)late_select);
        real_close = (f_close)replace_import(h, "closesocket", (void *)slow_close);
        sockopt = (f_sockopt)GetProcAddress(GetModuleHandleA("ws2_32.dll"), "getsockopt");
        if (!real_select || !real_close || !sockopt) { printf("cannot replace select and closesocket\n"); return 1; }
    }

    /* the order of dronline_init: the agent's listener first, then the network */
    if (agent_port > 0 && !agent_start(agent_port)) { printf("agent start failed on port %d\n", agent_port); return 1; }
    agent_on = agent_port > 0;
    if (online) {
        set_host("127.0.0.1");
        if (lag > 0) option("lag", lag);
        if (!start(me == 1, 7845, players, me, dly)) { printf("start failed: %s\n", status()); return 1; }
        if (!connect(30000)) { printf("connect timeout\n"); return 1; }
    }
    printf("%s ready, agent port %d\n", mode, agent_port);
    fflush(stdout);

    t0 = now_ms();
    for (f = 0; !quit && now_ms() - t0 < 300000; f++) {
        double tf = now_ms(), used;
        unsigned bits[3] = { 0, 0, 0 };
        if (online && wave && f % (10 * fps) == 0) option("lag", lag);
        if (online && wave && f % (10 * fps) == 3 * fps) option("lag", 0);
        if (online && delay() != last_delay) {
            if (last_delay >= 0) { if (delay() > last_delay) grown += (int)(delay() - last_delay); else shrunk += (int)(last_delay - delay()); }
            last_delay = delay();
        }
        if (!agent_on && agent_port > 0 && f % 30 == 15) { tries++; agent_on = agent_start(agent_port) != 0; }
        if (agent_frame()) {
            n = sprintf(state, "{\"frame\":%d,\"mode\":\"%s\",\"player\":%d,\"delay\":%g,\"delay_grown\":%d,\"delay_shrunk\":%d,"
                        "\"restarts\":%d,\"start_tries\":%d,\"late_rounds\":%ld,\"players_pos\":[",
                        f, mode, me, online ? delay() : 0.0, grown, shrunk, restarts, tries, (long)late_rounds);
            for (p = 1; p <= players; p++)
                n += sprintf(state + n, "%s{\"player\":%d,\"x\":%ld,\"y\":%ld,\"confirm\":%ld,\"cancel\":%ld,\"menu\":%ld}",
                             p > 1 ? "," : "", p, x[p], y[p], confirm[p], cancel[p], menu[p]);
            n += sprintf(state + n, "],\"pad\":\"");
            memset(state + n, 'p', (size_t)pad); n += pad;
            strcpy(state + n, "\"}");
            agent_state(state);
        }
        bits[me] = (unsigned)agent_bits() & 127;
        if (online) {
            double all = exchange(f, bits[me]);
            if (all < 0) { printf("%s: %s at frame %d\n", mode, all == -2 ? status() : "exchange timeout", f); stop(); return all == -2 ? 0 : 1; }
            for (p = 1; p <= players; p++) { bits[p] = (unsigned)((unsigned long long)all >> (16 * (p - 1))) & 127; }
        }
        for (p = 1; p <= players; p++) {
            x[p] += ((bits[p] >> 1) & 1) - ((bits[p] >> 3) & 1);
            y[p] += (bits[p] & 1) - ((bits[p] >> 2) & 1);
            confirm[p] += (bits[p] & ~before[p]) >> 4 & 1; cancel[p] += (bits[p] & ~before[p]) >> 5 & 1; menu[p] += (bits[p] & ~before[p]) >> 6 & 1;
            before[p] = bits[p];
            if (bits[p] == 127) quit = 1;
        }
        if (bits[me] == 15 && agent_on) { agent_stop(); agent_on = 0; restarts++; }
        used = now_ms() - tf;
        if (used < 1000.0 / fps) Sleep((DWORD)(1000.0 / fps - used + 0.5));
    }
    printf("%s done: %d frames, player %d at %ld %ld\n", mode, f, me, x[me], y[me]);
    if (online) stop();
    return 0;
}
