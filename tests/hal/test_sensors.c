/*
 * Runs sensors_r800.c, the real file, against a made-up sensor hub and clock (tests/hal/run.sh).
 * It shows who gets heart-rate readings and how long the sensor's light is on. It cannot show
 * that the real hub or Health Services behaves like this.
 */
#define _GNU_SOURCE
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <linux/input.h>
#include <android/log.h>

static int t_open(const char *path, int flags);
static int t_ioctl(int fd, unsigned long req, void *arg);
static int t_clock(clockid_t c, struct timespec *t);
static int t_poll(struct pollfd *p, nfds_t n, int timeout);
static ssize_t t_write(int fd, const void *buf, size_t n);
#define open(path, flags) t_open(path, flags)
#define ioctl(fd, req, arg) t_ioctl(fd, (unsigned long)(req), (void *)(arg))
#define clock_gettime t_clock
#define poll(p, n, t) t_poll(p, n, t)
#define write(fd, b, n) t_write(fd, b, n)
#define __android_log_print(p, t, ...) ((void)0)
#include "../../src/hal/sensors_r800.c"
#undef open
#undef ioctl
#undef poll
#undef write

#define S 1000000000LL
#define HR_BIT (1LL << 20)
enum { FD_MASK = 900, FD_DELAY, FD_LOCK, FD_UNLOCK };

static int64_t now = 100 * S, stop_at, lit_ns, lit_since;
static long long mask = 1LL << 18;      /* a bit of Tizen's, never ours to change */
static int hr_pipe[2], locked, contact = 1;

static int t_open(const char *path, int flags)
{
	(void)flags;
	if (!strcmp(path, "/dev/input/event0")) return hr_pipe[0];
	if (strstr(path, "ssp_sensor/enable")) return (flags & O_WRONLY) ? FD_MASK : open("/dev/null", O_RDONLY);
	if (strstr(path, "poll_delay")) return FD_DELAY;
	if (strstr(path, "wake_unlock")) return FD_UNLOCK;
	if (strstr(path, "wake_lock")) return FD_LOCK;
	errno = ENOENT;
	return -1;
}
static int t_ioctl(int fd, unsigned long req, void *arg)
{
	(void)req;
	if (fd != hr_pipe[0]) return -1;
	strcpy(arg, "hrm_lib_sensor");
	return 0;
}
static int t_clock(clockid_t c, struct timespec *t)
{
	(void)c;
	t->tv_sec = now / S; t->tv_nsec = now % S;
	return 0;
}
static ssize_t t_write(int fd, const void *buf, size_t n)
{
	if (fd == FD_MASK) {
		long long m = atoll(buf);
		if ((m & HR_BIT) && !(mask & HR_BIT)) lit_since = now;
		if (!(m & HR_BIT) && (mask & HR_BIT)) lit_ns += now - lit_since;
		mask = m;
		return n;
	}
	if (fd == FD_DELAY) { assert(atoll(buf) == S); return n; }
	if (fd == FD_LOCK) { assert(!locked); locked = 1; return n; }
	if (fd == FD_UNLOCK) { locked = 0; return n; }
	return write(fd, buf, n);
}
/* the hub: a frame a second while its heart rate is on, 0 for the first five seconds */
static int t_poll(struct pollfd *p, nfds_t n, int timeout)
{
	int r = poll(p, n, 0);
	if (r) return r;
	if (now >= stop_at) { errno = EIO; return -1; }
	int64_t left = stop_at - now, step = timeout >= 0 && timeout * 1000000LL < left ? timeout * 1000000LL : left;
	if (!(mask & HR_BIT) || step < S) { now += step; return 0; }
	now += S;
	int bpm = contact && now - lit_since > 5 * S ? 70 : 0;
	struct input_event e[2] = { { .type = EV_REL, .code = REL_X, .value = bpm + 1 },
				    { .type = EV_SYN, .code = SYN_REPORT } };
	assert(write(hr_pipe[1], e, sizeof(e)) == sizeof(e));
	return poll(p, n, 0);
}

static struct sensors_poll_device_1 *dev;
static int got[N_HANDLES], zero[N_HANDLES];
static void run(int64_t seconds)
{
	sensors_event_t ev[4];
	int n;
	memset(got, 0, sizeof(got)); memset(zero, 0, sizeof(zero));
	if (mask & HR_BIT) lit_since = now;
	lit_ns = 0; stop_at = now + seconds * S;
	while ((n = dev->poll(&dev->v0, ev, 4)) > 0)
		for (int i = 0; i < n; i++) {
			assert(ev[i].type == SENSOR_TYPE_HEART_RATE);
			assert(ev[i].heart_rate.bpm == 70 || ev[i].heart_rate.bpm == 0);
			got[ev[i].sensor]++;
			zero[ev[i].sensor] += ev[i].heart_rate.bpm == 0;
		}
	assert(n == -EIO && now == stop_at);
	if (mask & HR_BIT) lit_ns += now - lit_since;
	printf("  %5lld s: normal %d, wake-up %d readings, light on %lld s\n", (long long)seconds,
	       got[H_HR], got[H_HR_WAKE], (long long)(lit_ns / S));
}
static void set(int h, int on, int64_t period)
{
	if (on) assert(!dev->batch(dev, h, 0, period, 0));
	assert(!dev->activate(&dev->v0, h, on));
}

int main(void)
{
	setbuf(stdout, NULL);
	assert(!pipe2(hr_pipe, O_NONBLOCK));
	const struct sensor_t *list;
	int n = get_sensors_list(NULL, &list);
	assert(n == N_HANDLES - 1);
	for (int i = 0; i < n; i++) assert(list[i].handle == i + 1);
	assert(list[H_HR - 1].type == SENSOR_TYPE_HEART_RATE && !(list[H_HR - 1].flags & SENSOR_FLAG_WAKE_UP));
	assert(list[H_HR_WAKE - 1].type == SENSOR_TYPE_HEART_RATE && (list[H_HR_WAKE - 1].flags & SENSOR_FLAG_WAKE_UP));
	assert(!open_sensors(&HAL_MODULE_INFO_SYM.common, SENSORS_HARDWARE_POLL, (struct hw_device_t **)&dev));

	puts("nobody asks: the light stays off");
	run(3600); assert(!got[H_HR] && !got[H_HR_WAKE] && !lit_ns);

	puts("every 10 minutes: short bursts");
	set(H_HR, 1, 600 * S);
	run(3600); assert(got[H_HR] == 6 && !zero[H_HR] && !got[H_HR_WAKE] && lit_ns <= 90 * S);

	puts("no contact: gives up each time");
	contact = 0; run(3600); assert(!got[H_HR] && lit_ns <= 6 * 46 * S); contact = 1;

	puts("off the wrist: the light stays off");
	run(60); offbody_state = 0; run(3600); assert(!got[H_HR] && !lit_ns); offbody_state = 1;

	puts("a workout next to it: every second, and still one per 10 minutes for the other");
	set(H_HR_WAKE, 1, S);
	run(3600); assert(got[H_HR_WAKE] >= 3590 && got[H_HR] >= 5 && got[H_HR] <= 7 && !zero[H_HR]);

	puts("workout over: bursts again");
	set(H_HR_WAKE, 0, 0);
	assert(!(mask & HR_BIT));
	run(3600); assert(got[H_HR] >= 5 && got[H_HR] <= 6 && !got[H_HR_WAKE] && lit_ns <= 90 * S);

	puts("only the wake-up sensor, slow, asked for while off; then all off in the middle of a burst");
	set(H_HR, 0, 0);
	set(H_HR_WAKE, 1, 600 * S);
	run(1790); assert(!locked && got[H_HR_WAKE] == 3 && !got[H_HR]);
	run(13); assert(mask & HR_BIT); assert(locked);
	set(H_HR_WAKE, 0, 0);
	assert(!(mask & HR_BIT) && !locked);
	run(3600); assert(!got[H_HR_WAKE] && !lit_ns);
	assert(mask == 1LL << 18 || mask == 0);
	puts("sensors: ok");
	return 0;
}
