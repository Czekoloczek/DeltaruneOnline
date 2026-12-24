/*
 * Checks how drnet.dll puts a player's samples (buttons and one event) into frames while the delay changes, without
 * a game or a network: it includes drnet.c, makes up a ping that goes up and down, and calls update_delay() and
 * assign() as drnet_exchange() does.
 *   - every frame is filled exactly once, and every button of every sample goes out;
 *   - every hit (instance number) and every press of the FIGHT bar goes out exactly once, also right after each other
 *     and while the delay shrinks, when two samples go out as one: the delay waits for a frame without an event;
 *   - the frame number that goes with a press is the frame of that press, and without a press it is the newest frame
 *     of the sample, so the age the game computes from it (dronline_take_event) is right; without the bar a frame
 *     has no event unless there is a hit;
 *   - the delay shrinks by one frame at a time, however much better the ping got, and waits only for an event;
 *   - LAG_BIT is on every frame that is sent ahead, also when one sample fills several, and on no other. The game only
 *     takes a player's own hits from frames that carry it, so every hit must be in one.
 */
#include "drnet.c"

#define FRAMES 20000
#define EV_PRESS 0x40000000u

static unsigned rnd(unsigned *s) { *s = *s * 1103515245u + 12345u; return (*s >> 16) & 0x7FFF; }

int main(void)
{
    unsigned seed = 1, held = 0;
    uint32_t want_event = 0;
    uint64_t now = 1000000;
    int f, i, g, merged = 0, repeated = 0, waited = 0, pairs = 0, hits = 0, bad = 0, event_before = 0;
    double ping = 60;
    setvbuf(stdout, NULL, _IONBF, 0);
    InitializeCriticalSection(&cs); cs_ready = 1;
    me = 1; is_host = 1; players = 2; next_target = 0; delay = 0; delay_auto = 1;
    for (g = 0; g <= MAXP; g++) for (i = 0; i < RING; i++) frame_of[g][i] = -1;
    for (f = 0; f < FRAMES; f++) {
        int before = next_target, delay_before = delay, ahead = delay > 0 || next_target > f, event = 0;
        int bar = f / 250 % 2;                                   /* the bar is there half of the time */
        unsigned bits = rnd(&seed) & 0x7F;
        uint32_t ev = bar ? AUX_TICK | (uint32_t)f : 0;          /* what the game sends without a hit or a press */
        if (rnd(&seed) % 3 == 0) {
            /* the game looks for a hit only while its view is ahead of the shared one (dronline_detect_hit) */
            if (ahead && (!bar || rnd(&seed) % 2)) { ev = 100000u + f; event = 1; hits++; }
            else if (bar) { ev = EV_PRESS | (uint32_t)f; event = 1; }
            pairs += event && event_before;
        }
        event_before = event;
        ping += (int)(rnd(&seed) % 41) - 20;
        if (ping < 5) ping = 5;
        if (ping > 260) ping = 260;
        if (rnd(&seed) % 50 == 0) ping = 5 + rnd(&seed) % 256;   /* and now and then a jump over several frames */
        srtt[2] = ping;
        now += 1600000;                                          /* the delay shrinks after 3 s of a better ping */
        drnet_set_aux(ev);
        update_delay(now);
        if (below_since && now - below_since > 3000000) {
            if (event) waited++;
            else { printf("sample %d has no event, but the delay did not shrink\n", f); bad++; }
        }
        assign(f, (uint16_t)bits);
        held |= bits;
        if (ev) want_event = ev;
        if (next_target == before) {                             /* held back: goes out with the next sample */
            merged++;
            if (event) { printf("sample %d with event %08x is held back\n", f, ev); bad++; }
            if (delay != delay_before - 1) { printf("sample %d is held back with delay %d -> %d\n", f, delay_before, delay); bad++; }
            continue;
        }
        for (i = before; i < next_target; i++) {
            uint32_t a = aux_of[me][i % RING], want = i == before ? want_event : 0;
            unsigned b = bits_of[me][i % RING];
            if (frame_of[me][i % RING] != i) { printf("frame %d is not filled\n", i); bad++; }
            if (a != want) { printf("frame %d (sample %d): event %08x, expected %08x\n", i, f, a, want); bad++; }
            if ((b & ~LAG_BIT) != held) { printf("frame %d (sample %d): buttons %x, expected %x\n", i, f, b & ~LAG_BIT, held); bad++; }
            if (((b & LAG_BIT) != 0) != (i > f)) { printf("frame %d (sample %d): LAG_BIT is wrong\n", i, f); bad++; }
            if (a && a < AUX_TICK && !(b & LAG_BIT)) { printf("frame %d: the hit %u has no LAG_BIT, the game would ignore it\n", i, a); bad++; }
            if (i > before) repeated++;
        }
        held = 0; want_event = 0;
    }
    printf("%d frames, %d samples held back, %d frames repeated, %d hits, %d events right after another one, the delay waited %d times for a frame without one, %d errors\n",
           FRAMES, merged, repeated, hits, pairs, waited, bad);
    if (!bad && (merged < 200 || repeated < 200 || hits < 1000 || pairs < 1000 || waited < 50)) { printf("the test did not cover enough\n"); bad++; }
    printf(bad ? "FAIL\n" : "OK: no event lost, every frame number right\n");
    return bad ? 1 : 0;
}
