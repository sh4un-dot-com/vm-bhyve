/* SPDX-License-Identifier: BSD-2-Clause
 * Wait for a VM state directory or configuration to change. Periodic
 * reconciliation covers updates that have no filesystem notification.
 */
#include <errno.h>
#include <poll.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#if defined(__FreeBSD__) || defined(__MidnightBSD__)
#include <sys/event.h>
#include <sys/types.h>
#include <fcntl.h>
#endif

int
main(int argc, char **argv)
{
    char *end;
    long interval;
    struct timespec delay;
    int client = 0;
    int first = 2;

    if (argc < 2)
        return 1;
    errno = 0;
    interval = strtol(argv[1], &end, 10);
    if (errno || end == argv[1] || *end || interval < 1 || interval > 60)
        return 1;
    delay.tv_sec = interval;
    delay.tv_nsec = 0;
    if (argc > 2 && strcmp(argv[2], "-q") == 0) {
        client = 1;
        first++;
    }

    /* An already closed/readable input (including /dev/null) must end
     * monitoring immediately. FreeBSD's kqueue does not always report
     * an EOF event for character devices, whereas poll reports them. */
    if (client) {
        struct pollfd input = { STDIN_FILENO, POLLIN, 0 };
        if (poll(&input, 1, 0) > 0)
            return 2;
    }

#if defined(__FreeBSD__) || defined(__MidnightBSD__)
    int queue = kqueue();
    int fd;
    struct kevent change, event;

    if (queue >= 0) {
        if (client) {
            EV_SET(&change, STDIN_FILENO, EVFILT_READ, EV_ADD | EV_CLEAR,
                0, 0, NULL);
            if (kevent(queue, &change, 1, NULL, 0, NULL) < 0) {
                close(queue);
                return 2;
            }
        }
        for (int i = first; i < argc; i++) {
            fd = open(argv[i], O_RDONLY | O_CLOEXEC);
            if (fd < 0)
                continue;
            EV_SET(&change, fd, EVFILT_VNODE, EV_ADD | EV_CLEAR,
                NOTE_WRITE | NOTE_EXTEND | NOTE_DELETE | NOTE_RENAME |
                NOTE_ATTRIB | NOTE_REVOKE, 0, NULL);
            if (kevent(queue, &change, 1, NULL, 0, NULL) < 0)
                close(fd);
        }
        int result = kevent(queue, NULL, 0, &event, 1, &delay);
        if (result == 1 && client && event.filter == EVFILT_READ && event.ident == STDIN_FILENO)
            return 2;
        if (result >= 0)
            return 0;
        close(queue);
    }
#endif
    (void)first;
    if (client) {
        struct pollfd input = { STDIN_FILENO, POLLIN, 0 };
        int result = poll(&input, 1, (int)interval * 1000);
        return result > 0 ? 2 : 0;
    }
    while (nanosleep(&delay, &delay) < 0 && errno == EINTR)
        continue;
    return 0;
}
