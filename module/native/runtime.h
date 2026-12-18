#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
enum {
 HG_WIDGET_ARTWORK = 16,
 HG_WIDGET_VECTOR = 64,
 HG_WIDGET_COMPOUND = 128,
 HG_WIDGET_MONOCHROME = HG_WIDGET_ARTWORK | HG_WIDGET_VECTOR | HG_WIDGET_COMPOUND,
 HG_ICON_STYLE = 1,
 HG_PREVIEW_GLASS = 256,
 // Theme large icon glass and its SF capture route; requires preview glass.
 HG_LARGE_ICON_GLASS = 512,
 // Non-SF stretched icon Hero flights; requires preview glass.
 HG_STRETCHED_ICON_GLASS = 1024,
};
struct hg_patch {
 uintptr_t address;
 uint32_t size;
 uint16_t group;
 uint8_t bytes[256], original[256];
};
int hg_apply_batch(const struct hg_patch *patches, size_t count);
unsigned hg_runtime_tick(const char *phase);
bool hg_runtime_complete(void);
void hg_install_resources(void);
int hg_install_native_hook(void *target,void *replacement,void **original);
int hg_remove_native_hook(void *target);
#ifdef __cplusplus
}
#endif
