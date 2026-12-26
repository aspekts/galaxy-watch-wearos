/*
 * Runs hwcomposer_r800.c, the real file, with a made-up screen, memory allocator and
 * settings, on an ARM emulator (tests/hal/run.sh). It shows that the correction does what
 * the app's preview shows and that every failure ends in the uncorrected picture. It cannot
 * show how long a frame takes on the watch or that its DECON accepts the buffers.
 */
#include <assert.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/system_properties.h>
#include <android/log.h>
#include <hardware/gralloc.h>

static int t_ioctl(int fd, unsigned long req, void *arg);
static int t_get(const char *k, char *v);
static int t_set(const char *k, const char *v);
static int t_open(const struct hw_module_t *m, struct alloc_device_t **d);
#define ioctl(fd, req, arg) t_ioctl(fd, (unsigned long)(req), (void *)(uintptr_t)(arg))
#define __system_property_get t_get
#define __system_property_set t_set
#define __android_log_write(p, t, m) ((void)(p), (void)(t), (void)(m))
#define gralloc_open t_open
#define SF_FILE "gains"
#include "../../src/hal/hwcomposer_r800.c"
#undef ioctl

#define W 360
#define H 360
#define STRIDE 384

static char props[8][2][96];
static int t_get(const char *k, char *v)
{
	for (int i = 0; i < 8; i++)
		if (!strcmp(props[i][0], k)) { strcpy(v, props[i][1]); return (int)strlen(v); }
	v[0] = 0;
	return 0;
}
static int t_set(const char *k, const char *v)
{
	int i = 0;
	while (props[i][0][0] && strcmp(props[i][0], k)) i++;
	assert(i < 8);
	strcpy(props[i][0], k); strcpy(props[i][1], v);
	return 0;
}

/* a buffer: handle ints as gralloc.exynos5 lays them out, as far as the composer reads */
struct buf { native_handle_t h; int data[8]; uint32_t *mem; int locked; };
static int allocs, alloc_fail_at = -1, lock_fail, wc_errno, wc_calls, unlocks;
static uint32_t shown[H][W];
static const void *shown_buf;

static struct buf *newbuf(void)
{
	struct buf *b = calloc(1, sizeof(*b));
	b->h.version = sizeof(native_handle_t); b->h.numFds = 1; b->h.numInts = 7;
	b->data[0] = open("/dev/null", O_RDWR);
	b->data[1] = HAL_PIXEL_FORMAT_RGBA_8888; b->data[2] = W; b->data[3] = H; b->data[4] = STRIDE;
	b->mem = calloc(STRIDE * H, 4);
	return b;
}
static struct buf *all[16];
static int t_alloc(alloc_device_t *d, int w, int h, int fmt, int usage, buffer_handle_t *o, int *stride)
{
	(void)d; (void)usage;
	assert(w == W && h == H && fmt == HAL_PIXEL_FORMAT_RGBA_8888);
	if (allocs == alloc_fail_at) return -ENOMEM;
	all[allocs] = newbuf(); *o = &all[allocs++]->h; *stride = STRIDE;
	return 0;
}
static alloc_device_t adev = { .alloc = t_alloc };
static int t_open(const struct hw_module_t *m, struct alloc_device_t **d) { (void)m; *d = &adev; return 0; }
static int t_lock(gralloc_module_t const *m, buffer_handle_t h, int u, int l, int t, int w, int ht, void **v)
{
	struct buf *b = (struct buf *)h;
	(void)m; (void)u; (void)l; (void)t; (void)w; (void)ht;
	if (lock_fail) return -EINVAL;
	b->locked++; *v = b->mem;
	return 0;
}
static int t_unlock(gralloc_module_t const *m, buffer_handle_t h) { (void)m; ((struct buf *)h)->locked--; unlocks++; return 0; }
static gralloc_module_t gm = { .lock = t_lock, .unlock = t_unlock };

static struct buf *target;
static int t_ioctl(int fd, unsigned long req, void *arg)
{
	(void)fd;
	if (req == (unsigned long)R800_S3CFB_WIN_CONFIG) {
		struct r800_win_config_data *d = arg;
		const struct buf *b = NULL;
		int p[2];
		wc_calls++;
		for (int i = 0; i < 16; i++) if (all[i] && all[i]->data[0] == d->config[0].fd_idma[0]) b = all[i];
		if (target->data[0] == d->config[0].fd_idma[0]) b = target;
		assert(b && !b->locked && d->config[0].src.f_w == STRIDE);
		if (wc_errno && b != target) { errno = wc_errno; return -1; }
		for (int y = 0; y < H; y++) memcpy(shown[y], b->mem + y * STRIDE, W * 4);
		shown_buf = b;
		assert(!pipe(p)); close(p[1]);          /* readable end: a fence that has signalled */
		d->retire_fence = p[0];
		return 0;
	}
	errno = EINVAL;
	return -1;
}

static struct r800_hwc *hwc(void)
{
	struct r800_hwc *h = calloc(1, sizeof(*h));
	h->fb_fd = 100; h->zerocopy = 1; h->gralloc = &gm; h->power_mode = HWC_POWER_MODE_NORMAL;
	h->var.xres = W; h->var.yres = H; h->var.bits_per_pixel = 32;
	pthread_mutex_init(&h->doze_lock, NULL); pthread_cond_init(&h->doze_cond, NULL);
	allocs = 0; alloc_fail_at = -1; lock_fail = wc_errno = 0;
	memset(all, 0, sizeof(all));
	return h;
}

static void frame(struct r800_hwc *h)
{
	struct { hwc_display_contents_1_t c; hwc_layer_1_t l[2]; } f;
	hwc_display_contents_1_t *d[1] = { &f.c };
	int p[2];
	memset(&f, 0, sizeof(f));
	f.c.numHwLayers = 2;
	g_stride = 0;
	f.l[0].compositionType = HWC_FRAMEBUFFER; f.l[0].flags = HWC_SKIP_LAYER;
	f.l[1].compositionType = HWC_FRAMEBUFFER_TARGET; f.l[1].handle = &target->h;
	assert(!pipe(p)); close(p[1]);
	f.l[0].acquireFenceFd = -1; f.l[1].acquireFenceFd = p[0];
	memset(shown, 0x55, sizeof(shown)); shown_buf = NULL;
	assert(!r800_prepare(&h->base, 1, d));
	assert(!r800_set(&h->base, 1, d));
	assert(f.l[1].acquireFenceFd == -1);
	assert(!target->locked);
	if (f.c.retireFenceFd >= 0) close(f.c.retireFenceFd);
}

static uint8_t gains[16 + W * H * 4];
static void put_gains(size_t n)
{
	int fd = open("gains.new", O_WRONLY | O_CREAT | O_TRUNC, 0644);
	assert(fd >= 0 && write(fd, gains, n) == (ssize_t)n);
	close(fd);
	assert(!rename("gains.new", SF_FILE));
}
static int max(int a, int b) { return a > b ? a : b; }
/* the settings, written the way Correction.java has them */
static void model(int *c)
{
	int boost = max(gains[8], 16), warm = gains[9], lift = gains[10], b = c[2];
	int miss = b - 255 * 16 / boost;
	miss = max(0, miss < c[0] ? miss : c[0]);
	c[1] = max(c[1] - ((miss * warm + 128) >> 8), (b * (lift * 5 / 8) + 128) >> 8);
	c[0] = max(c[0], (b * lift + 128) >> 8);
	c[2] = (b * boost + 8) >> 4;
	if (c[2] > 255) c[2] = 255;
}
static void expect(int corrected)
{
	for (int y = 0; y < H; y++)
		for (int x = 0; x < W; x++) {
			const uint8_t *i = (uint8_t *)&target->mem[y * STRIDE + x], *o = (uint8_t *)&shown[y][x];
			const uint8_t *g = gains + 16 + (y * W + x) * 4;
			int c[4] = { i[0], i[1], i[2], i[3] };
			if (corrected) model(c);
			for (int k = 0; k < 4; k++) {
				int gg = k < 2 && g[k] < SF_MIN ? SF_MIN : g[k];
				int want = corrected && k < 3 ? (c[k] * (gg + 1) + 128) >> 8 : c[k];
				if (o[k] != want) {
					printf("pixel %d,%d colour %d: %d instead of %d\n", x, y, k, o[k], want);
					exit(1);
				}
			}
		}
}
static int fds(void)
{
	int n = 0;
	for (int i = 0; i < 1024; i++) n += fcntl(i, F_GETFD) >= 0;
	return n;
}

int main(void)
{
	struct r800_hwc *h = hwc();
	int n;

	unlink(SF_FILE);
	target = newbuf();
	srand(1);
	for (n = 0; n < STRIDE * H; n++) target->mem[n] = (uint32_t)rand() * 2654435761u;
	for (n = 0; n < (int)sizeof(gains); n++) gains[n] = (uint8_t)(rand() >> 7);
	gains[16] = 255; gains[17] = 0; gains[18] = 0;
	memcpy(gains, "R8GAIN2\n", 8); gains[8] = 16; gains[9] = gains[10] = 0;

	frame(h); expect(0); assert(shown_buf == target && !allocs);
	puts("ok   no file: the frame itself is shown, nothing allocated");

	put_gains(sizeof(gains)); frame(h); expect(1); assert(allocs == 3 && shown_buf != target);
	n = fds();
	for (int i = 0; i < 310; i++) frame(h);
	expect(1); assert(fds() - n <= 2);
	puts("ok   file: every pixel as in the app's preview, no file descriptor left over");
	{ char v[92]; t_get(SF_STARTS, v); assert(!strcmp(v, "0")); }

	for (int i = 0; i < 6; i++) {
		static const uint8_t t[6][3] = { {112, 110, 90}, {16, 192, 0}, {255, 0, 255}, {17, 1, 1}, {100, 192, 255}, {0, 60, 40} };
		memcpy(gains + 8, t[i], 3); put_gains(sizeof(gains)); frame(h); expect(1);
	}
	puts("ok   weak blue: boost, warm white and lift as in the app's preview");
	gains[16 + 4 * 5000] ^= 0x40; put_gains(sizeof(gains)); frame(h); expect(1);
	puts("ok   changed file: used with the next frame");
	unlink(SF_FILE); frame(h); expect(0); assert(shown_buf == target);
	puts("ok   file gone: off with the next frame");
	put_gains(sizeof(gains) - 4); frame(h); expect(0);
	gains[0] = 'X'; put_gains(sizeof(gains)); frame(h); expect(0); gains[0] = 'R';
	puts("ok   short or foreign file: off");

	put_gains(sizeof(gains)); lock_fail = 1; frame(h); expect(0); lock_fail = 0; frame(h); expect(1);
	puts("ok   memory cannot be read once: that frame uncorrected, the next one corrected");
	wc_errno = EINVAL; frame(h); expect(0); assert(h->zerocopy == 1 && h->fix_state == -1);
	n = wc_calls; frame(h); expect(0); assert(wc_calls == n + 1);
	puts("ok   screen refuses the buffer: uncorrected from then on, normal path untouched");

	h = hwc(); alloc_fail_at = 1; frame(h); expect(0); frame(h); expect(0); assert(h->fix_state == -1);
	puts("ok   no memory: uncorrected");
	t_set(SF_STARTS, "0");
	for (int i = 0; i < 2; i++) { h = hwc(); frame(h); expect(1); }     /* two starts, both cut short */
	h = hwc(); frame(h); expect(0); assert(!allocs);
	puts("ok   two starts that did not last: off for the rest of this boot");
	{
		struct timespec a, b;
		struct screenfix s = { 0 };
		static uint32_t in[W * H], out[W * H];
		assert(sf_poll(&s, SF_FILE, W, H) == 1 && s.on);
		clock_gettime(CLOCK_MONOTONIC, &a);
		for (int i = 0; i < 50; i++) sf_apply(&s, in, W, out, W, W, H);
		clock_gettime(CLOCK_MONOTONIC, &b);
		printf("     (%ld us a frame in this emulator)\n",
		       ((b.tv_sec - a.tv_sec) * 1000000L + (b.tv_nsec - a.tv_nsec) / 1000) / 50);
	}
	unlink(SF_FILE);
	return 0;
}
