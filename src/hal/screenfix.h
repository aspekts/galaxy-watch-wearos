/*
 * Correction of a worn (burnt-in) screen: a gain per pixel and colour, applied to the
 * finished frame. The Screen Test app (tools/screentest) writes the map into its own data
 * folder; deleting the file, or uninstalling the app, turns the correction off.
 *
 * File: 8 bytes "R8GAIN1\n", then width * height * 4 bytes R G B x, top row first.
 * Gain = (byte + 1) / 256, so 255 leaves a colour as it is. Bytes under SF_MIN are
 * raised to it: no file can turn the screen black.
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

#define SF_MAGIC "R8GAIN1\n"
#define SF_MIN 38          /* 15 % */

struct screenfix {
	uint8_t *map;          /* w * h * 4 */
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
	char magic[8];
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
	if (!S_ISREG(st.st_mode) || (size_t)st.st_size != n + 8)
		return 1;
	if (!s->map && !(s->map = malloc(n)))
		return 1;
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return 1;
	if (read(fd, magic, 8) == 8 && !memcmp(magic, SF_MAGIC, 8))
		while (got < n && (r = read(fd, s->map + got, n - got)) > 0)
			got += (size_t)r;
	close(fd);
	if (got != n)
		return 1;
	for (i = 0; i < n; i++)
		if (s->map[i] < SF_MIN)
			s->map[i] = SF_MIN;
	s->on = 1;
	return 1;
}

/* RGBA in, RGBA out, strides in pixels. The fourth byte is copied. */
static void sf_apply(const struct screenfix *s, const uint32_t *src, unsigned int sstride,
		     uint32_t *dst, unsigned int dstride, unsigned int w, unsigned int h)
{
	unsigned int x, y, k;

	for (y = 0; y < h; y++) {
		const uint8_t *i = (const uint8_t *)(src + (size_t)y * sstride);
		const uint8_t *g = s->map + (size_t)y * w * 4;
		uint8_t *o = (uint8_t *)(dst + (size_t)y * dstride);

		for (x = 0; x + 16 <= w; x += 16, i += 64, g += 64, o += 64) {
			uint8x16x4_t p = vld4q_u8(i), m = vld4q_u8(g);
			for (k = 0; k < 3; k++) {
				uint8x8_t lo = vget_low_u8(p.val[k]), hi = vget_high_u8(p.val[k]);
				/* c * (g + 1), at most 65280 */
				uint16x8_t a = vaddw_u8(vmull_u8(lo, vget_low_u8(m.val[k])), lo);
				uint16x8_t b = vaddw_u8(vmull_u8(hi, vget_high_u8(m.val[k])), hi);
				p.val[k] = vcombine_u8(vrshrn_n_u16(a, 8), vrshrn_n_u16(b, 8));
			}
			vst4q_u8(o, p);
		}
		for (; x < w; x++, i += 4, g += 4, o += 4) {
			for (k = 0; k < 3; k++)
				o[k] = (uint8_t)((i[k] * (g[k] + 1) + 128) >> 8);
			o[3] = i[3];
		}
	}
}
#endif
