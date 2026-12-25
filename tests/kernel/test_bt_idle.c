/*
 * Host test for drivers/misc/r800-bt-power.c: the real driver source is included
 * below and run against a small model of the SICD busy list (exynos-cpupm.c).
 * Built and run by tests/kernel/run.sh.
 */
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int gpio[8]; static unsigned long long busy; static int nr_ip = 3; /* others came first */
static int en_seen_not_busy, fail_rfkill;
static bool sicd_allowed(void) { return !busy; }

/* model of exynos-cpupm.c: registering marks the entry busy; bad index ignored */
static int exynos_get_idle_ip_index(const char *n) { if (strcmp(n, "bluetooth")) abort(); busy |= 1ull << nr_ip; return nr_ip++; }
static void exynos_update_ip_idle_status(int i, int idle) { if (i < 0 || i >= nr_ip) return; if (idle) busy &= ~(1ull << i); else busy |= 1ull << i; }

#define DEFINE_MUTEX(x) int x
#define mutex_lock(x) do { if ((*(x))++) abort(); } while (0)
#define mutex_unlock(x) do { if (--(*(x))) abort(); } while (0)
#define lockdep_assert_held(x) do { if (!*(x)) abort(); } while (0)
#define pr_info(...) (void)0
#define dev_info(...) (void)0
#define dev_err(...) (void)0
#define msleep(x) (void)(x)
static void gpio_set_value(int g, int v) { gpio[g] = v; if (g == 1 && v && sicd_allowed()) en_seen_not_busy = 1; }
#define gpio_is_valid(g) ((g) >= 0)
#define GPIOF_OUT_INIT_LOW 0
#define GFP_KERNEL 0
#define RFKILL_TYPE_BLUETOOTH 2
#define __init
#define THIS_MODULE 0
#define MODULE_LICENSE(x)
#define MODULE_PARM_DESC(a, b)
#define module_platform_driver(x) struct platform_driver *the_driver = &x
struct kernel_param { void *arg; };
struct kernel_param_ops { int (*set)(const char *, const struct kernel_param *); int (*get)(char *, const struct kernel_param *); };
#define module_param_cb(n, o, a, m) static const struct kernel_param_ops *param_ops = o; static struct kernel_param param = { a }
static int param_set_bool(const char *v, const struct kernel_param *kp) { if (*v != 'Y' && *v != 'N') return -EINVAL; *(bool *)kp->arg = *v == 'Y'; return 0; }
static int param_get_bool(char *b, const struct kernel_param *kp) { return sprintf(b, "%c", *(bool *)kp->arg ? 'Y' : 'N'); }
struct device_node { int x; };
struct device { struct device_node *of_node; };
struct platform_device { struct device dev; void *drv; };
struct of_device_id { const char *compatible; };
struct platform_driver { int (*probe)(struct platform_device *); int (*remove)(struct platform_device *); struct { const char *name; const struct of_device_id *of_match_table; } driver; };
struct rfkill_ops { int (*set_block)(void *, bool); };
struct rfkill { const struct rfkill_ops *ops; void *data; };
static struct rfkill rfk;
static struct rfkill *rfkill_alloc(const char *n, struct device *d, int t, const struct rfkill_ops *o, void *p) { rfk.ops = o; rfk.data = p; return &rfk; }
static void rfkill_init_sw_state(struct rfkill *r, bool b) { (void)r; (void)b; }
static int rfkill_register(struct rfkill *r) { (void)r; return fail_rfkill ? -ENOMEM : 0; }
static void rfkill_unregister(struct rfkill *r) { (void)r; }
static void rfkill_destroy(struct rfkill *r) { (void)r; }
static void *devm_kzalloc(struct device *d, size_t n, int f) { (void)d; (void)f; return calloc(1, n); }
static int of_get_gpio(struct device_node *n, int i) { (void)n; return i + 1; }
static int devm_gpio_request_one(struct device *d, int g, int f, const char *n) { (void)d; (void)f; (void)n; gpio[g] = 0; return 0; }
#define platform_set_drvdata(p, d) ((p)->drv = (d))
#define platform_get_drvdata(p) ((p)->drv)

#include "driver.c"

static int fails;
#define CHECK(c) do { if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

int main(void)
{
	struct platform_device pd = { { 0 }, 0 };
	fail_rfkill = 1; CHECK(the_driver->probe(&pd) == -ENOMEM); CHECK(sicd_allowed());	/* failed probe must not block SICD for good */
	fail_rfkill = 0; CHECK(the_driver->probe(&pd) == 0); CHECK(sicd_allowed()); CHECK(nr_ip <= 4);	/* one entry, off = idle */
	rfk.ops->set_block(rfk.data, false); CHECK(!sicd_allowed()); CHECK(gpio[1] && gpio[2]); CHECK(!en_seen_not_busy);
	rfk.ops->set_block(rfk.data, false); CHECK(!sicd_allowed());	/* repeated power-on */
#ifdef HAVE_PARAM
	CHECK(param_ops->set("N", &param) == 0); CHECK(sicd_allowed());		/* live A/B switch */
	CHECK(param_ops->set("x", &param) == -EINVAL); CHECK(sicd_allowed());
	CHECK(param_ops->set("Y", &param) == 0); CHECK(!sicd_allowed());
#endif
	rfk.ops->set_block(rfk.data, true); CHECK(sicd_allowed()); CHECK(!gpio[1] && !gpio[2]);
	rfk.ops->set_block(rfk.data, true); CHECK(sicd_allowed());
	rfk.ops->set_block(rfk.data, false); the_driver->remove(&pd); CHECK(sicd_allowed());
	printf("%s\n", fails ? "bt idle-ip: FAILED" : "bt idle-ip: ok");
	return !!fails;
}
