/*
 * mod_neo2-rc-spoof — Gate 1 observer/UI-state spoof for Jumper Bumblebee
 * USB-HID on DJI goggles.
 *
 * Reads the Bumblebee evdev node (name contains "Bumblebee"), maps the axes
 * with rc_core, enforces SB=N/S/M and SF=ARM interlock, and logs state.
 * When the flag file exists (and this is the dji_glasses process) it also
 * intercepts goggle RC getters and injects synthetic 13-byte 0x01/0x02 UI
 * stick frames. UI/state only: no RF, no air relay, no vendor code, no
 * /system writes. MIT, original code.
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <pthread.h>
#include <time.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <linux/input.h>
#include <dlfcn.h>

#include "../../api.h"
#include "rc_core.h"
#include "mod_event.h"

#define N2_LOG   "/data/local/tmp/odji/neo2-rc-spoof.log"
#define N2_STATE "/data/local/tmp/odji/neo2-rc-spoof.state"
#define N2_KILL  "/data/local/tmp/odji/rc-kill"
#define N2_SPOOF "/data/local/tmp/odji/neo2-rc-spoof-spoof"
/* Bench-only: inject the golden all-1024 calibration-neutral frame at 20 Hz even
 * without HID. Never use with aircraft/props; throttle 1024 is mid-throttle. */
#define N2_BENCH_NEUTRAL "/data/local/tmp/odji/neo2-rc-spoof-bench-neutral"
#define N2_VERSION "0.3.0-b1"

static volatile int g_run;
static pthread_t g_thread;
static int g_thread_started;
static rc_core_t g_core;
static int g_log_fd = -1;
static int g_injected;
static int g_inject_started_logged;

/* --- process gate + cached symbol resolution --------------------------- */
static char g_comm[64];
static int g_comm_ok = -1;

static void n2_log(const char *fmt, ...)
{
    char buf[512];
    va_list ap;
    if (g_log_fd < 0)
        g_log_fd = open(N2_LOG, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (g_log_fd < 0) return;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    if (n <= 0) return;
    if ((size_t)n >= sizeof buf) n = (int)sizeof buf - 1;
    if (n > 0 && buf[n - 1] != '\n') buf[n++] = '\n';
    (void)!write(g_log_fd, buf, (size_t)n);
}

static int read_self_comm(char *buf, size_t cap)
{
    if (!buf || cap == 0) return -1;
    buf[0] = '\0';
    int fd = open("/proc/self/comm", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    ssize_t n = read(fd, buf, cap - 1);
    close(fd);
    if (n <= 0) { buf[0] = '\0'; return -1; }
    buf[n] = '\0';
    while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == '\r'))
        buf[--n] = '\0';
    return 0;
}

/* LD_PRELOAD can be inherited by child processes; spoof getters only in the
 * main UI process. Reads /proc/self/comm once and caches the decision. */
static int ui_process_ok(void)
{
    if (g_comm_ok >= 0) return g_comm_ok;
    if (read_self_comm(g_comm, sizeof g_comm) != 0) g_comm[0] = '\0';
    g_comm_ok = rc_comm_is_ui(g_comm);
    return g_comm_ok;
}

static int spoof_active(void)
{
    if (!ui_process_ok()) return 0;
    return access(N2_SPOOF, F_OK) == 0 && access(N2_KILL, F_OK) != 0;
}

typedef struct {
    int (*get_type)(void *);
    int (*type_valid)(void *);
    int (*is_standard)(void *);
    int (*link_status)(void *);
    int (*gfsk_state)(const void *);
    void *(*rc_get_instance)(void);
    void (*update_rc_info)(void *, int);
    void *(*special_get_instance)(void);
    int (*special_remote)(void *, void *, void *, void *);
} n2_syms_t;

static n2_syms_t g_syms;
static volatile int g_syms_ready;

enum {
    HOOK_TYPE = 0, HOOK_VALID, HOOK_STD, HOOK_LINK, HOOK_GFSK, HOOK_COUNT
};
static volatile unsigned g_hook_hits[HOOK_COUNT];
static volatile int g_hook_last[HOOK_COUNT];
static int g_missing_logged[HOOK_COUNT];

static void log_missing_hook(int idx, const char *sym)
{
    if (g_missing_logged[idx]) return;
    g_missing_logged[idx] = 1;
    n2_log("symbol missing: %s (fail-closed fallback)", sym);
}

static void resolve_syms(void)
{
    if (g_syms_ready) return;
    g_syms.get_type = (int (*)(void *))dlsym(RTLD_NEXT,
        "_ZN20RCProductTypeManager9getRCTypeEv");
    g_syms.type_valid = (int (*)(void *))dlsym(RTLD_NEXT,
        "_ZN20RCProductTypeManager13isRCTypeValidEv");
    g_syms.is_standard = (int (*)(void *))dlsym(RTLD_NEXT,
        "_ZN20RCProductTypeManager20isStandardControllerEv");
    g_syms.link_status = (int (*)(void *))dlsym(RTLD_NEXT,
        "_ZN19RCConnectionHandler15getRcLinkStatusEv");
    g_syms.gfsk_state = (int (*)(const void *))dlsym(RTLD_NEXT,
        "_ZNK11GfskManager12getGfskStateEv");
    g_syms.rc_get_instance = (void *(*)(void))dlsym(RTLD_DEFAULT,
        "_ZN20RCProductTypeManager11getInstanceEv");
    g_syms.update_rc_info = (void (*)(void *, int))dlsym(RTLD_DEFAULT,
        "_ZN20RCProductTypeManager12updateRCInfoE7RC_TYPE");
    g_syms.special_get_instance = (void *(*)(void))dlsym(RTLD_DEFAULT,
        "_ZN14SpecialManager11getInstanceEv");
    g_syms.special_remote = (int (*)(void *, void *, void *, void *))dlsym(
        RTLD_DEFAULT,
        "_ZN14SpecialManager20specialRemoteControlEP17duss_event_clientP10duss_eventPv");
    n2_log("symbols getRCType=%d isRCTypeValid=%d isStandardController=%d "
           "getRcLinkStatus=%d getGfskState=%d updateRCInfo=%d "
           "specialRemoteControl=%d comm_ui=%d comm=%s",
           g_syms.get_type != NULL, g_syms.type_valid != NULL,
           g_syms.is_standard != NULL, g_syms.link_status != NULL,
           g_syms.gfsk_state != NULL, g_syms.update_rc_info != NULL,
           g_syms.special_remote != NULL, ui_process_ok(), g_comm);
    g_syms_ready = 1;
}

/* --- B1 identity spoof: interpose exported libapp_util getters ---------- */
/* These run in LD_PRELOAD context inside dji_glasses. When spoof is inactive
 * every wrapper forwards to the cached real symbol; a missing symbol is
 * logged and fails closed instead of silently pretending to be stock. */

__attribute__((visibility("default")))
int n2_rc_get_type(void *self) __asm__("_ZN20RCProductTypeManager9getRCTypeEv");
__attribute__((visibility("default")))
int n2_rc_get_type(void *self)
{
    if (spoof_active()) {
        g_hook_hits[HOOK_TYPE]++;
        g_hook_last[HOOK_TYPE] = 6; /* rc171 = FPV RC3 */
        return 6;
    }
    resolve_syms();
    if (g_syms.get_type) {
        int v = g_syms.get_type(self);
        g_hook_hits[HOOK_TYPE]++;
        g_hook_last[HOOK_TYPE] = v;
        return v;
    }
    log_missing_hook(HOOK_TYPE, "_ZN20RCProductTypeManager9getRCTypeEv");
    g_hook_hits[HOOK_TYPE]++;
    g_hook_last[HOOK_TYPE] = 0;
    return 0;
}

__attribute__((visibility("default")))
int n2_rc_type_valid(void *self) __asm__("_ZN20RCProductTypeManager13isRCTypeValidEv");
__attribute__((visibility("default")))
int n2_rc_type_valid(void *self)
{
    if (spoof_active()) {
        g_hook_hits[HOOK_VALID]++;
        g_hook_last[HOOK_VALID] = 1;
        return 1;
    }
    resolve_syms();
    if (g_syms.type_valid) {
        int v = g_syms.type_valid(self);
        g_hook_hits[HOOK_VALID]++;
        g_hook_last[HOOK_VALID] = v;
        return v;
    }
    log_missing_hook(HOOK_VALID, "_ZN20RCProductTypeManager13isRCTypeValidEv");
    g_hook_hits[HOOK_VALID]++;
    g_hook_last[HOOK_VALID] = 0;
    return 0;
}

__attribute__((visibility("default")))
int n2_rc_is_standard(void *self) __asm__("_ZN20RCProductTypeManager20isStandardControllerEv");
__attribute__((visibility("default")))
int n2_rc_is_standard(void *self)
{
    if (spoof_active()) {
        g_hook_hits[HOOK_STD]++;
        g_hook_last[HOOK_STD] = 0;
        return 0;
    }
    resolve_syms();
    if (g_syms.is_standard) {
        int v = g_syms.is_standard(self);
        g_hook_hits[HOOK_STD]++;
        g_hook_last[HOOK_STD] = v;
        return v;
    }
    log_missing_hook(HOOK_STD, "_ZN20RCProductTypeManager20isStandardControllerEv");
    g_hook_hits[HOOK_STD]++;
    g_hook_last[HOOK_STD] = 1; /* fail closed: treat as standard/restricted */
    return 1;
}

__attribute__((visibility("default")))
int n2_rc_link_status(void *self) __asm__("_ZN19RCConnectionHandler15getRcLinkStatusEv");
__attribute__((visibility("default")))
int n2_rc_link_status(void *self)
{
    if (spoof_active()) {
        g_hook_hits[HOOK_LINK]++;
        g_hook_last[HOOK_LINK] = 1;
        return 1;
    }
    resolve_syms();
    if (g_syms.link_status) {
        int v = g_syms.link_status(self);
        g_hook_hits[HOOK_LINK]++;
        g_hook_last[HOOK_LINK] = v;
        return v;
    }
    log_missing_hook(HOOK_LINK, "_ZN19RCConnectionHandler15getRcLinkStatusEv");
    g_hook_hits[HOOK_LINK]++;
    g_hook_last[HOOK_LINK] = 0;
    return 0;
}

__attribute__((visibility("default")))
int n2_gfsk_state(const void *self) __asm__("_ZNK11GfskManager12getGfskStateEv");
__attribute__((visibility("default")))
int n2_gfsk_state(const void *self)
{
    if (spoof_active()) {
        /* Value 4 is the existing findings assumption; raw getter semantics
         * are not proven as "connected/rf-up" from the local artifact. */
        g_hook_hits[HOOK_GFSK]++;
        g_hook_last[HOOK_GFSK] = 4;
        return 4;
    }
    resolve_syms();
    if (g_syms.gfsk_state) {
        int v = g_syms.gfsk_state(self);
        g_hook_hits[HOOK_GFSK]++;
        g_hook_last[HOOK_GFSK] = v;
        return v;
    }
    log_missing_hook(HOOK_GFSK, "_ZNK11GfskManager12getGfskStateEv");
    g_hook_hits[HOOK_GFSK]++;
    g_hook_last[HOOK_GFSK] = 0;
    return 0;
}

/* Force the internal product type + push DeviceRCInfo once per second.
 * WARNING: this mutates real internal state and can persist after the spoof
 * flag/rc-kill is removed until link loss/reconnect or process restart. */
static volatile unsigned long g_force_calls;
static int g_force_missing_logged;

static void force_identity(uint32_t now_ms)
{
    static uint32_t last;
    if (now_ms - last < 1000 && last != 0) return;
    last = now_ms;
    resolve_syms();
    if (!g_syms.rc_get_instance || !g_syms.update_rc_info) {
        if (!g_force_missing_logged) {
            g_force_missing_logged = 1;
            n2_log("force_identity skipped: RCProductTypeManager symbols missing");
        }
        return;
    }
    void *inst = g_syms.rc_get_instance();
    if (inst) {
        g_force_calls++;
        g_syms.update_rc_info(inst, 6);
    }
}

/* Call SpecialManager::specialRemoteControl directly with a packed synthetic
 * DUSS event. The callee ignores the event header cmd_id/cmd_set; hdr[0]=2 is
 * kept only as a cosmetic compatibility marker. len u32 is at +0x10, payload
 * at +0x14. Returns the callee status (0 = accepted, -1001 = rejected). */
static volatile unsigned long g_inject_ok;
static volatile unsigned long g_inject_fail;
static volatile unsigned long g_neutral_sent;
static volatile int g_last_special_ret;
static int g_inject_missing_logged;

static int inject_stick(const uint8_t payload[13])
{
    resolve_syms();
    if (!g_syms.special_get_instance || !g_syms.special_remote) {
        if (!g_inject_missing_logged) {
            g_inject_missing_logged = 1;
            n2_log("inject skipped: SpecialManager symbols missing");
        }
        g_inject_fail++;
        g_last_special_ret = -1;
        return -1;
    }
    void *self = g_syms.special_get_instance();
    if (!self) {
        g_inject_fail++;
        g_last_special_ret = -1;
        return -1;
    }
    n2_duss_event_t ev;
    memset(&ev, 0, sizeof ev);
    ev.hdr[0] = 2; /* cosmetic; specialRemoteControl does not read header ids */
    uint32_t len = N2_EVENT_PAYLOAD_LEN;
    memcpy(ev.hdr + N2_EVENT_LEN_OFFSET, &len, sizeof len);
    memcpy(ev.payload, payload, N2_EVENT_PAYLOAD_LEN);
    int ret = g_syms.special_remote(self, NULL, ev.hdr, NULL);
    g_last_special_ret = ret;
    if (ret == 0) g_inject_ok++; else g_inject_fail++;
    return ret;
}

static uint32_t mono_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000u + (uint64_t)ts.tv_nsec / 1000000u);
}

static int open_bumblebee(char *name_out, size_t name_len)
{
    char path[64], name[256];
    for (int i = 0; i < 32; i++) {
        snprintf(path, sizeof path, "/dev/input/event%d", i);
        int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) continue;
        memset(name, 0, sizeof name);
        if (ioctl(fd, EVIOCGNAME(sizeof name - 1), name) >= 0 &&
            strstr(name, "Bumblebee")) {
            if (name_out) snprintf(name_out, name_len, "%s", name);
            n2_log("opened %s name=%s", path, name);
            return fd;
        }
        close(fd);
    }
    return -1;
}

static void write_state_file(const rc_state_t *st)
{
    char buf[512];
    int n = snprintf(buf, sizeof buf,
        "valid=%d failsafe=%d armed=%d arm_switch=%d mode=%d "
        "roll=%.3f pitch=%.3f throttle=%.3f yaw=%.3f buttons=%08x\n",
        st->valid, st->failsafe, st->armed, st->arm_switch, st->mode,
        st->roll, st->pitch, st->throttle, st->yaw, st->buttons);
    if (n <= 0) return;
    int fd = open(N2_STATE, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) { (void)!write(fd, buf, (size_t)n); close(fd); }
}

static void *worker(void *arg)
{
    (void)arg;
    /* LD_PRELOAD is inherited by child processes; only the main UI process
     * may open Bumblebee evdev, write state/log or inject frames. */
    if (!ui_process_ok()) return NULL;
    resolve_syms();
    rc_config_t cfg;
    rc_config_default(&cfg);
    rc_core_init(&g_core, &cfg);
    n2_log("neo2-rc-spoof %s init; comm_ui=%d comm=%s",
           N2_VERSION, ui_process_ok(), g_comm);
    int fd = open_bumblebee(NULL, 0);
    char devname[256] = "";
    if (fd >= 0) {
        (void)devname;
    }
    uint32_t last_state_log = 0, last_scan = 0, last_inject = 0, last_diag_log = 0;
    rc_state_t prev;
    memset(&prev, 0, sizeof prev);
    prev.mode = -1;
    while (g_run) {
        uint32_t now = mono_ms();
        if (access(N2_KILL, F_OK) == 0) {
            rc_core_set_kill(&g_core, 1);
        } else {
            rc_core_set_kill(&g_core, 0);
        }
        if (fd < 0 && now - last_scan >= 500) {
            last_scan = now;
            fd = open_bumblebee(devname, sizeof devname);
        }
        if (fd >= 0) {
            struct pollfd pfd = { .fd = fd, .events = POLLIN };
            int pr = poll(&pfd, 1, 0);
            if (pr < 0 || (pfd.revents & (POLLERR | POLLHUP | POLLNVAL))) {
                n2_log("poll error/hangup; closing evdev");
                close(fd); fd = -1;
            }
        }
        if (fd >= 0) {
            struct input_event evs[32];
            ssize_t nr = read(fd, evs, sizeof evs);
            if (nr < 0 && errno != EAGAIN && errno != EWOULDBLOCK) {
                n2_log("read error/ENODEV; closing evdev");
                close(fd); fd = -1;
            } else if (nr > 0) {
                int n = (int)(nr / (ssize_t)sizeof(struct input_event));
                for (int i = 0; i < n; i++) {
                    struct input_event *ev = &evs[i];
                    if (ev->type == EV_ABS) {
                        rc_core_set_abs(&g_core, ev->code, ev->value, now);
                    } else if (ev->type == EV_KEY) {
                        uint32_t m = rc_key_to_mask((uint32_t)ev->code);
                        if (m) rc_core_set_key(&g_core, m, ev->value ? 1 : 0);
                    }
                }
            }
        }
        rc_core_set_link(&g_core, fd >= 0);
        rc_core_update(&g_core, now, &prev);
        /* log on change (~100 ms rate) or 1 s heartbeat */
        static rc_state_t last;
        static int have_last;
        int diff = !have_last ||
            last.mode != prev.mode || last.armed != prev.armed ||
            last.arm_switch != prev.arm_switch ||
            last.failsafe != prev.failsafe ||
            last.valid != prev.valid ||
            last.buttons != prev.buttons ||
            last.roll != prev.roll || last.pitch != prev.pitch ||
            last.throttle != prev.throttle || last.yaw != prev.yaw;
        if (diff || now - last_state_log >= 1000) {
            n2_log("st valid=%d fs=%d armed=%d sw=%d mode=%d "
                   "r=%.3f p=%.3f t=%.3f y=%.3f btn=%08x",
                   prev.valid, prev.failsafe, prev.armed, prev.arm_switch,
                   prev.mode, prev.roll, prev.pitch, prev.throttle, prev.yaw,
                   prev.buttons);
            write_state_file(&prev);
            last = prev;
            have_last = 1;
            last_state_log = now;
        }

        if (spoof_active()) {
            force_identity(now);
            int bench_neutral = access(N2_BENCH_NEUTRAL, F_OK) == 0;
            int can_inject = bench_neutral || fd >= 0 || g_injected;
            if (can_inject && now - last_inject >= 50) {
                uint8_t payload[13];
                int safe;
                if (bench_neutral) {
                    rc_build_neutral_payload(payload); /* bench-only all-1024 */
                    safe = 1;
                } else {
                    rc_build_stick_payload(&prev, payload);
                    safe = prev.failsafe || !prev.armed;
                }
                (void)inject_stick(payload);
                if (!g_inject_started_logged) {
                    g_inject_started_logged = 1;
                    n2_log("spoof injection started (%s, special_ret=%d)",
                           bench_neutral ? "bench-neutral-all1024" :
                           safe ? "control-neutral-unarmed-or-failsafe" :
                           "armed-live", g_last_special_ret);
                }
                g_injected = 1;
                last_inject = now;
            }
        } else if (g_injected) {
            /* Spoof disabled or rc-kill: send one control-neutral frame
             * (throttle low 364; not the all-1024 bench golden frame). */
            rc_state_t zero;
            memset(&zero, 0, sizeof zero);
            zero.mode = prev.mode;
            uint8_t payload[13];
            rc_build_stick_payload(&zero, payload);
            (void)inject_stick(payload);
            g_injected = 0;
            g_neutral_sent++;
            n2_log("spoof disabled; sent control-neutral (ok=%lu fail=%lu "
                   "neutral=%lu) note: forced internal RC type may persist "
                   "until link loss/reconnect or restart",
                   g_inject_ok, g_inject_fail, g_neutral_sent);
        }

        if (now - last_diag_log >= 1000) {
            last_diag_log = now;
            n2_log("diag comm_ui=%d syms=%d hooks type=%d(%u) valid=%d(%u) "
                   "std=%d(%u) link=%d(%u) gfsk=%d(%u) inject ok=%lu fail=%lu "
                   "neutral=%lu force=%lu last_special_ret=%d",
                   ui_process_ok(), (int)g_syms_ready,
                   g_hook_last[HOOK_TYPE], g_hook_hits[HOOK_TYPE],
                   g_hook_last[HOOK_VALID], g_hook_hits[HOOK_VALID],
                   g_hook_last[HOOK_STD], g_hook_hits[HOOK_STD],
                   g_hook_last[HOOK_LINK], g_hook_hits[HOOK_LINK],
                   g_hook_last[HOOK_GFSK], g_hook_hits[HOOK_GFSK],
                   g_inject_ok, g_inject_fail, g_neutral_sent, g_force_calls,
                   g_last_special_ret);
        }
        usleep(5 * 1000);
    }
    if (fd >= 0) close(fd);
    n2_log("neo2-rc-spoof observer exit");
    return NULL;
}

static int mod_init(void)
{
    if (g_run) return 0;
    /* Do not start worker/thread in non-UI children that inherit LD_PRELOAD;
     * interposed getters still forward to real symbols when spoof is inactive. */
    if (!ui_process_ok()) return 0;
    resolve_syms();
    g_run = 1;
    g_thread_started = 0;
    if (pthread_create(&g_thread, NULL, worker, NULL) != 0) {
        g_run = 0;
        n2_log("pthread_create failed");
        return 1;
    }
    g_thread_started = 1;
    return 0;
}

static void mod_exit(void)
{
    g_run = 0;
    if (g_thread_started && !pthread_equal(pthread_self(), g_thread)) {
        (void)pthread_join(g_thread, NULL);
        g_thread_started = 0;
    }
}

static int mod_register_menu(const char *label, odji_menu_cb cb, void *ud)
{
    (void)cb; (void)ud;
    n2_log("menu register requested (%s)", label ? label : "?");
    return 0;
}

static const odji_mod_t MOD = {
    .name = "neo2-rc-spoof",
    .version = N2_VERSION,
    .api_version = ODJI_MOD_API_VERSION,
    .init = mod_init,
    .exit = mod_exit,
    .register_menu = mod_register_menu,
};

ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void)
{
    return &MOD;
}
