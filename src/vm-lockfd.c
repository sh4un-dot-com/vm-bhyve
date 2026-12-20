/* SPDX-License-Identifier: BSD-2-Clause
 * Lock an inherited file descriptor using flock(2). This also supports
 * BSD hosts whose lockf(1) predates file-descriptor mode.
 */
#include <sys/file.h>

#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <sysexits.h>
#include <time.h>

static int
parse_number(const char *arg, long *number)
{
    char *end;

    errno = 0;
    *number = strtol(arg, &end, 10);
    return errno == 0 && end != arg && *end == '\0' &&
        *number >= 0 && *number <= INT_MAX;
}

int
main(int argc, char **argv)
{
    struct timespec start, now, delay = { 0, 100000000 };
    long fd, timeout;

    if (argc != 3 || !parse_number(argv[1], &fd) ||
        !parse_number(argv[2], &timeout))
        return EX_USAGE;

    if (clock_gettime(CLOCK_MONOTONIC, &start) != 0)
        return EX_OSERR;

    for (;;) {
        if (flock((int)fd, LOCK_EX | LOCK_NB) == 0)
            return EX_OK;
        if (errno != EWOULDBLOCK && errno != EAGAIN && errno != EINTR) {
            perror("flock");
            return EX_OSERR;
        }
        if (clock_gettime(CLOCK_MONOTONIC, &now) != 0)
            return EX_OSERR;
        if (timeout == 0 || now.tv_sec - start.tv_sec > timeout ||
            (now.tv_sec - start.tv_sec == timeout &&
            now.tv_nsec >= start.tv_nsec))
            return EX_TEMPFAIL;
        nanosleep(&delay, NULL);
    }
}
