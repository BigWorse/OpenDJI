/* string_min.h -- the four libc routines the firmware needs, provided by
 * libc_min.c so the build is truly freestanding (no libc, no SDK). */
#ifndef STRING_MIN_H
#define STRING_MIN_H

#include <stddef.h>
#include <stdint.h>

void  *memcpy(void *dst, const void *src, size_t n);
void  *memmove(void *dst, const void *src, size_t n);
void  *memset(void *dst, int c, size_t n);
size_t strlen(const char *s);
int    memcmp(const void *a, const void *b, size_t n);

#endif
