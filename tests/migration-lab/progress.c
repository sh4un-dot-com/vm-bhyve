/* SPDX-License-Identifier: BSD-2-Clause */
/*
 * Monitor the single active guest in the disposable two-host lab.
 * Both ROMs publish an aligned little-endian uint32_t at GPA 0x8000.
 * Send changes over COM2, separately from shell output on COM1.
 */
#include <dirent.h>
#include <err.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <termios.h>
#include <unistd.h>

static void
sample(int serial)
{
	static char guest[NAME_MAX + 1];
	static uint32_t previous;
	struct dirent *entry;
	DIR *dir;
	const char *mode;
	uint32_t value;
	ssize_t n;
	int fd, error;

	dir = opendir("/dev/vmm");
	if (dir == NULL) {
		if (errno != ENOENT)
			err(1, "open /dev/vmm");
		return;
	}
	while ((entry = readdir(dir)) != NULL) {
		if (strncmp(entry->d_name, "guestl", 6) != 0)
			continue;
		mode = entry->d_name + 5;
		if (mode[1 + strspn(mode + 1, "ABCDEFGHIJKLMNOPQRSTUVWXYZ")])
			continue;
		fd = openat(dirfd(dir), entry->d_name, O_RDONLY | O_NOFOLLOW);
		if (fd < 0) {
			if (errno == ENOENT || errno == ENXIO)
				continue;
			err(1, "open %s", entry->d_name);
		}
		/* Release the device before any serial output or sleep. */
		n = pread(fd, &value, sizeof(value), 0x8000);
		error = errno;
		close(fd);
		if (n != sizeof(value)) {
			/* RAM may not be mapped yet, or teardown may have begun. */
			if (n < 0 && error != ENXIO && error != EFAULT)
				errc(1, error, "read %s", entry->d_name);
			continue;
		}
		if (strcmp(guest, entry->d_name) != 0) {
			strlcpy(guest, entry->d_name, sizeof(guest));
			previous = 0;
		}
		if (value == 0 || value == previous)
			continue;
		if (dprintf(serial, "P %s %u\n", mode, value) < 0)
			err(1, "write progress");
		previous = value;
	}
	closedir(dir);
}

int
main(void)
{
	struct termios tio;
	int serial;

	if (access("/lab/client.conf", R_OK) != 0)
		errx(1, "requires the migration lab CD");
	serial = open("/dev/cuau1", O_RDWR | O_NOCTTY);
	if (serial < 0 || tcgetattr(serial, &tio) != 0)
		err(1, "open COM2");
	cfmakeraw(&tio);
	tio.c_cflag |= CLOCAL;
	if (cfsetspeed(&tio, B115200) != 0 ||
	    tcsetattr(serial, TCSANOW, &tio) != 0)
		err(1, "configure COM2");
	for (;;) {
		sample(serial);
		usleep(25000);
	}
}
