/*
 * Correction of a worn (burnt-in) screen: a gain per pixel and colour, applied to the
 * finished frame. The Screen Test app (tools/screentest) writes the map into its own data
 * folder; deleting the file, or uninstalling the app, turns the correction off.
 *
 * File: 8 bytes "R8GAIN2\n", 8 bytes of settings, then width * height * 4 bytes R G B x,
 * top row first. Gain = (byte + 1) / 256, so 255 leaves a colour as it is. Red and green
 * bytes under SF_MIN are raised to it: no file can turn the screen black.
 *
 * Settings, for screens whose blue is nearly gone (16 0 0 = none of this):
 *   boost  blue * boost / 16, at most full power. What a weak blue can still show, in dark
 *          and middle tones, it shows in proportion.
 *   warm   Where that is not enough (blue above the knee 255 * 16 / boost), the white part
 *          of a colour loses this much green / 256: it turns warm instead of yellow-green.
 *          Colours without red or without blue stay as they are.
 *   lift   Blue / 256 that is shown as red, and 5/8 of that as green, where there is less
 *          of them: blue things stay visible.
 */
#ifndef R800_SCREENFIX_H
#define R800_SCREENFIX_H
#include <arm_neon.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define SF_MAGIC "R8GAIN2\n"
#define SF_HEAD 16
#define SF_MIN 38          /* 15 % */

struct screenfix {
	uint8_t *map;          /* w * h * 4 */
	uint8_t boost, warm, lift;
	int on;
	int seen;              /* a file was looked at: the fields below describe it */
	ino_t ino;
	off_t size;
	struct timespec mtime;
};

/* Follow the file. Cheap enough for every frame (one stat). Returns 1 if it changed. */
static int sf_poll(struct screenfix *s, const char *path, unsigned int w, unsigned int h)
{
	const size_t n = (size_t)w * h * 4;
	struct stat st;
	char head[SF_HEAD];
	size_t got = 0, i;
	ssize_t r;
	int fd;

	if (stat(path, &st)) {
		int was = s->seen;
		s->seen = s->on = 0;
		return was;
	}
	if (s->seen && st.st_ino == s->ino && st.st_size == s->size &&
	    st.st_mtim.tv_sec == s->mtime.tv_sec && st.st_mtim.tv_nsec == s->mtime.tv_nsec)
		return 0;
	s->seen = 1;
	s->ino = st.st_ino;
	s->size = st.st_size;
	s->mtime = st.st_mtim;
	s->on = 0;
	if (!S_ISREG(st.st_mode) || (size_t)st.st_size != n + SF_HEAD)
		return 1;
	if (!s->map && !(s->map = malloc(n)))
		return 1;
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return 1;
	if (read(fd, head, SF_HEAD) == SF_HEAD && !memcmp(head, SF_MAGIC, 8))
		while (got < n && (r = read(fd, s->map + got, n - got)) > 0)
			got += (size_t)r;
	close(fd);
	if (got != n)
		return 1;
	for (i = 0; i < n; i++)
		if (i % 4 < 2 && s->map[i] < SF_MIN)
			s->map[i] = SF_MIN;
	s->boost = (uint8_t)head[8] < 16 ? 16 : (uint8_t)head[8];
	s->warm = (uint8_t)head[9] > 192 ? 192 : (uint8_t)head[9];
	s->lift = (uint8_t)head[10];
	s->on = 1;
	return 1;
}

/* RGBA in, RGBA out, strides in pixels. The fourth byte is copied. */
static void sf_apply(const struct screenfix *s, const uint32_t *src, unsigned int sstride,
		     uint32_t *dst, unsigned int dstride, unsigned int w, unsigned int h)
{
	const unsigned int boost = s->boost, warm = s->warm, lift = s->lift, lift2 = lift * 5 / 8;
	const unsigned int knee = 255 * 16 / boost;
	const uint8x8_t vboost = vdup_n_u8(s->boost), vwarm = vdup_n_u8(s->warm);
	const uint8x8_t vlift = vdup_n_u8(s->lift), vlift2 = vdup_n_u8((uint8_t)lift2);
	const uint8x16_t vknee = vdupq_n_u8((uint8_t)knee);
	unsigned int x, y, k;

#define SF_MUL(a, b) vcombine_u8(vrshrn_n_u16(vmull_u8(vget_low_u8(a), b), 8), \
				 vrshrn_n_u16(vmull_u8(vget_high_u8(a), b), 8))
	for (y = 0; y < h; y++) {
		const uint8_t *i = (const uint8_t *)(src + (size_t)y * sstride);
		const uint8_t *g = s->map + (size_t)y * w * 4;
		uint8_t *o = (uint8_t *)(dst + (size_t)y * dstride);

		for (x = 0; x + 16 <= w; x += 16, i += 64, g += 64, o += 64) {
			uint8x16x4_t p = vld4q_u8(i), m = vld4q_u8(g);
			uint8x16_t r = p.val[0], b = p.val[2];
			uint8x16_t miss = vminq_u8(vqsubq_u8(b, vknee), r);

			p.val[1] = vqsubq_u8(p.val[1], SF_MUL(miss, vwarm));
			p.val[0] = vmaxq_u8(r, SF_MUL(b, vlift));
			p.val[1] = vmaxq_u8(p.val[1], SF_MUL(b, vlift2));
			p.val[2] = vcombine_u8(vqrshrn_n_u16(vmull_u8(vget_low_u8(b), vboost), 4),
					       vqrshrn_n_u16(vmull_u8(vget_high_u8(b), vboost), 4));
			for (k = 0; k < 3; k++) {
				uint8x8_t lo = vget_low_u8(p.val[k]), hi = vget_high_u8(p.val[k]);
				/* c * (g + 1), at most 65280 */
				uint16x8_t a = vaddw_u8(vmull_u8(lo, vget_low_u8(m.val[k])), lo);
				uint16x8_t c = vaddw_u8(vmull_u8(hi, vget_high_u8(m.val[k])), hi);
				p.val[k] = vcombine_u8(vrshrn_n_u16(a, 8), vrshrn_n_u16(c, 8));
			}
			vst4q_u8(o, p);
		}
		for (; x < w; x++, i += 4, g += 4, o += 4) {
			unsigned int c[3] = { i[0], i[1], i[2] }, miss = c[2] > knee ? c[2] - knee : 0, l;

			miss = ((miss < c[0] ? miss : c[0]) * warm + 128) >> 8;
			c[1] = c[1] > miss ? c[1] - miss : 0;
			l = (c[2] * lift + 128) >> 8;
			c[0] = c[0] > l ? c[0] : l;
			l = (c[2] * lift2 + 128) >> 8;
			c[1] = c[1] > l ? c[1] : l;
			c[2] = (c[2] * boost + 8) >> 4;
			c[2] = c[2] > 255 ? 255 : c[2];
			for (k = 0; k < 3; k++)
				o[k] = (uint8_t)((c[k] * (g[k] + 1) + 128) >> 8);
			o[3] = i[3];
		}
	}
#undef SF_MUL
}
#endif
