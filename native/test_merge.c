/*
 * Checks how drnet.dll puts a player's samples (buttons and one event) into frames while the delay changes, without
 * a game or a network: it includes drnet.c and calls assign() with a delay that jumps up and down.
 *   - every frame is filled exactly once;
 *   - every hit (instance number) and every press of the FIGHT bar goes out exactly once, also when two samples go
 *     out as one because the delay shrank;
 *   - a hit always goes out with LAG_BIT, also in a frame sent without delay: the game only takes a player's own hits
 *     from frames that carry it; other frames sent without delay do not carry it;
 *   - the frame number that goes with a press is the frame of that press, and without a press it is the newest frame
 *     of the sample, so the age the game computes from it (dronline_take_event) is right.
 */
#include "drnet.c"

#define FRAMES 4000
#define EV_PRESS 0x40000000u
static int seen[FRAMES + 64];

static unsigned rnd(unsigned *s) { *s = *s * 1103515245u + 12345u; return (*s >> 16) & 0x7FFF; }

int main(void)
{
    static uint32_t sent[FRAMES];
    unsigned seed = 1;
    int f, i, g, merged = 0, merged_event = 0, hits_now = 0, bad = 0, last = -10;
    setvbuf(stdout, NULL, _IONBF, 0);
    InitializeCriticalSection(&cs); cs_ready = 1;
    me = 1; players = 2; next_target = 0; delay = 0;
    for (g = 0; g <= MAXP; g++) for (i = 0; i < RING; i++) frame_of[g][i] = -1;
    for (f = 0; f < FRAMES; f++) {
        uint32_t ev = AUX_TICK | (uint32_t)f;                    /* as the game does while the bar is there */
        int before = next_target;
        if (f - last > 3 && rnd(&seed) % 4 == 0) { ev = rnd(&seed) % 2 ? 100000u + f : EV_PRESS | (uint32_t)f; last = f; }
        sent[f] = ev;
        if (rnd(&seed) % 5 == 0) { delay += rnd(&seed) % 2 ? 1 : -1; if (delay < 0) delay = 0; if (delay > 6) delay = 6; }
        drnet_set_aux(ev);
        assign(f, 0);
        if (next_target == before) { merged++; continue; }       /* held back: goes out with the next sample */
        for (i = before; i < next_target; i++) {
            uint32_t a = aux_of[me][i % RING], want;
            int k;
            if (frame_of[me][i % RING] != i) { printf("frame %d is not filled\n", i); bad++; }
            if (i > before) { if (a) { printf("frame %d repeats event %08x\n", i, a); bad++; } continue; }
            /* the samples in this frame: every one since the last that went out */
            g = f;
            while (g > 0 && !seen[g - 1]) g--;
            want = AUX_TICK | (uint32_t)f;
            for (k = g; k <= f; k++) { seen[k] = 1; if (!(sent[k] & AUX_TICK)) want = sent[k]; }
            if (f > g && !(want & AUX_TICK)) merged_event++;
            if (a != want) { printf("frame %d (samples %d-%d): event %08x, expected %08x\n", i, g, f, a, want); bad++; }
            {
                int hit = want < AUX_TICK, lagged = (bits_of[me][i % RING] & LAG_BIT) != 0;
                if (hit && i == f) hits_now++;
                if (lagged != (hit || i > f)) { printf("frame %d (sample %d): LAG_BIT is %d with event %08x\n", i, f, lagged, want); bad++; }
            }
        }
    }
    printf("%d frames, %d samples held back, %d of them with a hit or a press, %d hits in frames without delay, %d errors\n",
           FRAMES, merged, merged_event, hits_now, bad);
    if (merged < 50 || merged_event < 20 || hits_now < 20) { printf("the test did not cover enough merged samples\n"); bad++; }
    printf(bad ? "FAIL\n" : "OK: no event lost, every frame number right\n");
    return bad ? 1 : 0;
}
